"""Chat Conversation Export Routes (PDF & Microsoft Word DOCX).

Exposes:
- ``POST /export/pdf``  (and ``/api/export/pdf`` alias)
- ``POST /export/docx`` (and ``/api/export/docx`` alias)

Security & Isolation:
- Validates ``X-Chat-Session-Id`` (UUID v4) via ``require_session_id``.
- Embedded images & charts are resolved strictly through ``VisualImageStorage``
  for the authenticated session (never trusting arbitrary paths or external URLs).
- Document generation executes off the event loop using ``asyncio.to_thread``.
"""

from __future__ import annotations

import asyncio
import logging
import re
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response

from ..export import (
    ChatExportRequest,
    generate_conversation_docx,
    generate_conversation_pdf,
)
from .upload import require_session_id

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Export"])

_DOCX_MEDIA_TYPE = (
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
)


def _safe_download_filename(title: str | None, ext: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", (title or "").strip()).strip("-._")
    date_tag = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M")
    if slug:
        slug = slug[:48]
        return f"chat-export-{slug}-{date_tag}.{ext}"
    return f"chat-export-{date_tag}.{ext}"


async def _handle_export(
    *,
    fmt: str,
    payload: ChatExportRequest,
    session_id: str,
) -> Response:
    norm_fmt = fmt.strip().lower()
    if norm_fmt not in ("pdf", "docx"):
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported export format '{fmt}'. Choose 'pdf' or 'docx'.",
        )
    if payload.format and payload.format.lower() != norm_fmt:
        raise HTTPException(
            status_code=400,
            detail=f"Export format mismatch: endpoint expects '{norm_fmt}' but payload requested '{payload.format}'.",
        )

    selected = payload.select_ordered_exchanges()
    if not selected:
        raise HTTPException(
            status_code=400,
            detail="No Q&A exchanges selected for export. Select at least one Q&A pair.",
        )

    try:
        if norm_fmt == "pdf":
            content_bytes = await asyncio.to_thread(
                generate_conversation_pdf,
                payload,
                session_id=session_id,
            )
            media_type = "application/pdf"
        else:
            content_bytes = await asyncio.to_thread(
                generate_conversation_docx,
                payload,
                session_id=session_id,
            )
            media_type = _DOCX_MEDIA_TYPE
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Chat export (%s) failed for session=%s", norm_fmt, session_id)
        raise HTTPException(
            status_code=500,
            detail=f"Failed to generate {norm_fmt.upper()} export: {exc}",
        ) from exc

    filename = _safe_download_filename(
        payload.conversation_title or payload.session_name,
        norm_fmt,
    )
    return Response(
        content=content_bytes,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )


@router.post("/export/{export_format}")
@router.post("/api/export/{export_format}")
async def export_conversation(
    export_format: str,
    payload: ChatExportRequest,
    session_id: Annotated[str, Depends(require_session_id)],
) -> Response:
    """Export selected conversation Q&A exchanges as formatted A4 PDF or editable DOCX."""
    return await _handle_export(
        fmt=export_format,
        payload=payload,
        session_id=session_id,
    )
