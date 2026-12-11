"""Shared Visual Generation Orchestrator (Downstream of Pipeline 1 & Pipeline 2).

Coordinates:
1. Answer Classification (data / text / mixed / skipped)
2. Accurate SVG chart generation (for data / mixed)
3. Deterministic Answer-to-Image prompt builder + verified factual overlay
4. Cloudflare FLUX.1 Schnell generation + validation
5. Secure local image storage + idempotent state management

100% failure-isolated from the RAG pipelines: never fails an already-successful chat response.
"""

from __future__ import annotations

import asyncio
import logging
import time
import uuid

from ..config import Settings, get_settings, validate_cloudflare_visual_config
from .chart_generator import build_chart_spec, render_chart_svg
from .image_generator import (
    CloudflareImageGenerator,
    VisualGenerationError,
    get_visual_request_manager,
    redact_cloudflare_secrets,
)
from .image_storage import VisualImageStorage
from .prompt_builder import build_prompt_and_overlay
from .schemas import (
    VisualClassificationResult,
    VisualGenerationInput,
    VisualOverlayMetadata,
    VisualResult,
)
from .visual_classifier import classify_answer_for_visual

logger = logging.getLogger(__name__)


class VisualOrchestrator:
    """Shared visual intelligence coordinator for Existing RAG & Intelligent RAG."""

    def __init__(
        self,
        settings: Settings | None = None,
        generator: CloudflareImageGenerator | None = None,
        storage: VisualImageStorage | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.generator = generator or CloudflareImageGenerator(self.settings)
        self.storage = storage or VisualImageStorage(self.settings)
        self.manager = get_visual_request_manager()

    def _effective_mode(self, inp: VisualGenerationInput):
        if not self.settings.enable_visual_generation:
            return "off"
        return inp.mode_override or self.settings.visual_generation_mode

    def prepare_initial_result(self, inp: VisualGenerationInput) -> tuple[VisualResult, VisualClassificationResult | None]:
        """
        Fast (<2ms) pre-flight step executed right after RAG finishes the text answer:
        - Returns cached result immediately if request_id already processed (dedup)
        - Classifies the answer deterministically
        - For pure ``data_oriented`` answers, renders & saves the accurate SVG chart immediately
        - For answers needing FLUX artwork, returns ``visual_status="pending"`` (or ``"unavailable"`` if unconfigured)
        """
        existing = self.manager.get_result(inp.request_id)
        if existing is not None and existing.visual_status in ("completed", "skipped", "processing"):
            self.manager.count_dedup_hit()
            return existing, None

        eff_mode = self._effective_mode(inp)
        classification = classify_answer_for_visual(
            inp.final_answer,
            mode=eff_mode,
            structured_data=inp.structured_data,
        )

        if classification.category == "not_suitable" or eff_mode == "off":
            skipped = VisualResult(
                request_id=inp.request_id,
                visual_status="skipped",
                visual_type="none",
                classification="not_suitable",
                image_provider="cloudflare",
                image_model=self.settings.cloudflare_image_model,
                source_pipeline=inp.pipeline,
                reason=classification.reason,
            )
            self.manager.record_outcome(session_id=inp.session_id, result=skipped, counted_image=False)
            return skipped, classification

        # Build verified prompt & factual overlay locally (0 extra OpenRouter/Groq calls)
        prompt, overlay = build_prompt_and_overlay(
            final_answer=inp.final_answer,
            classification=classification,
            citations=inp.citations,
            document_metadata=inp.document_metadata,
            visual_brief=inp.visual_brief,
            max_prompt_length=self.settings.visual_max_prompt_length,
        )

        # Render verified numerical chart if applicable (data_oriented or mixed)
        chart_spec = None
        chart_url = None
        chart_vis_id = None
        chart_bytes_len = None
        if classification.should_generate_chart and classification.numeric_points:
            chart_spec = build_chart_spec(
                visual_type=classification.visual_type,
                title=overlay.title,
                points=classification.numeric_points,
                citations=overlay.citations,
            )
            if chart_spec is not None:
                svg_bytes = render_chart_svg(chart_spec)
                chart_bytes_len = len(svg_bytes)
                tmp_meta = VisualResult(
                    request_id=inp.request_id,
                    visual_status="completed",
                    visual_type=classification.visual_type,
                    classification=classification.category,
                    image_provider="chart-svg",
                    image_model="deterministic-chart-renderer",
                    source_pipeline=inp.pipeline,
                    overlay=overlay,
                    chart_spec=chart_spec,
                    width=760,
                    height=420,
                    mime_type="image/svg+xml",
                    file_size_bytes=chart_bytes_len,
                )
                try:
                    chart_vis_id, _ = self.storage.save_image(
                        session_id=inp.session_id,
                        request_id=inp.request_id,
                        image_bytes=svg_bytes,
                        extension="svg",
                        mime_type="image/svg+xml",
                        visual_meta=tmp_meta,
                    )
                    chart_url = f"/visuals/generated/{chart_vis_id}"
                except Exception as exc:
                    logger.warning("Failed storing chart SVG cleanly: %s", exc)

        # Pure data-oriented answer -> completed synchronously with accurate SVG chart (zero FLUX cost)
        if not classification.should_generate_image and chart_url is not None:
            completed_chart = VisualResult(
                request_id=inp.request_id,
                visual_id=chart_vis_id,
                visual_status="completed",
                visual_type=classification.visual_type,
                classification=classification.category,
                image_url=chart_url,
                chart_url=chart_url,
                chart_spec=chart_spec,
                image_provider="chart-svg",
                image_model="deterministic-chart-renderer",
                source_pipeline=inp.pipeline,
                overlay=overlay,
                width=760,
                height=420,
                mime_type="image/svg+xml",
                file_size_bytes=chart_bytes_len,
                reason=classification.reason,
            )
            self.storage.record_metadata(
                session_id=inp.session_id,
                visual_id=chart_vis_id,  # type: ignore[arg-type]
                visual_meta=completed_chart,
            )
            self.manager.record_outcome(session_id=inp.session_id, result=completed_chart, counted_image=False)
            return completed_chart, classification

        # Validate Cloudflare readiness before scheduling async FLUX work
        cf_ok, cf_reason = validate_cloudflare_visual_config(self.settings)
        if not cf_ok:
            # If mixed answer already produced an accurate chart, keep status completed with chart + note
            if chart_url is not None:
                partial_mixed = VisualResult(
                    request_id=inp.request_id,
                    visual_id=chart_vis_id,
                    visual_status="completed",
                    visual_type=classification.visual_type,
                    classification=classification.category,
                    image_url=chart_url,
                    chart_url=chart_url,
                    chart_spec=chart_spec,
                    image_provider="chart-svg",
                    image_model="deterministic-chart-renderer",
                    source_pipeline=inp.pipeline,
                    overlay=overlay,
                    width=760,
                    height=420,
                    mime_type="image/svg+xml",
                    file_size_bytes=chart_bytes_len,
                    reason=f"Accurate chart generated. Conceptual FLUX image skipped: {cf_reason}",
                )
                self.manager.record_outcome(session_id=inp.session_id, result=partial_mixed, counted_image=False)
                return partial_mixed, classification

            unavail = VisualResult(
                request_id=inp.request_id,
                visual_status="unavailable",
                visual_type=classification.visual_type,
                classification=classification.category,
                image_provider="cloudflare",
                image_model=self.settings.cloudflare_image_model,
                source_pipeline=inp.pipeline,
                prompt_used=prompt,
                overlay=overlay,
                error=cf_reason,
                error_category="missing_credentials",
                reason=cf_reason,
            )
            self.manager.record_outcome(session_id=inp.session_id, result=unavail, counted_image=False)
            return unavail, classification

        # Ready for async FLUX generation
        pending = VisualResult(
            request_id=inp.request_id,
            visual_status="pending",
            visual_type=classification.visual_type,
            classification=classification.category,
            chart_url=chart_url,
            chart_spec=chart_spec,
            image_provider="cloudflare",
            image_model=self.settings.cloudflare_image_model,
            source_pipeline=inp.pipeline,
            prompt_used=prompt,
            overlay=overlay,
            steps=self.settings.visual_image_steps,
            reason=classification.reason,
        )
        self.manager.set_result(inp.request_id, pending)
        return pending, classification

    async def generate_visual(
        self,
        inp: VisualGenerationInput,
        *,
        force_regenerate: bool = False,
    ) -> VisualResult:
        """Execute full classification -> prompt -> Cloudflare FLUX -> storage safely."""
        if not force_regenerate:
            existing = self.manager.get_result(inp.request_id)
            if existing is not None and existing.visual_status in ("completed", "skipped"):
                self.manager.count_dedup_hit()
                return existing

        initial, classification = self.prepare_initial_result(inp)
        if initial.visual_status in ("completed", "skipped", "unavailable") and not force_regenerate:
            return initial

        # If force_regenerate requested on a previously failed/unavailable or pending request:
        eff_mode = self._effective_mode(inp)
        if classification is None:
            classification = classify_answer_for_visual(
                inp.final_answer,
                mode=eff_mode,
                structured_data=inp.structured_data,
            )
        if classification.category == "not_suitable" or eff_mode == "off":
            return initial

        prompt = initial.prompt_used
        overlay: VisualOverlayMetadata | None = initial.overlay
        if not prompt or overlay is None:
            prompt, overlay = build_prompt_and_overlay(
                final_answer=inp.final_answer,
                classification=classification,
                citations=inp.citations,
                document_metadata=inp.document_metadata,
                visual_brief=inp.visual_brief,
                max_prompt_length=self.settings.visual_max_prompt_length,
            )

        if self.manager.is_daily_quota_exhausted():
            res = VisualResult(
                request_id=inp.request_id,
                visual_status="failed",
                visual_type=classification.visual_type,
                classification=classification.category,
                chart_url=initial.chart_url,
                chart_spec=initial.chart_spec,
                image_provider="cloudflare",
                image_model=self.settings.cloudflare_image_model,
                source_pipeline=inp.pipeline,
                prompt_used=prompt,
                overlay=overlay,
                error="Cloudflare Workers AI daily Neuron allocation is currently exhausted.",
                error_category="quota_exhausted",
            )
            self.manager.record_outcome(session_id=inp.session_id, result=res, counted_image=False)
            return res

        if not self.manager.can_consume_session_quota(inp.session_id, self.settings.visual_session_max_images):
            res = VisualResult(
                request_id=inp.request_id,
                visual_status="failed",
                visual_type=classification.visual_type,
                classification=classification.category,
                chart_url=initial.chart_url,
                chart_spec=initial.chart_spec,
                image_provider="cloudflare",
                image_model=self.settings.cloudflare_image_model,
                source_pipeline=inp.pipeline,
                prompt_used=prompt,
                overlay=overlay,
                error=f"Session visual generation limit reached ({self.settings.visual_session_max_images} images).",
                error_category="session_limit_reached",
            )
            self.manager.record_outcome(session_id=inp.session_id, result=res, counted_image=False)
            return res

        if not self.manager.try_acquire_slot(self.settings.visual_global_max_concurrency):
            res = VisualResult(
                request_id=inp.request_id,
                visual_status="failed",
                visual_type=classification.visual_type,
                classification=classification.category,
                chart_url=initial.chart_url,
                chart_spec=initial.chart_spec,
                image_provider="cloudflare",
                image_model=self.settings.cloudflare_image_model,
                source_pipeline=inp.pipeline,
                prompt_used=prompt,
                overlay=overlay,
                error="Visual generation server is busy; please click Retry Visual shortly.",
                error_category="concurrency_limit",
            )
            self.manager.record_outcome(session_id=inp.session_id, result=res, counted_image=False)
            return res

        t_start = time.perf_counter()
        try:
            processing = initial.model_copy(update={"visual_status": "processing"})
            self.manager.set_result(inp.request_id, processing)

            decoded, _api_ms = await self.generator.generate_image_async(
                prompt=prompt,
                steps=self.settings.visual_image_steps,
            )

            vid_seed = f"vis_{uuid.uuid4().hex[:16]}"
            draft_meta = VisualResult(
                request_id=inp.request_id,
                visual_id=vid_seed,
                visual_status="completed",
                visual_type=classification.visual_type,
                classification=classification.category,
                image_url=f"/visuals/generated/{vid_seed}",
                chart_url=initial.chart_url,
                chart_spec=initial.chart_spec,
                image_provider="cloudflare",
                image_model=self.settings.cloudflare_image_model,
                source_pipeline=inp.pipeline,
                prompt_used=prompt,
                overlay=overlay,
                width=decoded.width,
                height=decoded.height,
                mime_type=decoded.mime_type,
                file_size_bytes=len(decoded.data),
                steps=self.settings.visual_image_steps,
                duration_ms=round((time.perf_counter() - t_start) * 1000.0, 2),
                reason=classification.reason,
            )

            actual_vid, _saved_path = self.storage.save_image(
                session_id=inp.session_id,
                request_id=inp.request_id,
                image_bytes=decoded.data,
                extension=decoded.extension,
                mime_type=decoded.mime_type,
                visual_meta=draft_meta,
                visual_id=vid_seed,
            )
            final_meta = draft_meta.model_copy(
                update={
                    "visual_id": actual_vid,
                    "image_url": f"/visuals/generated/{actual_vid}",
                }
            )
            self.storage.record_metadata(
                session_id=inp.session_id,
                visual_id=actual_vid,
                visual_meta=final_meta,
            )
            self.manager.record_outcome(session_id=inp.session_id, result=final_meta, counted_image=True)
            logger.info(
                "visual_generation request_id=%s pipeline=%s visual_type=%s provider=cloudflare "
                "model=%s steps=%s dims=%sx%s bytes=%s status=completed duration_ms=%.2f",
                inp.request_id,
                inp.pipeline,
                final_meta.visual_type,
                final_meta.image_model,
                final_meta.steps,
                final_meta.width,
                final_meta.height,
                final_meta.file_size_bytes,
                final_meta.duration_ms,
            )
            return final_meta

        except VisualGenerationError as exc:
            if exc.error_category == "quota_exhausted":
                self.manager.mark_daily_quota_exhausted(exc.retry_after_s or 1800.0)
            dur_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
            # If mixed already had an accurate chart, keep chart usable even when FLUX failed
            failed = VisualResult(
                request_id=inp.request_id,
                visual_status="completed" if initial.chart_url else (
                    "unavailable" if exc.error_category == "missing_credentials" else "failed"
                ),
                visual_type=classification.visual_type,
                classification=classification.category,
                image_url=initial.chart_url,
                chart_url=initial.chart_url,
                chart_spec=initial.chart_spec,
                image_provider="chart-svg" if initial.chart_url else "cloudflare",
                image_model=self.settings.cloudflare_image_model,
                source_pipeline=inp.pipeline,
                prompt_used=prompt,
                overlay=overlay,
                steps=self.settings.visual_image_steps,
                duration_ms=dur_ms,
                error=str(exc),
                error_category=exc.error_category,
                reason=(
                    f"Accurate chart preserved; Cloudflare artwork failed ({exc.error_category})."
                    if initial.chart_url
                    else str(exc)
                ),
            )
            self.manager.record_outcome(session_id=inp.session_id, result=failed, counted_image=False)
            logger.warning(
                "visual_generation request_id=%s pipeline=%s status=%s category=%s duration_ms=%.2f err=%s",
                inp.request_id,
                inp.pipeline,
                failed.visual_status,
                exc.error_category,
                dur_ms,
                redact_cloudflare_secrets(str(exc), self.settings),
            )
            return failed

        except Exception as exc:
            dur_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
            safe_err = redact_cloudflare_secrets(str(exc) or type(exc).__name__, self.settings)
            failed = VisualResult(
                request_id=inp.request_id,
                visual_status="completed" if initial.chart_url else "failed",
                visual_type=classification.visual_type,
                classification=classification.category,
                image_url=initial.chart_url,
                chart_url=initial.chart_url,
                chart_spec=initial.chart_spec,
                image_provider="cloudflare",
                image_model=self.settings.cloudflare_image_model,
                source_pipeline=inp.pipeline,
                prompt_used=prompt,
                overlay=overlay,
                duration_ms=dur_ms,
                error=f"Visual generation failed: {safe_err}",
                error_category="unexpected_visual_error",
            )
            self.manager.record_outcome(session_id=inp.session_id, result=failed, counted_image=False)
            logger.exception("Unexpected visual generation error request_id=%s", inp.request_id)
            return failed
        finally:
            self.manager.release_slot()

    def schedule_async(self, inp: VisualGenerationInput) -> VisualResult:
        """
        Pre-classify synchronously (<2ms) and spawn background async task when FLUX generation
        is needed so chat responses return immediately. Never raises.
        """
        try:
            initial, _ = self.prepare_initial_result(inp)
            if initial.visual_status == "pending":
                try:
                    loop = asyncio.get_running_loop()
                    loop.create_task(self.generate_visual(inp, force_regenerate=True))
                except RuntimeError:
                    # Synchronous context without running event loop (e.g., certain unit test helpers):
                    # leave state as "pending" so GET /visuals/status or POST /visuals/generate runs on demand.
                    pass
            return initial
        except Exception as exc:
            safe = redact_cloudflare_secrets(str(exc), self.settings)
            logger.warning("Failed scheduling visual generation cleanly: %s", safe)
            return VisualResult(
                request_id=inp.request_id,
                visual_status="failed",
                visual_type="none",
                classification="not_suitable",
                source_pipeline=inp.pipeline,
                error=safe,
                error_category="visual_schedule_error",
            )
