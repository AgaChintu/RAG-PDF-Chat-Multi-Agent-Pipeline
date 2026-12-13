"""Intelligent RAG Orchestrator (Pipeline 2).

Coordinates:
1. Document Profile load / generation
2. Intelligent LLM Query Planner (intent + domain framework + query decomposition)
3. Multi-query FAISS retrieval (existing session index & embeddings)
4. Result merging, deduplication, and RRF fusion
5. Relevance reranking with dimension diversity
6. Retrieval quality assessment + optional single-round controlled refinement
7. Evidence-based answer synthesis (OpenRouter/Groq failover)
8. Citation & page-reference validation + structured observability logging
"""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import AsyncGenerator
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from ..config import Settings, get_settings
from ..services.llm_service import (
    AllProvidersFailedError,
    IncompatibleModelError,
    LLMCallResult,
    LLMService,
    StreamInterruptedError,
)
from ..services.vector_store import VectorStoreService
from .answer_generator import CitationValidationService, IntelligentAnswerService
from .document_profile import DocumentProfileService, compute_document_id
from .query_planner import QueryPlannerService
from .retriever import (
    FusedCandidate,
    MultiQueryRetrieverService,
    RerankingService,
    ResultFusionService,
    RetrievalEvaluationService,
)
from .schemas import (
    DocumentProfile,
    IntelligentPipelineTrace,
    PlannedSearchQuery,
    QueryPlan,
    RetrievalQualityReport,
    RetrievedChunkRecord,
    TokenUsageSummary,
)

logger = logging.getLogger(__name__)


@dataclass
class IntelligentRunResult:
    """Complete output of one Intelligent RAG pipeline execution."""

    success: bool
    answer: str
    model_used: str | None
    provider_used: str | None
    processing_time: float
    sources: list[str]
    trace: IntelligentPipelineTrace
    requested_provider: str | None = None
    requested_model: str | None = None
    fallback_used: bool = False
    fallback_reason: str | None = None
    error: str | None = None
    error_category: str | None = None
    failed_providers: list[str] = field(default_factory=list)
    retry_after_seconds: float | None = None


def _record_call_fallbacks(
    calls: list[LLMCallResult],
    stage: str,
    fallbacks: list[str],
) -> None:
    """Append explicit model-fallback events from LLMCallResult items into trace.fallback_events."""
    for call in calls:
        if call.fallback_used:
            fallbacks.append(
                f"{stage}_model_fallback: {call.requested_model}->{call.model_used} "
                f"({call.fallback_reason or 'failover'})"
            )


def _aggregate_token_usage(calls: list[LLMCallResult]) -> TokenUsageSummary:
    prompt_sum = 0
    comp_sum = 0
    total_sum = 0
    with_usage = 0
    for c in calls:
        if any(v is not None for v in (c.prompt_tokens, c.completion_tokens, c.total_tokens)):
            with_usage += 1
            prompt_sum += c.prompt_tokens or 0
            comp_sum += c.completion_tokens or 0
            total_sum += c.total_tokens if c.total_tokens is not None else (
                (c.prompt_tokens or 0) + (c.completion_tokens or 0)
            )
    if with_usage == 0:
        return TokenUsageSummary(calls_with_usage=0)
    return TokenUsageSummary(
        prompt_tokens=prompt_sum,
        completion_tokens=comp_sum,
        total_tokens=total_sum,
        calls_with_usage=with_usage,
    )


