"""
Chat Routes

Endpoints for asking questions and getting AI-generated answers.
Includes both a standard JSON endpoint and an SSE streaming endpoint.

Learning notes:
    - Both routes depend on ``get_vector_service`` (from upload routes), so every
      ask is scoped to the same ``X-Chat-Session-Id`` as the user's upload.
    - ``check_ask_rate_limit`` runs first (Depends order) to cap abuse per IP.
    - ``/ask`` waits for the full pipeline then returns JSON; ``/ask/stream``
      runs the same pipeline but then *simulates* token streaming by slicing
      the final answer (see ``_stream_pipeline``) — the LLM call itself is not
      token-streamed from the provider in this implementation.
"""

import json
import logging
import time
import uuid
from collections.abc import AsyncGenerator
from datetime import datetime, timezone

from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi.responses import JSONResponse, StreamingResponse

from ..agents.base_agent import AgentResult
from ..agents.pipeline import AgentPipeline
from ..commands import (
    SupabaseAuthError,
    SupabaseCommandRepository,
    SupabaseConfigError,
    SupabaseUpstreamError,
    assemble_command_execution,
    parse_slash_input,
    validate_supabase_config,
)
from ..intelligent_rag.orchestrator import IntelligentRAGOrchestrator
from ..models import (
    AgentStepInfo,
    AnswerResponse,
    BaselineChunkPreview,
    BaselineCompareSide,
    CompareRequest,
    CompareResponse,
    ComparisonSummary,
    IntelligentCompareSide,
    QuestionRequest,
)
from ..services.ip_rate_limit import check_ask_rate_limit
from ..services.llm_service import (
    AllProvidersFailedError,
    IncompatibleModelError,
    LLMService,
    MissingProviderKeyError,
    StreamInterruptedError,
)
from ..services.session_vector_registry import is_valid_session_id
from ..services.usage_counters import increment_chat_completions
from ..services.vector_store import VectorStoreService
from ..visual_generation import (
    VisualGenerationInput,
    VisualGenerationMode,
    VisualOrchestrator,
    VisualResult,
)
from .upload import get_vector_service

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Chat"])

# Global LLM service
_llm_service: LLMService | None = None


def _schedule_downstream_visual(
    *,
    request_id: str,
    vector_service: VectorStoreService,
    pipeline: str,
    final_answer: str,
    citations: list[str] | None = None,
    document_metadata: dict | None = None,
    visual_mode: VisualGenerationMode | None = None,
) -> VisualResult | None:
    """
    Safely hand off a completed RAG answer to the downstream Visual Generation Engine.

    Failure-isolated: never throws and never alters the RAG answer.
    """
    if not final_answer or not final_answer.strip():
        return None
    raw_sid = getattr(vector_service, "session_id", None)
    sid = str(raw_sid).strip() if raw_sid else ""
    if not sid or not is_valid_session_id(sid):
        # Test doubles without a real UUID session skip storage-backed scheduling cleanly.
        return None
    try:
        orchestrator = VisualOrchestrator()
        inp = VisualGenerationInput(
            request_id=request_id,
            session_id=sid,
            pipeline="intelligent" if pipeline == "intelligent" else "existing",
            final_answer=final_answer,
            citations=list(citations or []),
            document_metadata=document_metadata,
            mode_override=visual_mode,
        )
        return orchestrator.schedule_async(inp)
    except Exception as exc:
        logger.warning("Downstream visual scheduling failed (chat preserved): %s", exc)
        return None


def get_llm_service() -> LLMService:
    """Dependency to get LLM service."""
    global _llm_service
    if _llm_service is None:
        _llm_service = LLMService()
    return _llm_service


def set_llm_service(llm_service: LLMService):
    """Set global LLM service from main app."""
    global _llm_service
    _llm_service = llm_service


def _structured_ask_error_response(
    *,
    request_id: str,
    error_category: str,
    failed_providers: list[str] | None = None,
    retry_after_seconds: float | None = None,
    raw_error: str | None = None,
    default_status: int = 500,
) -> JSONResponse:
    """Return a structured, secret-free error JSON response for /ask failures."""
    providers = list(dict.fromkeys(failed_providers or []))
    prov_label = ", ".join(providers) if providers else "configured AI providers"
    retry_int = int(round(retry_after_seconds)) if retry_after_seconds and retry_after_seconds > 0 else None

    if error_category in ("incompatible_model",):
        status_code = 400
        retry_msg = raw_error or "Selected model does not match the selected LLM provider."
        detail = retry_msg
    elif error_category in ("missing_credentials",):
        status_code = 400
        retry_msg = raw_error or f"Provider ({prov_label}) credentials are not configured."
        detail = retry_msg
    elif error_category in ("rate_limit", "quota_exhausted"):
        status_code = 429
        if error_category == "quota_exhausted":
            retry_msg = (
                f"Daily free-tier quota exhausted on {prov_label}. "
                + (f"Retry after ~{retry_int}s or switch to another configured provider." if retry_int else "Switch to another configured provider or try again after quota reset.")
            )
        else:
            retry_msg = (
                f"Rate limit reached on {prov_label}. "
                + (f"Please retry after {retry_int}s." if retry_int else "Please wait a few seconds and retry.")
            )
        detail = retry_msg
    elif error_category in ("server_unavailable", "timeout", "connection_error"):
        status_code = 503
        retry_msg = f"Upstream AI provider ({prov_label}) is temporarily unavailable. Please retry shortly."
        detail = retry_msg
    elif error_category in ("empty_response", "model_unavailable", "auth_error", "provider_error"):
        status_code = 502
        retry_msg = f"AI provider ({prov_label}) failed to produce a valid response. Please try another model or retry."
        detail = retry_msg
    else:
        status_code = default_status
        retry_msg = "An internal pipeline error occurred. Please try again."
        detail = raw_error or retry_msg

    headers = {"Retry-After": str(retry_int)} if retry_int and status_code == 429 else None
    return JSONResponse(
        status_code=status_code,
        headers=headers,
        content={
            "detail": detail,
            "error_category": error_category,
            "failed_providers": providers,
            "retry_after_seconds": retry_int,
            "retry_message": retry_msg,
            "request_id": request_id,
        },
    )


