"""Visual Generation Routes (Downstream of Pipeline 1 & Pipeline 2).

Endpoints:
- POST /visuals/generate         – generate (or retry) a visual strictly from an existing final answer
- GET  /visuals/status/{req_id}  – poll async visual generation progress by request_id
- GET  /visuals/usage/summary    – public secret-free Cloudflare/visual usage & readiness telemetry
- GET  /visuals/generated/{id}   – serve stored PNG/JPEG/WebP/SVG securely scoped to session
- GET  /visuals/{visual_id}      – retrieve stored visual metadata for a session
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from ..config import get_settings, validate_cloudflare_visual_config
from ..services.session_vector_registry import is_valid_session_id
from ..visual_generation import (
    VisualGenerationInput,
    VisualGenerationMode,
    VisualImageStorage,
    VisualOrchestrator,
    VisualResult,
    get_visual_request_manager,
)
from .upload import require_session_id

router = APIRouter(prefix="/visuals", tags=["Visuals"])


class VisualGenerateRequest(BaseModel):
    """Request body for explicit or retry visual generation from a final answer."""

    request_id: str = Field(..., min_length=1, max_length=128)
    pipeline: Literal["existing", "intelligent"] = "intelligent"
    final_answer: str = Field(..., min_length=1)
    citations: list[str] = Field(default_factory=list)
    structured_data: dict[str, Any] | list[Any] | None = None
    document_metadata: dict[str, Any] | None = None
    mode: VisualGenerationMode | None = None
    force: bool = False


@router.post("/generate", response_model=VisualResult)
async def generate_visual_endpoint(
    request: VisualGenerateRequest,
    session_id: Annotated[str, Depends(require_session_id)],
) -> VisualResult:
    """Generate an infographic, architecture visual, or accurate chart from a final RAG answer."""
    if not request.final_answer.strip():
        raise HTTPException(
            status_code=400,
            detail="final_answer cannot be empty.",
        )

    orchestrator = VisualOrchestrator()
    inp = VisualGenerationInput(
        request_id=request.request_id,
        session_id=session_id,
        pipeline=request.pipeline,
        final_answer=request.final_answer,
        citations=request.citations,
        structured_data=request.structured_data,
        document_metadata=request.document_metadata,
        mode_override=request.mode,
    )
    return await orchestrator.generate_visual(inp, force_regenerate=request.force)


@router.get("/status/{request_id}", response_model=VisualResult)
async def get_visual_status(
    request_id: str,
    session_id: Annotated[str, Depends(require_session_id)],
) -> VisualResult:
    """Return current visual generation state for ``request_id`` (pending/processing/completed/failed)."""
    _ = session_id  # validates UUID session header on polling calls
    mgr = get_visual_request_manager()
    res = mgr.get_result(request_id)
    if res is None:
        return VisualResult(
            request_id=request_id,
            visual_status="skipped",
            visual_type="none",
            classification="not_suitable",
            reason="No visual job recorded for this request_id.",
        )
    return res


@router.get("/usage/summary")
async def get_visual_usage_summary() -> dict[str, Any]:
    """Secret-free visual generation configuration status and usage counters."""
    settings = get_settings()
    ready, reason = validate_cloudflare_visual_config(settings)
    return {
        "enabled": settings.enable_visual_generation,
        "mode": settings.visual_generation_mode,
        "provider": "cloudflare",
        "model": settings.cloudflare_image_model,
        "configured": ready,
        "unavailable_reason": reason,
        "steps": settings.visual_image_steps,
        "max_prompt_length": settings.visual_max_prompt_length,
        "timeout_seconds": settings.visual_image_timeout,
        "usage": get_visual_request_manager().snapshot(),
    }


@router.get("/generated/{visual_id}")
async def serve_generated_visual(
    visual_id: str,
    x_chat_session_id: Annotated[str | None, Header()] = None,
    session_id: Annotated[str | None, Query()] = None,
):
    """
    Serve stored generated image bytes securely.

    Validates session ownership via ``X-Chat-Session-Id`` header or ``?session_id=``
    query parameter (needed for browser ``<img>`` and download links).
    """
    hdr_sid = (x_chat_session_id or "").strip()
    qry_sid = (session_id or "").strip()
    if hdr_sid and qry_sid and hdr_sid != qry_sid:
        raise HTTPException(status_code=403, detail="Session identifier mismatch.")
    eff_sid = hdr_sid or qry_sid
    if not eff_sid or not is_valid_session_id(eff_sid):
        raise HTTPException(status_code=400, detail="Missing or invalid session identifier.")

    storage = VisualImageStorage()
    try:
        found = storage.get_visual_record(session_id=eff_sid, visual_id=visual_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if found is None:
        raise HTTPException(status_code=404, detail="Generated visual not found for this session.")

    rec, file_path = found
    mime_type = str(rec.get("mime_type") or "image/jpeg")
    return FileResponse(
        path=str(file_path),
        media_type=mime_type,
        headers={
            "Cache-Control": "private, max-age=3600",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/{visual_id}", response_model=VisualResult)
async def get_visual_metadata(
    visual_id: str,
    session_id: Annotated[str, Depends(require_session_id)],
) -> VisualResult:
    """Retrieve stored visual metadata and image URL for ``visual_id``."""
    storage = VisualImageStorage()
    try:
        found = storage.get_visual_record(session_id=session_id, visual_id=visual_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if found is None:
        raise HTTPException(status_code=404, detail="Visual metadata not found.")

    rec, _ = found
    meta_raw = rec.get("metadata") or {}
    return VisualResult.model_validate(meta_raw)