class IntelligentRAGOrchestrator:
    """End-to-end coordinator for Pipeline 2 (Intelligent RAG)."""

    def __init__(
        self,
        vector_service: VectorStoreService,
        llm_service: LLMService,
        settings: Settings | None = None,
    ) -> None:
        self.vector_service = vector_service
        self.llm_service = llm_service
        self.settings = settings or get_settings()

        self.profile_service = DocumentProfileService(llm_service)
        self.planner_service = QueryPlannerService(llm_service, self.settings)
        self.retriever_service = MultiQueryRetrieverService(vector_service, self.settings)
        self.fusion_service = ResultFusionService(self.settings)
        self.reranker_service = RerankingService(vector_service, self.settings)
        self.eval_service = RetrievalEvaluationService(llm_service, vector_service, self.settings)
        self.answer_service = IntelligentAnswerService(llm_service, self.settings)
        self.citation_service = CitationValidationService()

    def _resolve_requested_pair(
        self,
        provider: str | None,
        model: str | None,
    ) -> tuple[str | None, str | None]:
        resolver = getattr(self.llm_service, "resolve_provider_and_model", None)
        if callable(resolver):
            return resolver(selected_provider=provider, requested_model=model)
        return (provider or self.settings.default_provider, model or self.settings.default_model)

    def _prepare_retrieval(
        self,
        *,
        question: str,
        model: str | None,
        provider: str | None = None,
        request_id: str,
    ) -> tuple[
        DocumentProfile | None,
        QueryPlan,
        list[RetrievedChunkRecord],
        RetrievalQualityReport,
        dict[str, float],
        list[LLMCallResult],
        list[str],
    ]:
        stage_timings: dict[str, float] = {}
        llm_calls: list[LLMCallResult] = []
        fallbacks: list[str] = []
        max_calls = self.settings.intelligent_max_llm_calls

        # 1. Document Profile (reuses cached session profile whenever present)
        t0 = time.perf_counter()
        profile, used_profile_llm = self.profile_service.get_or_build_profile(
            vector_service=self.vector_service,
            model=model,
            provider=provider,
            allow_llm=(max_calls >= 3),
        )
        if used_profile_llm:
            # Count profile call conservatively against budget
            llm_calls.append(
                LLMCallResult(
                    content="",
                    provider=provider or self.settings.default_provider,
                    model_used=model or self.settings.default_model,
                    duration_ms=round((time.perf_counter() - t0) * 1000, 2),
                )
            )
        stage_timings["document_profile_ms"] = round((time.perf_counter() - t0) * 1000, 2)

        default_doc_id = (
            profile.document_id
            if profile
            else compute_document_id("document.pdf", self.vector_service.get_all_documents()[:8])
        )

        # 2. Intelligent LLM Query Planner
        t1 = time.perf_counter()
        remaining_for_plan = max(0, max_calls - len(llm_calls) - 1)  # reserve >=1 call for answer
        query_plan, planner_calls = self.planner_service.plan(
            question=question,
            profile=profile,
            model=model,
            provider=provider,
            remaining_llm_budget=max(1, remaining_for_plan),
            session_id=self.vector_service.session_id,
            request_id=request_id,
        )
        llm_calls.extend(planner_calls)
        _record_call_fallbacks(planner_calls, "planner", fallbacks)
        if query_plan.used_fallback and query_plan.fallback_reason:
            fallbacks.append(f"planner_fallback: {query_plan.fallback_reason}")
        stage_timings["query_planner_ms"] = round((time.perf_counter() - t1) * 1000, 2)

        # 3. Multi-Query FAISS Retrieval + RRF Fusion
        t2 = time.perf_counter()
        raw_hits = self.retriever_service.retrieve(
            query_plan.search_queries,
            default_document_id=default_doc_id,
        )
        fused_pool: list[FusedCandidate] = self.fusion_service.fuse(
            raw_hits,
            default_document_id=default_doc_id,
        )
        stage_timings["multi_query_retrieval_ms"] = round((time.perf_counter() - t2) * 1000, 2)

        # 4. Relevance Reranking
        t3 = time.perf_counter()
        selected = self.reranker_service.rerank(
            fused_pool,
            original_question=question,
            query_plan=query_plan,
        )
        stage_timings["reranking_ms"] = round((time.perf_counter() - t3) * 1000, 2)

        # 5. Retrieval Quality Check + Optional Controlled Refinement (<=1 round)
        t4 = time.perf_counter()
        remaining_for_refine = max(0, max_calls - len(llm_calls) - 1)
        refined_selected, quality_report, refine_calls = self.eval_service.maybe_refine(
            question=question,
            profile=profile,
            query_plan=query_plan,
            fused_pool=fused_pool,
            selected=selected,
            default_document_id=default_doc_id,
            model=model,
            provider=provider,
            remaining_llm_budget=remaining_for_refine,
            retriever=self.retriever_service,
            fusion=self.fusion_service,
            reranker=self.reranker_service,
        )
        llm_calls.extend(refine_calls)
        _record_call_fallbacks(refine_calls, "refiner", fallbacks)
        if quality_report.used_baseline_fallback:
            fallbacks.append("retrieval_baseline_fallback")
        stage_timings["quality_and_refinement_ms"] = round((time.perf_counter() - t4) * 1000, 2)

        records = [c.to_record() for c in refined_selected]
        return profile, query_plan, records, quality_report, stage_timings, llm_calls, fallbacks

    @staticmethod
    def _log_trace(question: str, trace: IntelligentPipelineTrace) -> None:
        """Structured metadata log (never dumps full PDF text or API keys)."""
        logger.info(
            "intelligent_rag_trace request_id=%s session_id=%s total_ms=%s "
            "queries=%d retrieved=%d provider=%s model=%s fallbacks=%s errors=%s question_len=%d",
            trace.request_id,
            trace.session_id,
            trace.stage_timings_ms.get("total_ms"),
            len(trace.query_plan.search_queries),
            len(trace.retrieved_chunks),
            trace.provider_used,
            trace.model_used,
            trace.fallback_events,
            trace.errors,
            len(question),
        )

    def run(
        self,
        *,
        question: str,
        model: str | None = None,
        provider: str | None = None,
        include_sources: bool = True,
        custom_instructions: str | None = None,
    ) -> IntelligentRunResult:
        request_id = str(uuid.uuid4())[:12]
        t_start = time.perf_counter()
        errors: list[str] = []

        req_provider: str | None = provider or self.settings.default_provider
        req_model: str | None = model
        try:
            req_provider, req_model = self._resolve_requested_pair(provider, model)
            (
                profile,
                query_plan,
                records,
                quality_report,
                stage_timings,
                llm_calls,
                fallbacks,
            ) = self._prepare_retrieval(
                question=question,
                model=req_model,
                provider=provider,
                request_id=request_id,
            )
        except (AllProvidersFailedError, IncompatibleModelError) as exc:
            err_cat = exc.error_category if isinstance(exc, AllProvidersFailedError) else "incompatible_model"
            failed_provs = exc.failed_providers if isinstance(exc, AllProvidersFailedError) else ([req_provider] if req_provider else [])
            retry_after_s = exc.retry_after_s if isinstance(exc, AllProvidersFailedError) else None
            errors.append(str(exc))
            minimal_trace = IntelligentPipelineTrace(
                request_id=request_id,
                session_id=self.vector_service.session_id,
                document_profile=None,
                query_plan=QueryPlan(
                    search_queries=[PlannedSearchQuery(query=(question or "query")[:200] if len((question or "").strip()) >= 2 else "query")],
                    used_fallback=True,
                    fallback_reason=str(exc),
                ),
                retrieved_chunks=[],
                retrieval_quality=RetrievalQualityReport(confidence="low"),
                citation_validation=self.citation_service.validate("", [])[1],
                stage_timings_ms={"total_ms": round((time.perf_counter() - t_start) * 1000, 2)},
                llm_calls=0,
                requested_provider=req_provider,
                requested_model=req_model,
                provider_used=None,
                model_used=None,
                token_usage=TokenUsageSummary(calls_with_usage=0),
                fallback_used=False,
                fallback_events=[],
                errors=errors,
            )
            self._log_trace(question, minimal_trace)
            return IntelligentRunResult(
                success=False,
                answer="",
                model_used=None,
                provider_used=None,
                requested_provider=req_provider,
                requested_model=req_model,
                processing_time=round(time.perf_counter() - t_start, 3),
                sources=[],
                trace=minimal_trace,
                error=str(exc),
                error_category=err_cat,
                failed_providers=failed_provs,
                retry_after_seconds=retry_after_s,
            )

        # 6. Evidence-Based Answer Generation
        t5 = time.perf_counter()
        answer_text = ""
        provider_used: str | None = None
        model_used: str | None = None
        any_fallback = False
        fallback_reason: str | None = None
        try:
            ans_call = self.answer_service.generate(
                question=question,
                profile=profile,
                query_plan=query_plan,
                chunks=records,
                quality=quality_report,
                model=req_model,
                provider=provider,
                request_id=request_id,
                custom_instructions=custom_instructions,
            )
            llm_calls.append(ans_call)
            _record_call_fallbacks([ans_call], "answer", fallbacks)
            answer_text = ans_call.content
            provider_used = ans_call.provider
            model_used = ans_call.model_used
            any_fallback = any(c.fallback_used for c in llm_calls)
            fallback_reasons = [c.fallback_reason for c in llm_calls if c.fallback_used and c.fallback_reason]
            fallback_reason = "; ".join(fallback_reasons) if fallback_reasons else None
        except Exception as exc:
            err_cat = (
                exc.error_category
                if isinstance(exc, AllProvidersFailedError)
                else ("incompatible_model" if isinstance(exc, IncompatibleModelError) else "pipeline_error")
            )
            failed_provs = (
                exc.failed_providers
                if isinstance(exc, AllProvidersFailedError)
                else ([req_provider] if isinstance(exc, IncompatibleModelError) and req_provider else [])
            )
            retry_after_s = exc.retry_after_s if isinstance(exc, AllProvidersFailedError) else None
            errors.append(f"answer_generation_failed: {exc}")
            logger.exception("Intelligent RAG synthesis failed request_id=%s category=%s", request_id, err_cat)
            stage_timings["answer_generation_ms"] = round((time.perf_counter() - t5) * 1000, 2)
            stage_timings["total_ms"] = round((time.perf_counter() - t_start) * 1000, 2)
            any_fallback = any(c.fallback_used for c in llm_calls)
            trace = IntelligentPipelineTrace(
                request_id=request_id,
                session_id=self.vector_service.session_id,
                document_profile=profile,
                query_plan=query_plan,
                retrieved_chunks=records,
                retrieval_quality=quality_report,
                citation_validation=self.citation_service.validate("", records)[1],
                stage_timings_ms=stage_timings,
                llm_calls=len(llm_calls),
                requested_provider=req_provider,
                requested_model=req_model,
                provider_used=provider_used,
                model_used=model_used,
                token_usage=_aggregate_token_usage(llm_calls),
                fallback_used=any_fallback,
                fallback_timestamp=datetime.now(timezone.utc).isoformat() if any_fallback else None,
                fallback_events=fallbacks,
                errors=errors,
            )
            self._log_trace(question, trace)
            return IntelligentRunResult(
                success=False,
                answer="",
                model_used=model_used,
                provider_used=provider_used,
                requested_provider=req_provider,
                requested_model=req_model,
                processing_time=round(time.perf_counter() - t_start, 3),
                sources=[],
                trace=trace,
                error=str(exc),
                error_category=err_cat,
                failed_providers=failed_provs,
                retry_after_seconds=retry_after_s,
            )
        stage_timings["answer_generation_ms"] = round((time.perf_counter() - t5) * 1000, 2)

        # 7. Citation Validation
        t6 = time.perf_counter()
        validated_answer, citation_result = self.citation_service.validate(answer_text, records)
        stage_timings["citation_validation_ms"] = round((time.perf_counter() - t6) * 1000, 2)
        stage_timings["total_ms"] = round((time.perf_counter() - t_start) * 1000, 2)

        sources = (
            list(
                dict.fromkeys(
                    (
                        f"{r.file_name} — {r.location_label or 'Document body'}"
                        if r.document_type == "docx"
                        else f"{r.file_name} — Page {r.display_page}"
                    )
                    for r in records
                )
            )
            if include_sources
            else []
        )

        trace = IntelligentPipelineTrace(
            request_id=request_id,
            session_id=self.vector_service.session_id,
            document_profile=profile,
            query_plan=query_plan,
            retrieved_chunks=records,
            retrieval_quality=quality_report,
            citation_validation=citation_result,
            stage_timings_ms=stage_timings,
            llm_calls=len(llm_calls),
            requested_provider=req_provider,
            requested_model=req_model,
            provider_used=provider_used,
            model_used=model_used,
            token_usage=_aggregate_token_usage(llm_calls),
            fallback_used=any_fallback,
            fallback_timestamp=datetime.now(timezone.utc).isoformat() if any_fallback else None,
            fallback_events=fallbacks,
            errors=errors,
        )
        self._log_trace(question, trace)

        return IntelligentRunResult(
            success=True,
            answer=validated_answer,
            model_used=model_used,
            provider_used=provider_used,
            requested_provider=req_provider,
            requested_model=req_model,
            fallback_used=any_fallback,
            fallback_reason=fallback_reason,
            processing_time=round(time.perf_counter() - t_start, 3),
            sources=sources,
            trace=trace,
        )

    async def stream(
        self,
        *,
        question: str,
        model: str | None = None,
        provider: str | None = None,
        include_sources: bool = True,
        custom_instructions: str | None = None,
    ) -> AsyncGenerator[dict[str, Any], None]:
        """Yield structured events (status, plan, token, done, error) for SSE streaming."""
        request_id = str(uuid.uuid4())[:12]
        t_start = time.perf_counter()
        errors: list[str] = []

        yield {
            "event": "status",
            "data": {"stage": "planning", "message": "Profiling document & planning search queries..."},
        }

        req_provider: str | None = provider or self.settings.default_provider
        req_model: str | None = model
        try:
            req_provider, req_model = self._resolve_requested_pair(provider, model)
            (
                profile,
                query_plan,
                records,
                quality_report,
                stage_timings,
                llm_calls,
                fallbacks,
            ) = self._prepare_retrieval(
                question=question,
                model=req_model,
                provider=provider,
                request_id=request_id,
            )
        except (AllProvidersFailedError, IncompatibleModelError) as exc:
            err_cat = exc.error_category if isinstance(exc, AllProvidersFailedError) else "incompatible_model"
            failed_provs = exc.failed_providers if isinstance(exc, AllProvidersFailedError) else ([req_provider] if req_provider else [])
            retry_after_s = exc.retry_after_s if isinstance(exc, AllProvidersFailedError) else None
            yield {
                "event": "error",
                "data": {
                    "message": str(exc),
                    "partial_received": False,
                    "error_category": err_cat,
                    "failed_providers": failed_provs,
                    "retry_after_seconds": retry_after_s,
                    "provider": req_provider,
                },
            }
            return

        yield {
            "event": "status",
            "data": {
                "stage": "retrieving",
                "message": (
                    f"Retrieved {len(records)} evidence chunks across "
                    f"{len(query_plan.search_queries)} planned queries"
                ),
            },
        }

        t5 = time.perf_counter()
        answer_acc = ""
        provider_used: str | None = None
        model_used: str | None = None
        stream_pt: int | None = None
        stream_ct: int | None = None
        stream_tt: int | None = None
        stream_fallback_used = False
        stream_fallback_reason: str | None = None
        stream_requested_model: str | None = None

        try:
            async for ev in self.answer_service.stream(
                question=question,
                profile=profile,
                query_plan=query_plan,
                chunks=records,
                quality=quality_report,
                model=req_model,
                provider=provider,
                request_id=request_id,
                custom_instructions=custom_instructions,
            ):
                if ev.get("type") == "token":
                    tok = ev.get("content", "")
                    answer_acc += tok
                    yield {"event": "token", "data": {"content": tok}}
                elif ev.get("type") == "complete":
                    provider_used = ev.get("provider")
                    model_used = ev.get("model_used")
                    stream_pt = ev.get("prompt_tokens")
                    stream_ct = ev.get("completion_tokens")
                    stream_tt = ev.get("total_tokens")
                    stream_fallback_used = bool(ev.get("fallback_used"))
                    stream_fallback_reason = ev.get("fallback_reason")
                    stream_requested_model = ev.get("requested_model")
                    if stream_fallback_used:
                        fallbacks.append(
                            f"answer_model_fallback: {stream_requested_model}->{model_used} "
                            f"({stream_fallback_reason or 'failover'})"
                        )
        except StreamInterruptedError as exc:
            errors.append(f"answer_stream_interrupted: {exc}")
            yield {
                "event": "error",
                "data": {
                    "message": "Response generation was interrupted before completing.",
                    "partial_received": bool(answer_acc.strip()),
                    "error_category": "stream_interrupted",
                    "provider": req_provider,
                },
            }
            return
        except AllProvidersFailedError as exc:
            errors.append(f"answer_stream_failed: {exc}")
            yield {
                "event": "error",
                "data": {
                    "message": str(exc),
                    "partial_received": bool(answer_acc.strip()),
                    "error_category": exc.error_category,
                    "failed_providers": exc.failed_providers,
                    "retry_after_seconds": exc.retry_after_s,
                    "provider": req_provider,
                },
            }
            return
        except IncompatibleModelError as exc:
            errors.append(f"answer_stream_incompatible: {exc}")
            yield {
                "event": "error",
                "data": {
                    "message": str(exc),
                    "partial_received": False,
                    "error_category": "incompatible_model",
                    "provider": req_provider,
                },
            }
            return
        except Exception as exc:
            errors.append(f"answer_stream_failed: {exc}")
            yield {
                "event": "error",
                "data": {
                    "message": str(exc) or "Unable to generate a response right now. Please try again.",
                    "partial_received": bool(answer_acc.strip()),
                    "error_category": "stream_error",
                    "provider": req_provider,
                },
            }
            return

        if not answer_acc.strip():
            errors.append("empty_stream_answer")
            yield {
                "event": "error",
                "data": {
                    "message": "Unable to generate a response right now. Please try again.",
                    "partial_received": False,
                    "error_category": "empty_response",
                    "provider": req_provider,
                },
            }
            return

        stage_timings["answer_generation_ms"] = round((time.perf_counter() - t5) * 1000, 2)
        llm_calls.append(
            LLMCallResult(
                content=answer_acc,
                provider=provider_used or (req_provider or "unknown"),
                model_used=model_used or (req_model or self.settings.default_model),
                duration_ms=stage_timings["answer_generation_ms"],
                prompt_tokens=stream_pt,
                completion_tokens=stream_ct,
                total_tokens=stream_tt,
                requested_provider=req_provider,
                requested_model=stream_requested_model or req_model,
                fallback_used=stream_fallback_used,
                fallback_reason=stream_fallback_reason,
            )
        )

        t6 = time.perf_counter()
        validated_answer, citation_result = self.citation_service.validate(answer_acc, records)
        # If citation check appended a verification note, emit it as a final token so UI matches.
        if len(validated_answer) > len(answer_acc.strip()):
            extra = validated_answer[len(answer_acc.strip()) :]
            yield {"event": "token", "data": {"content": extra}}

        stage_timings["citation_validation_ms"] = round((time.perf_counter() - t6) * 1000, 2)
        stage_timings["total_ms"] = round((time.perf_counter() - t_start) * 1000, 2)

        sources = (
            list(
                dict.fromkeys(
                    (
                        f"{r.file_name} — {r.location_label or 'Document body'}"
                        if r.document_type == "docx"
                        else f"{r.file_name} — Page {r.display_page}"
                    )
                    for r in records
                )
            )
            if include_sources
            else []
        )
        any_fallback = any(c.fallback_used for c in llm_calls)
        reasons = [c.fallback_reason for c in llm_calls if c.fallback_used and c.fallback_reason]
        combined_fallback_reason = "; ".join(reasons) if reasons else None

        trace = IntelligentPipelineTrace(
            request_id=request_id,
            session_id=self.vector_service.session_id,
            document_profile=profile,
            query_plan=query_plan,
            retrieved_chunks=records,
            retrieval_quality=quality_report,
            citation_validation=citation_result,
            stage_timings_ms=stage_timings,
            llm_calls=len(llm_calls),
            requested_provider=req_provider,
            requested_model=req_model,
            provider_used=provider_used,
            model_used=model_used,
            token_usage=_aggregate_token_usage(llm_calls),
            fallback_used=any_fallback,
            fallback_timestamp=datetime.now(timezone.utc).isoformat() if any_fallback else None,
            fallback_events=fallbacks,
            errors=errors,
        )
        self._log_trace(question, trace)

        yield {
            "event": "done",
            "data": {
                "model_used": model_used,
                "provider_used": provider_used,
                "requested_provider": req_provider,
                "fallback_used": any_fallback,
                "fallback_reason": combined_fallback_reason,
                "processing_time": round(time.perf_counter() - t_start, 3),
                "sources": sources if include_sources else None,
                "pipeline_used": "intelligent",
                "intelligent_trace": trace.model_dump(),
            },
        }