def _extract_bearer_token(authorization: str | None) -> str:
    raw = (authorization or "").strip()
    if raw.lower().startswith("bearer "):
        return raw[7:].strip()
    return ""


def _resolve_chat_command(
    *,
    request: QuestionRequest | CompareRequest,
    vector_service: VectorStoreService,
    authorization: str | None,
) -> tuple[str, str | None, bool, bool, str | None]:
    """Resolve optional slash command (Supabase cloud or Guest template) into prompt parameters.

    Returns ``(effective_question, custom_instructions, effective_include_sources,
    require_docs, command_used)``.
    """
    parsed = parse_slash_input(request.question)
    has_explicit_cmd = bool(request.command_id or request.command_name or request.command_payload)
    if not has_explicit_cmd and parsed is None:
        return request.question, None, request.include_sources, True, None

    cmd_name_lookup = (request.command_name or (parsed[0] if parsed else "") or "").strip().lower()
    raw_input = parsed[1] if (parsed and (not cmd_name_lookup or parsed[0] == cmd_name_lookup)) else request.question

    doc_names = [
        str(d.get("file_name") or "").strip()
        for d in (vector_service.list_documents() if vector_service.is_ready else [])
        if d.get("file_name")
    ]

    token = _extract_bearer_token(authorization)
    resolved_item = None

    if token and not request.command_payload:
        configured, _ = validate_supabase_config()
        if configured:
            repo = SupabaseCommandRepository()
            try:
                user = repo.verify_user(token)
                if request.command_id:
                    resolved_item = repo.get_by_id(
                        access_token=token,
                        user_id=user.id,
                        command_id=request.command_id,
                    )
                if resolved_item is None and cmd_name_lookup:
                    resolved_item = repo.get_by_name(
                        access_token=token,
                        user_id=user.id,
                        name=cmd_name_lookup,
                    )
            except SupabaseAuthError as exc:
                raise HTTPException(status_code=401, detail=str(exc)) from exc
            except SupabaseConfigError as exc:
                raise HTTPException(status_code=503, detail=str(exc)) from exc
            except SupabaseUpstreamError as exc:
                raise HTTPException(status_code=502, detail=str(exc)) from exc

            if resolved_item is None and (request.command_id or request.command_name or parsed):
                raise HTTPException(
                    status_code=404,
                    detail=f"Slash command '{cmd_name_lookup or request.command_id}' was not found.",
                )

    if resolved_item is not None:
        assembled = assemble_command_execution(
            command_name=resolved_item.name,
            instructions=resolved_item.instructions,
            configuration=resolved_item.configuration,
            raw_input=raw_input,
            variable_values=request.command_variables,
            recent_history=request.conversation_history,
            document_names=doc_names,
            include_documents_summary=resolved_item.configuration.include_uploaded_docs,
        )
        if assembled.missing_required_variables:
            raise HTTPException(
                status_code=422,
                detail={
                    "detail": (
                        f"Missing required variable(s) for {resolved_item.name}: "
                        + ", ".join(assembled.missing_required_variables)
                    ),
                    "error_category": "missing_command_variables",
                    "command_name": resolved_item.name,
                    "missing_variables": assembled.missing_required_variables,
                },
            )
        if token:
            try:
                SupabaseCommandRepository().record_execution(
                    access_token=token,
                    user_id=resolved_item.user_id,
                    command_id=resolved_item.id,
                )
            except Exception:
                pass
        return (
            assembled.effective_question,
            assembled.custom_instructions,
            bool(request.include_sources or assembled.include_citations),
            assembled.include_uploaded_docs,
            resolved_item.name,
        )

    if request.command_payload is not None:
        cp = request.command_payload
        assembled = assemble_command_execution(
            command_name=cp.name,
            instructions=cp.instructions,
            configuration=cp.configuration,
            raw_input=raw_input,
            variable_values=request.command_variables,
            recent_history=request.conversation_history,
            document_names=doc_names,
            include_documents_summary=cp.configuration.include_uploaded_docs,
        )
        if assembled.missing_required_variables:
            raise HTTPException(
                status_code=422,
                detail={
                    "detail": (
                        f"Missing required variable(s) for {cp.name}: "
                        + ", ".join(assembled.missing_required_variables)
                    ),
                    "error_category": "missing_command_variables",
                    "command_name": cp.name,
                    "missing_variables": assembled.missing_required_variables,
                },
            )
        return (
            assembled.effective_question,
            assembled.custom_instructions,
            bool(request.include_sources or assembled.include_citations),
            assembled.include_uploaded_docs,
            cp.name,
        )

    return request.question, None, request.include_sources, True, None


