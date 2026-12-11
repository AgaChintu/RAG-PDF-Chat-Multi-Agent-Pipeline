"""Secure Local Image Storage for Generated Visuals.

Saves generated images and accurate SVG charts under:
    backend/<visual_storage_dir>/<session_id>/<visual_id>.<ext>

Security guarantees:
- Session ID must pass strict UUID validation (`is_valid_session_id`).
- `visual_id` is restricted to `[A-Za-z0-9_-]{8,96}` (no path traversal).
- Path resolution asserts `target.resolve().is_relative_to(session_dir.resolve())`.
- Never stores or leaks host filesystem paths in returned metadata.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..config import Settings, get_settings
from ..services.session_vector_registry import is_valid_session_id
from .schemas import VisualResult

logger = logging.getLogger(__name__)

_SAFE_VISUAL_ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,96}$")
_BACKEND_ROOT = Path(__file__).resolve().parent.parent.parent
_STORAGE_LOCK = threading.Lock()


def resolve_visual_storage_root(settings: Settings | None = None) -> Path:
    cfg = settings or get_settings()
    raw = Path(cfg.visual_storage_dir)
    if raw.is_absolute():
        return raw
    return (_BACKEND_ROOT / raw).resolve()


def _safe_session_dir(session_id: str, settings: Settings | None = None) -> Path:
    sid = (session_id or "").strip()
    if not is_valid_session_id(sid):
        raise ValueError("Invalid session identifier for visual storage.")
    root = resolve_visual_storage_root(settings)
    target = (root / sid).resolve()
    if not target.is_relative_to(root):
        raise ValueError("Resolved session path escaped visual storage root.")
    return target


def validate_visual_id(visual_id: str) -> str:
    vid = (visual_id or "").strip()
    if not _SAFE_VISUAL_ID_RE.match(vid):
        raise ValueError("Invalid visual identifier.")
    return vid


def prune_stale_visual_sessions(settings: Settings | None = None) -> int:
    """Delete session image directories older than ``visual_storage_max_age_days``."""
    cfg = settings or get_settings()
    if cfg.visual_storage_max_age_days <= 0:
        return 0
    root = resolve_visual_storage_root(cfg)
    if not root.exists():
        return 0
    cutoff = time.time() - (cfg.visual_storage_max_age_days * 86400)
    removed = 0
    for child in root.iterdir():
        if not child.is_dir():
            continue
        try:
            if not is_valid_session_id(child.name) or child.stat().st_mtime < cutoff:
                shutil.rmtree(child, ignore_errors=True)
                removed += 1
        except OSError:
            pass
    return removed


class VisualImageStorage:
    """Thread-safe local file + metadata manifest store scoped per session."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    @staticmethod
    def _manifest_path(session_dir: Path) -> Path:
        return session_dir / "manifest.json"

    def _read_manifest(self, session_dir: Path) -> dict[str, dict[str, Any]]:
        mpath = self._manifest_path(session_dir)
        if not mpath.exists():
            return {}
        try:
            data = json.loads(mpath.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _write_manifest(self, session_dir: Path, manifest: dict[str, dict[str, Any]]) -> None:
        mpath = self._manifest_path(session_dir)
        tmp = session_dir / f".manifest.{uuid.uuid4().hex}.tmp"
        tmp.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        os.replace(tmp, mpath)

    def save_image(
        self,
        *,
        session_id: str,
        request_id: str,
        image_bytes: bytes,
        extension: str,
        mime_type: str,
        visual_meta: VisualResult,
        visual_id: str | None = None,
    ) -> tuple[str, Path]:
        """Persist validated image/SVG bytes uniquely under ``generated_images/<session_id>/``."""
        session_dir = _safe_session_dir(session_id, self.settings)
        ext = re.sub(r"[^a-z0-9]", "", extension.lower()) or "jpg"
        vid = validate_visual_id(visual_id or f"vis_{uuid.uuid4().hex[:16]}")

        with _STORAGE_LOCK:
            session_dir.mkdir(parents=True, exist_ok=True)
            filename = f"{vid}.{ext}"
            target = (session_dir / filename).resolve()
            if not target.is_relative_to(session_dir):
                raise ValueError("Unsafe file path detected.")
            # Guarantee non-overwrite collision resistance
            while target.exists():
                vid = f"vis_{uuid.uuid4().hex[:16]}"
                filename = f"{vid}.{ext}"
                target = (session_dir / filename).resolve()

            tmp_file = session_dir / f".{filename}.{uuid.uuid4().hex}.tmp"
            tmp_file.write_bytes(image_bytes)
            os.replace(tmp_file, target)

            manifest = self._read_manifest(session_dir)
            manifest[vid] = {
                "visual_id": vid,
                "session_id": session_id,
                "request_id": request_id,
                "filename": filename,
                "mime_type": mime_type,
                "file_size_bytes": len(image_bytes),
                "metadata": visual_meta.model_dump(),
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
            self._write_manifest(session_dir, manifest)

        return vid, target

    def record_metadata(
        self,
        *,
        session_id: str,
        visual_id: str,
        visual_meta: VisualResult,
    ) -> None:
        """Update stored metadata for an existing visual record."""
        session_dir = _safe_session_dir(session_id, self.settings)
        vid = validate_visual_id(visual_id)
        with _STORAGE_LOCK:
            if not session_dir.exists():
                return
            manifest = self._read_manifest(session_dir)
            if vid in manifest:
                manifest[vid]["metadata"] = visual_meta.model_dump()
                self._write_manifest(session_dir, manifest)

    def get_visual_record(
        self,
        *,
        session_id: str,
        visual_id: str,
    ) -> tuple[dict[str, Any], Path] | None:
        """Return ``(manifest_record, safe_file_path)`` verifying strict session ownership."""
        session_dir = _safe_session_dir(session_id, self.settings)
        vid = validate_visual_id(visual_id)
        with _STORAGE_LOCK:
            manifest = self._read_manifest(session_dir)
            rec = manifest.get(vid)
            if not rec or rec.get("session_id") != session_id:
                return None
            filename = str(rec.get("filename") or "")
            if not filename or "/" in filename or "\\" in filename or ".." in filename:
                return None
            file_path = (session_dir / filename).resolve()
            if not file_path.is_relative_to(session_dir) or not file_path.is_file():
                return None
            return rec, file_path