@router.post("/ask", response_model=AnswerResponse)
async def ask_question(
    request: QuestionRequest,
    _: None = Depends(check_ask_rate_limit),  # underscore = "fire-and-forget" dependency side effect only
    authorization: Annotated[str | None, Header()] = None,
    vector_service: VectorStoreService = Depends(get_vector_service),
    llm_service: LLMService = Depends(get_llm_service),
):
    """
    Ask a question about uploaded documents or execute a custom slash command.
    """
    (
        eff_question,
        custom_instructions,
        eff_include_sources,
        require_docs,
        command_used,
    ) = _resolve_chat_command(
        request=request,
        vector_service=vector_service,
        authorization=authorization,
    )

    if require_docs and not vector_service.is_ready:
        raise HTTPException(
            status_code=400,
            detail="No documents have been loaded. Please upload a PDF or Word (.docx) document first.",
        )

    request_id = str(uuid.uuid4())[:12]
    started_at = datetime.now(timezone.utc).isoformat()
    t_req = time.perf_counter()

    try:
        if custom_instructions and not require_docs:
            t_llm = time.perf_counter()
            res = llm_service.generate_answer_with_meta(
                question=eff_question,
                context_docs=[],
                model=request.model,
                selected_provider=request.provider,
                request_id=request_id,
                custom_instructions=custom_instructions,
            )
            increment_chat_completions()
            visual = _schedule_downstream_visual(
                request_id=request_id,
                vector_service=vector_service,
                pipeline=request.pipeline,
                final_answer=res.content,
                citations=None,
                visual_mode=request.visual_mode,
            )
            return AnswerResponse(
                answer=res.content,
                request_id=request_id,
                model_used=res.model_used,
                provider_used=res.provider,
                requested_provider=res.requested_provider,
                fallback_used=res.fallback_used,
                fallback_reason=res.fallback_reason,
                sources=None,
                processing_time=round(time.perf_counter() - t_llm, 3),
                pipeline_used=request.pipeline,
                command_used=command_used,
                visual=visual,
            )

        if request.pipeline == "intelligent":
            orchestrator = IntelligentRAGOrchestrator(vector_service, llm_service)
            intel_res = orchestrator.run(
                question=eff_question,
                model=request.model,
                provider=request.provider,
                include_sources=eff_include_sources,
                custom_instructions=custom_instructions,
            )
            if not intel_res.success or not intel_res.answer.strip():
                err_cat = "empty_response" if intel_res.success else (intel_res.error_category or "pipeline_error")
                logger.warning(
                    "chat_request request_id=%s pipeline=intelligent streaming=False "
                    "started_at=%s selected_provider=%s requested_model=%s actual_provider=%s actual_model=%s "
                    "status=failed error_category=%s failed_providers=%s",
                    request_id,
                    started_at,
                    request.provider or "-",
                    request.model,
                    intel_res.provider_used,
                    intel_res.model_used,
                    err_cat,
                    intel_res.failed_providers,
                )
                return _structured_ask_error_response(
                    request_id=request_id,
                    error_category=err_cat,
                    failed_providers=intel_res.failed_providers,
                    retry_after_seconds=intel_res.retry_after_seconds,
                    raw_error=intel_res.error,
                    default_status=502 if intel_res.success else 500,
                )
            increment_chat_completions()
            logger.info(
                "chat_request request_id=%s pipeline=intelligent streaming=False "
                "started_at=%s selected_provider=%s requested_model=%s actual_provider=%s actual_model=%s "
                "fallbacks=%s status=200 char_count=%d total_ms=%.2f",
                request_id,
                started_at,
                request.provider or "-",
                request.model,
                intel_res.provider_used,
                intel_res.model_used,
                intel_res.trace.fallback_events,
                len(intel_res.answer),
                (time.perf_counter() - t_req) * 1000,
            )
            visual = _schedule_downstream_visual(
                request_id=request_id,
                vector_service=vector_service,
                pipeline="intelligent",
                final_answer=intel_res.answer,
                citations=intel_res.sources,
                document_metadata=(
                    intel_res.trace.document_profile.model_dump()
                    if intel_res.trace.document_profile
                    else None
                ),
                visual_mode=request.visual_mode,
            )
            return AnswerResponse(
                answer=intel_res.answer,
                request_id=request_id,
                model_used=intel_res.model_used,
                provider_used=intel_res.provider_used,
                requested_provider=intel_res.requested_provider,
                fallback_used=intel_res.fallback_used,
                fallback_reason=intel_res.fallback_reason,
                processing_time=intel_res.processing_time,
                sources=intel_res.sources if eff_include_sources else None,
                pipeline_used="intelligent",
                command_used=command_used,
                intelligent_trace=intel_res.trace,
                visual=visual,
            )

        pipeline = AgentPipeline(vector_service, llm_service)
        result = pipeline.run(
            question=eff_question,
            model=request.model,
            provider=request.provider,
            include_sources=eff_include_sources,
            custom_instructions=custom_instructions,
        )

        if not result.success or not (result.answer or "").strip():
            llm_meta = result.context.get("llm_error_meta") if isinstance(result.context, dict) else None
            err_cat = (
                "empty_response"
                if result.success
                else (llm_meta.get("error_category") if isinstance(llm_meta, dict) else "pipeline_error")
            )
            failed_provs = llm_meta.get("failed_providers", []) if isinstance(llm_meta, dict) else []
            retry_after_s = llm_meta.get("retry_after_seconds") if isinstance(llm_meta, dict) else None
            logger.warning(
                "chat_request request_id=%s pipeline=existing streaming=False "
                "started_at=%s selected_provider=%s requested_model=%s actual_model=%s status=failed "
                "error_category=%s",
                request_id,
                started_at,
                request.provider or "-",
                request.model,
                result.model_used,
                err_cat,
            )
            return _structured_ask_error_response(
                request_id=request_id,
                error_category=str(err_cat or "pipeline_error"),
                failed_providers=list(failed_provs),
                retry_after_seconds=retry_after_s,
                raw_error=result.error,
                default_status=502 if result.success else 500,
            )

        increment_chat_completions()
        retrieval_ms = result.agent_results[0].duration_ms if result.agent_results else 0.0
        llm_ms = round(float(result.context.get("llm_processing_time", 0.0)) * 1000, 2)
        logger.info(
            "chat_request request_id=%s pipeline=existing streaming=False "
            "started_at=%s selected_provider=%s actual_provider=%s requested_model=%s actual_model=%s status=200 "
            "retrieval_ms=%.2f llm_ms=%.2f char_count=%d total_ms=%.2f",
            request_id,
            started_at,
            request.provider or "-",
            result.provider_used,
            request.model,
            result.model_used,
            retrieval_ms,
            llm_ms,
            len(result.answer or ""),
            (time.perf_counter() - t_req) * 1000,
        )

        visual = _schedule_downstream_visual(
            request_id=request_id,
            vector_service=vector_service,
            pipeline="existing",
            final_answer=result.answer or "",
            citations=result.sources,
            visual_mode=request.visual_mode,
        )
        return AnswerResponse(
            answer=result.answer or "",
            request_id=request_id,
            model_used=result.model_used,
            provider_used=result.provider_used,
            requested_provider=result.requested_provider,
            fallback_used=result.fallback_used,
            fallback_reason=result.fallback_reason,
            processing_time=result.processing_time,
            sources=result.sources if eff_include_sources else None,
            pipeline_used="existing",
            command_used=command_used,
            visual=visual,
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Error processing question")
        raise HTTPException(
            status_code=500,
            detail=f"Error processing question: {str(e)}",
        ) from e


# ---------------------------------------------------------------------------
# SSE Streaming endpoint
# ---------------------------------------------------------------------------

def _format_stream_error_payload(exc: Exception, *, partial_received: bool) -> dict:
    msg = str(exc) or "Unable to generate a response right now. Please try again."
    if isinstance(exc, IncompatibleModelError):
        return {
            "message": msg,
            "partial_received": partial_received,
            "error_category": "incompatible_model",
        }
    if isinstance(exc, MissingProviderKeyError):
        return {
            "message": msg,
            "partial_received": partial_received,
            "error_category": "missing_credentials",
            "failed_providers": exc.failed_providers,
        }
    if isinstance(exc, AllProvidersFailedError):
        return {
            "message": msg,
            "partial_received": partial_received,
            "error_category": exc.error_category,
            "failed_providers": exc.failed_providers,
            "retry_after_seconds": exc.retry_after_s,
        }
    low = msg.lower()
    if "429" in low or "rate limit" in low or "rate_limit" in low:
        return {
            "message": "AI provider rate limit reached right now. Please wait a few seconds and try again.",
            "partial_received": partial_received,
            "error_category": "rate_limit",
        }
    if "404" in low or "unavailable for free" in low:
        return {
            "message": "Selected model is currently unavailable; please try another model.",
            "partial_received": partial_received,
            "error_category": "model_unavailable",
        }
    return {
        "message": msg,
        "partial_received": partial_received,
        "error_category": "stream_error",
    }


async def _stream_pipeline(
    question: str,
    model: str | None,
    include_sources: bool,
    vector_service: VectorStoreService,
    llm_service: LLMService,
    provider: str | None = None,
    visual_mode: VisualGenerationMode | None = None,
    custom_instructions: str | None = None,
    include_uploaded_docs: bool = True,
    command_used: str | None = None,
) -> AsyncGenerator[str, None]:
    """Yield SSE events as the pipeline progresses."""
    start = time.time()
    request_id = str(uuid.uuid4())[:12]
    started_at = datetime.now(timezone.utc).isoformat()
    answer = ""
    chunk_count = 0
    model_used = None
    actual_provider = None
    finish_reason = None

    def sse(event: str, data: dict) -> str:
        return f"event: {event}\ndata: {json.dumps(data)}\n\n"

    yield sse("status", {"stage": "starting", "message": "Pipeline started"})

    try:
        pipeline = AgentPipeline(vector_service, llm_service)

        context: dict = {
            "question": question,
            "model": model,
            "provider": provider,
            "include_sources": include_sources,
            "retrieval_k": pipeline.retrieval_k,
            "request_id": request_id,
            "custom_instructions": custom_instructions,
        }
        results: list[AgentResult] = []
        total_ms = 0.0
        retrieval_ms = 0.0

        if include_uploaded_docs:
            # 1) Extractor
            ok, chunks, ms, err = pipeline._step(pipeline.extractor, question, context, results)
            total_ms += ms
            if not ok:
                yield sse("error", {"message": err or "Extractor failed", "partial_received": False})
                return
            retrieval_ms = ms

            # 2) Analyzer
            ok, filtered, ms, err = pipeline._step(pipeline.analyzer, chunks, context, results)
            total_ms += ms
            if not ok:
                yield sse("error", {"message": err or "Analyzer failed", "partial_received": False})
                return

            # 3) Preprocessor
            ok, cleaned, ms, err = pipeline._step(
                pipeline.preprocessor, filtered, context, results
            )
            total_ms += ms
            if not ok:
                yield sse("error", {"message": err or "Preprocessor failed", "partial_received": False})
                return

            # 4) Optimizer
            ok, optimised_pair, ms, err = pipeline._step(
                pipeline.optimizer, (question, cleaned), context, results
            )
            total_ms += ms
            if not ok:
                yield sse("error", {"message": err or "Optimizer failed", "partial_received": False})
                return
            stream_question, optimised_chunks = optimised_pair
        else:
            stream_question, optimised_chunks = question, []

        # 5) Synthesizer (true provider token stream)
        t_llm = time.perf_counter()
        fallback_used = False
        fallback_reason: str | None = None
        async for event in llm_service.stream_answer_with_failover(
            question=stream_question,
            context_docs=optimised_chunks,
            model=model,
            selected_provider=provider,
            request_id=request_id,
            custom_instructions=custom_instructions,
        ):
            if event.get("type") == "token":
                content = event.get("content", "")
                if content:
                    answer += content
                    chunk_count += 1
                    yield sse("token", {"content": content})
            elif event.get("type") == "complete":
                model_used = event.get("model_used")
                actual_provider = event.get("provider")
                finish_reason = event.get("finish_reason")
                fallback_used = bool(event.get("fallback_used"))
                fallback_reason = event.get("fallback_reason")
        llm_ms = round((time.perf_counter() - t_llm) * 1000, 2)

        if not answer.strip():
            logger.warning(
                "chat_request request_id=%s pipeline=existing streaming=True "
                "started_at=%s requested_model=%s actual_provider=%s actual_model=%s "
                "chunk_count=%d char_count=0 finish_reason=%s status=empty error_category=empty_response",
                request_id,
                started_at,
                model,
                actual_provider,
                model_used,
                chunk_count,
                finish_reason,
            )
            yield sse(
                "error",
                {
                    "message": "Unable to generate a response right now. Please try again.",
                    "partial_received": False,
                    "error_category": "empty_response",
                },
            )
            return

        context["model_used"] = model_used
        context["answer_length"] = len(answer)

        # 6) Validator & 7) Assembler
        if include_uploaded_docs:
            ok, validated, ms, err = pipeline._step(pipeline.validator, answer, context, results)
            total_ms += ms
            if not ok:
                yield sse(
                    "error",
                    {
                        "message": err or "Validator failed",
                        "partial_received": bool(answer.strip()),
                        "error_category": "validation_error",
                    },
                )
                return

            ok, assembled, ms, err = pipeline._step(
                pipeline.assembler, validated, context, results
            )
            total_ms += ms
            if not ok:
                yield sse(
                    "error",
                    {
                        "message": err or "Assembler failed",
                        "partial_received": bool(answer.strip()),
                        "error_category": "assembler_error",
                    },
                )
                return
        else:
            validated = answer
            assembled = {"answer": answer, "model_used": model_used, "sources": None}

        increment_chat_completions()
        logger.info(
            "chat_request request_id=%s pipeline=existing streaming=True "
            "started_at=%s requested_model=%s actual_provider=%s actual_model=%s "
            "fallback_used=%s fallback_reason=%s status=200 retrieval_ms=%.2f llm_ms=%.2f "
            "chunk_count=%d char_count=%d finish_reason=%s",
            request_id,
            started_at,
            model,
            actual_provider,
            assembled.get("model_used") or model_used,
            fallback_used,
            fallback_reason or "-",
            retrieval_ms,
            llm_ms,
            chunk_count,
            len(answer),
            finish_reason,
        )

        # Final metadata event
        final_answer_text = assembled.get("answer") or validated or answer
        visual = _schedule_downstream_visual(
            request_id=request_id,
            vector_service=vector_service,
            pipeline="existing",
            final_answer=final_answer_text,
            citations=assembled.get("sources"),
            visual_mode=visual_mode,
        )
        done_payload = {
            "request_id": request_id,
            "model_used": assembled.get("model_used") or context.get("model_used"),
            "provider_used": actual_provider,
            "requested_provider": provider or getattr(llm_service, "default_provider", None),
            "fallback_used": fallback_used,
            "fallback_reason": fallback_reason,
            "processing_time": round(total_ms / 1000, 3)
            if total_ms > 0
            else round(time.time() - start, 3),
            "sources": assembled.get("sources") if include_uploaded_docs else None,
            "pipeline_used": "existing",
            "command_used": command_used,
        }
        if visual is not None:
            done_payload["visual"] = visual.model_dump()
        yield sse("done", done_payload)

    except StreamInterruptedError as exc:
        logger.warning(
            "chat_request request_id=%s pipeline=existing streaming=True "
            "started_at=%s requested_model=%s chunk_count=%d char_count=%d "
            "status=interrupted error_category=stream_interrupted error=%s",
            request_id,
            started_at,
            model,
            chunk_count,
            len(answer),
            exc,
        )
        yield sse(
            "error",
            {
                "message": "Response generation was interrupted before completing.",
                "partial_received": bool(answer.strip()),
                "error_category": "stream_interrupted",
            },
        )
    except Exception as exc:
        logger.exception("Streaming pipeline error request_id=%s", request_id)
        yield sse(
            "error",
            _format_stream_error_payload(exc, partial_received=bool(answer.strip())),
        )


async def _stream_intelligent_pipeline(
    question: str,
    model: str | None,
    include_sources: bool,
    vector_service: VectorStoreService,
    llm_service: LLMService,
    provider: str | None = None,
    visual_mode: VisualGenerationMode | None = None,
    custom_instructions: str | None = None,
    command_used: str | None = None,
) -> AsyncGenerator[str, None]:
    """Yield SSE events for Pipeline 2 (Intelligent RAG)."""

    def sse(event: str, data: dict) -> str:
        return f"event: {event}\ndata: {json.dumps(data)}\n\n"

    partial_emitted = False
    acc_tokens: list[str] = []
    try:
        orchestrator = IntelligentRAGOrchestrator(vector_service, llm_service)
        async for ev in orchestrator.stream(
            question=question,
            model=model,
            provider=provider,
            include_sources=include_sources,
            custom_instructions=custom_instructions,
        ):
            name = ev["event"]
            payload = ev["data"]
            if name == "token":
                tok = str(payload.get("content", ""))
                acc_tokens.append(tok)
                if tok.strip():
                    partial_emitted = True
            if name == "done":
                increment_chat_completions()
                streamed_answer = "".join(acc_tokens).strip()
                trace_dict = payload.get("intelligent_trace") if isinstance(payload, dict) else None
                req_id = (
                    trace_dict.get("request_id")
                    if isinstance(trace_dict, dict) and trace_dict.get("request_id")
                    else str(uuid.uuid4())[:12]
                )
                doc_prof = (
                    trace_dict.get("document_profile")
                    if isinstance(trace_dict, dict)
                    else None
                )
                visual = _schedule_downstream_visual(
                    request_id=req_id,
                    vector_service=vector_service,
                    pipeline="intelligent",
                    final_answer=streamed_answer,
                    citations=payload.get("sources") if isinstance(payload, dict) else None,
                    document_metadata=doc_prof if isinstance(doc_prof, dict) else None,
                    visual_mode=visual_mode,
                )
                if isinstance(payload, dict):
                    payload["request_id"] = req_id
                    if command_used:
                        payload["command_used"] = command_used
                    if visual is not None:
                        payload["visual"] = visual.model_dump()
            yield sse(name, payload)
    except StreamInterruptedError as exc:
        logger.warning("Intelligent streaming interrupted mid-response: %s", exc)
        yield sse(
            "error",
            {
                "message": "Response generation was interrupted before completing.",
                "partial_received": partial_emitted or exc.partial_received,
                "error_category": "stream_interrupted",
            },
        )
    except Exception as exc:
        logger.exception("Intelligent streaming pipeline error")
        yield sse(
            "error",
            _format_stream_error_payload(exc, partial_received=partial_emitted),
        )


@router.post("/ask/stream")
async def ask_question_stream(
    request: QuestionRequest,
    _: None = Depends(check_ask_rate_limit),
    authorization: Annotated[str | None, Header()] = None,
    vector_service: VectorStoreService = Depends(get_vector_service),
    llm_service: LLMService = Depends(get_llm_service),
):
    """
    SSE streaming variant of /ask.
    """
    (
        eff_question,
        custom_instructions,
        eff_include_sources,
        require_docs,
        command_used,
    ) = _resolve_chat_command(
        request=request,
        vector_service=vector_service,
        authorization=authorization,
    )

    if require_docs and not vector_service.is_ready:
        raise HTTPException(
            status_code=400,
            detail="No documents have been loaded. Please upload a PDF or Word (.docx) document first.",
        )

    use_intel = request.pipeline == "intelligent" and require_docs
    generator = (
        _stream_intelligent_pipeline(
            question=eff_question,
            model=request.model,
            provider=request.provider,
            include_sources=eff_include_sources,
            vector_service=vector_service,
            llm_service=llm_service,
            visual_mode=request.visual_mode,
            custom_instructions=custom_instructions,
            command_used=command_used,
        )
        if use_intel
        else _stream_pipeline(
            question=eff_question,
            model=request.model,
            provider=request.provider,
            include_sources=eff_include_sources,
            vector_service=vector_service,
            llm_service=llm_service,
            visual_mode=request.visual_mode,
            custom_instructions=custom_instructions,
            include_uploaded_docs=require_docs,
            command_used=command_used,
        )
    )

    return StreamingResponse(
        generator,
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


def _build_baseline_chunks(context: dict) -> list[BaselineChunkPreview]:
    raw_chunks = context.get("optimized_chunks") or []
    previews: list[BaselineChunkPreview] = []
    for doc in raw_chunks:
        meta = getattr(doc, "metadata", {}) or {}
        doc_name = meta.get("document_name") or meta.get("source_file") or meta.get("source")
        doc_type = str(
            meta.get("document_type")
            or ("docx" if str(doc_name or "").lower().endswith(".docx") else "pdf")
        ).lower()
        if doc_type == "docx":
            page = 0
            display_page = 0
        else:
            raw_page = meta.get("page", 0)
            page = int(raw_page) if str(raw_page).lstrip("-").isdigit() else 0
            display_page = page + 1 if page >= 0 else 1
        raw_cidx = meta.get("chunk_index")
        cidx = int(raw_cidx) if raw_cidx is not None and str(raw_cidx).lstrip("-").isdigit() else None
        previews.append(
            BaselineChunkPreview(
                page=page,
                display_page=display_page,
                document_type=doc_type,
                location_label=meta.get("location_label"),
                chunk_index=cidx,
                file_name=doc_name,
                text=getattr(doc, "page_content", ""),
            )
        )
    return previews


def _build_comparison_summary(
    existing_side: BaselineCompareSide,
    intelligent_side: IntelligentCompareSide,
) -> ComparisonSummary:
    existing_pages = sorted({c.display_page for c in existing_side.retrieved_chunks if c.display_page > 0})
    intel_pages = sorted({c.display_page for c in intelligent_side.trace.retrieved_chunks if c.display_page > 0})
    additional_pages = sorted(set(intel_pages) - set(existing_pages))

    qual = intelligent_side.trace.retrieval_quality
    notes: list[str] = []
    if additional_pages:
        notes.append(
            f"Intelligent RAG retrieved evidence from additional page(s): {', '.join(str(p) for p in additional_pages)}."
        )
    else:
        existing_docs = {c.file_name for c in existing_side.retrieved_chunks if c.file_name}
        intel_docs = {c.file_name for c in intelligent_side.trace.retrieved_chunks if c.file_name}
        extra_docs = sorted(intel_docs - existing_docs)
        if extra_docs:
            notes.append(
                f"Intelligent RAG retrieved evidence from additional document(s): {', '.join(extra_docs)}."
            )
        else:
            notes.append("Both pipelines retrieved evidence from overlapping document locations.")

    if qual.dimensions_total > 0:
        notes.append(
            f"Evaluation framework coverage: {len(qual.dimensions_covered)}/{qual.dimensions_total} dimension(s) covered."
        )
    if qual.missing_dimensions:
        notes.append(
            f"Unverified / missing evidence dimensions: {', '.join(qual.missing_dimensions)}."
        )
    if intelligent_side.trace.citation_validation.has_unverified_citations:
        notes.append(intelligent_side.trace.citation_validation.validation_note)

    return ComparisonSummary(
        existing_chunk_count=len(existing_side.retrieved_chunks),
        intelligent_chunk_count=len(intelligent_side.trace.retrieved_chunks),
        existing_unique_pages=existing_pages,
        intelligent_unique_pages=intel_pages,
        additional_pages_in_intelligent=additional_pages,
        generated_query_count=len(intelligent_side.trace.query_plan.search_queries),
        dimensions_total=qual.dimensions_total,
        dimensions_covered=qual.dimensions_covered,
        missing_dimensions=qual.missing_dimensions,
        existing_answer_chars=len(existing_side.answer),
        intelligent_answer_chars=len(intelligent_side.answer),
        existing_time_s=existing_side.processing_time,
        intelligent_time_s=intelligent_side.processing_time,
        notes=notes,
    )


@router.post("/compare", response_model=CompareResponse)
async def compare_pipelines(
    request: CompareRequest,
    _: None = Depends(check_ask_rate_limit),
    authorization: Annotated[str | None, Header()] = None,
    vector_service: VectorStoreService = Depends(get_vector_service),
    llm_service: LLMService = Depends(get_llm_service),
):
    """
    Execute Pipeline 1 (Existing RAG) and Pipeline 2 (Intelligent RAG) independently
    on the exact same uploaded document, session, question, and model configuration.
    """
    (
        eff_question,
        custom_instructions,
        eff_include_sources,
        _require_docs,
        _command_used,
    ) = _resolve_chat_command(
        request=request,
        vector_service=vector_service,
        authorization=authorization,
    )

    if not vector_service.is_ready:
        raise HTTPException(
            status_code=400,
            detail="No documents have been loaded. Please upload a PDF or Word (.docx) document first.",
        )

    # Run Pipeline 1 (Existing RAG) independently
    compare_id = str(uuid.uuid4())[:10]
    existing_req_id = f"{compare_id}_existing"
    t1 = time.perf_counter()
    baseline_pipeline = AgentPipeline(vector_service, llm_service)
    base_res = baseline_pipeline.run(
        question=eff_question,
        model=request.model,
        provider=request.provider,
        include_sources=eff_include_sources,
        custom_instructions=custom_instructions,
    )
    base_elapsed = round(
        base_res.processing_time if base_res.processing_time > 0 else (time.perf_counter() - t1),
        3,
    )
    existing_visual = (
        _schedule_downstream_visual(
            request_id=existing_req_id,
            vector_service=vector_service,
            pipeline="existing",
            final_answer=base_res.answer or "",
            citations=base_res.sources,
            visual_mode=request.visual_mode,
        )
        if base_res.success and (base_res.answer or "").strip()
        else None
    )
    existing_side = BaselineCompareSide(
        request_id=existing_req_id,
        success=base_res.success,
        answer=base_res.answer or (f"Error: {base_res.error}" if base_res.error else ""),
        model_used=base_res.model_used,
        provider_used=base_res.provider_used,
        requested_provider=base_res.requested_provider,
        fallback_used=base_res.fallback_used,
        fallback_reason=base_res.fallback_reason,
        processing_time=base_elapsed,
        sources=base_res.sources or [],
        retrieved_chunks=_build_baseline_chunks(base_res.context),
        agent_steps=[
            AgentStepInfo(
                agent=str(ar.metadata.get("agent", f"step_{idx + 1}")),
                input_summary="",
                output_summary="ok" if ar.success else (ar.error or "failed"),
                duration_ms=round(ar.duration_ms, 2),
            )
            for idx, ar in enumerate(base_res.agent_results)
        ],
        visual=existing_visual,
        error=base_res.error,
    )

    # Run Pipeline 2 (Intelligent RAG) independently (no shared mutable state)
    orchestrator = IntelligentRAGOrchestrator(vector_service, llm_service)
    intel_res = orchestrator.run(
        question=eff_question,
        model=request.model,
        provider=request.provider,
        include_sources=eff_include_sources,
        custom_instructions=custom_instructions,
    )
    intel_req_id = intel_res.trace.request_id or f"{compare_id}_intelligent"
    intelligent_visual = (
        _schedule_downstream_visual(
            request_id=intel_req_id,
            vector_service=vector_service,
            pipeline="intelligent",
            final_answer=intel_res.answer or "",
            citations=intel_res.sources,
            document_metadata=(
                intel_res.trace.document_profile.model_dump()
                if intel_res.trace.document_profile
                else None
            ),
            visual_mode=request.visual_mode,
        )
        if intel_res.success and (intel_res.answer or "").strip()
        else None
    )
    intelligent_side = IntelligentCompareSide(
        request_id=intel_req_id,
        success=intel_res.success,
        answer=intel_res.answer or (f"Error: {intel_res.error}" if intel_res.error else ""),
        model_used=intel_res.model_used,
        provider_used=intel_res.provider_used,
        requested_provider=intel_res.requested_provider,
        fallback_used=intel_res.fallback_used,
        fallback_reason=intel_res.fallback_reason,
        processing_time=intel_res.processing_time,
        sources=intel_res.sources,
        trace=intel_res.trace,
        visual=intelligent_visual,
        error=intel_res.error,
    )

    if not existing_side.success and not intelligent_side.success:
        if intel_res.error_category in ("incompatible_model", "missing_credentials"):
            status_code = 400
        elif intel_res.error_category in ("rate_limit", "quota_exhausted"):
            status_code = 429
        else:
            status_code = 500
        raise HTTPException(
            status_code=status_code,
            detail=existing_side.error or intelligent_side.error or "Both pipelines failed.",
        )

    increment_chat_completions()
    summary = _build_comparison_summary(existing_side, intelligent_side)

    return CompareResponse(
        question=request.question,
        session_id=vector_service.session_id,
        model_requested=request.model,
        provider_requested=request.provider or getattr(llm_service, "default_provider", None),
        existing=existing_side,
        intelligent=intelligent_side,
        summary=summary,
    )
