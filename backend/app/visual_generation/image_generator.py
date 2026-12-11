"""Cloudflare Workers AI (FLUX.1 Schnell) Client, Validator & Usage Manager.

Handles:
- REST call to POST /client/v4/accounts/{account_id}/ai/run/@cf/black-forest-labs/flux-1-schnell
- Base64 & binary image validation (magic bytes + dimensions for PNG, JPEG, WebP)
- Controlled error handling (400/401/403/404/408/413/429/500/502/503, timeouts, corrupt images)
- Daily free allocation (Neurons) tracking, throttling, per-session caps, and deduplication
- Secret redaction so API tokens/account IDs never appear in logs or client errors
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import logging
import random
import re
import struct
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

import httpx

from ..config import Settings, get_settings, validate_cloudflare_visual_config
from .schemas import VisualResult

logger = logging.getLogger(__name__)

_SECRET_RE = re.compile(
    r"(Bearer\s+[A-Za-z0-9\-._~+/]+=*|token=[A-Za-z0-9\-._]+|accounts/[A-Za-z0-9]+/ai/run)",
    re.IGNORECASE,
)


def redact_cloudflare_secrets(text: str, settings: Settings | None = None) -> str:
    """Scrub Cloudflare tokens, Bearer headers, and account IDs from strings."""
    cleaned = _SECRET_RE.sub(lambda m: "Bearer [REDACTED]" if m.group(0).lower().startswith("bearer") else "accounts/[REDACTED]/ai/run", text or "")
    cfg = settings or get_settings()
    for secret in (cfg.cloudflare_api_token, cfg.cloudflare_account_id):
        if secret and len(secret.strip()) >= 6:
            cleaned = cleaned.replace(secret.strip(), "[REDACTED]")
    return cleaned


@dataclass
class DecodedImagePayload:
    """Validated decoded binary image from Cloudflare Workers AI."""

    data: bytes
    mime_type: str
    extension: str
    width: int
    height: int


class VisualGenerationError(RuntimeError):
    """Controlled visual-generation error that never breaks RAG text responses."""

    def __init__(
        self,
        message: str,
        *,
        error_category: str = "visual_error",
        http_status: int | None = None,
        retryable: bool = False,
        retry_after_s: float | None = None,
    ) -> None:
        super().__init__(message)
        self.error_category = error_category
        self.http_status = http_status
        self.retryable = retryable
        self.retry_after_s = retry_after_s


def _parse_jpeg_dimensions(data: bytes) -> tuple[int, int] | None:
    if len(data) < 4 or data[0:2] != b"\xff\xd8":
        return None
    idx = 2
    n = len(data)
    while idx + 4 <= n:
        if data[idx] != 0xFF:
            idx += 1
            continue
        while idx < n and data[idx] == 0xFF:
            idx += 1
        if idx >= n:
            break
        marker = data[idx]
        idx += 1
        if marker in (0xD8, 0xD9) or (0xD0 <= marker <= 0xD7):
            continue
        if idx + 2 > n:
            break
        seg_len = struct.unpack(">H", data[idx : idx + 2])[0]
        if seg_len < 2 or idx + seg_len > n:
            break
        # SOF0..SOF3, SOF5..SOF11, SOF13..SOF15 (exclude DHT=0xC4, DAC=0xCC)
        if marker in {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}:
            if idx + 7 <= n:
                height, width = struct.unpack(">HH", data[idx + 3 : idx + 7])
                return (width, height)
        idx += seg_len
    return None


def _parse_webp_dimensions(data: bytes) -> tuple[int, int] | None:
    if len(data) < 30 or data[0:4] != b"RIFF" or data[8:12] != b"WEBP":
        return None
    chunk = data[12:16]
    if chunk == b"VP8 " and len(data) >= 30:
        w = struct.unpack("<H", data[26:28])[0] & 0x3FFF
        h = struct.unpack("<H", data[28:30])[0] & 0x3FFF
        return (w, h)
    if chunk == b"VP8L" and len(data) >= 25:
        b1, b2, b3, b4 = data[21:25]
        w = 1 + (((b2 & 0x3F) << 8) | b1)
        h = 1 + (((b4 & 0x0F) << 10) | (b3 << 2) | ((b2 & 0xC0) >> 6))
        return (w, h)
    if chunk == b"VP8X" and len(data) >= 30:
        w = 1 + int.from_bytes(data[24:27], "little")
        h = 1 + int.from_bytes(data[27:30], "little")
        return (w, h)
    return None


def inspect_and_validate_image_bytes(raw: bytes) -> DecodedImagePayload:
    """Verify binary payload is a non-corrupt PNG, JPEG, or WebP with valid dimensions."""
    if not raw or len(raw) < 128:
        raise VisualGenerationError(
            "Generated image payload is empty or too small to be valid.",
            error_category="corrupt_image",
        )

    # Reject accidental JSON / HTML text error pages masquerading as binary bytes
    head_strip = raw[:32].lstrip().lower()
    if head_strip.startswith((b"{", b"[", b"<html", b"<!doctype")):
        raise VisualGenerationError(
            "Provider returned markup/JSON instead of binary image data.",
            error_category="corrupt_image",
        )

    if raw.startswith(b"\x89PNG\r\n\x1a\n") and len(raw) >= 24:
        width, height = struct.unpack(">II", raw[16:24])
        if width <= 0 or height <= 0:
            raise VisualGenerationError("PNG has invalid 0x0 dimensions.", error_category="corrupt_image")
        return DecodedImagePayload(data=raw, mime_type="image/png", extension="png", width=width, height=height)

    if raw.startswith(b"\xff\xd8\xff"):
        dims = _parse_jpeg_dimensions(raw)
        if not dims or dims[0] <= 0 or dims[1] <= 0:
            raise VisualGenerationError("JPEG image header is corrupt or missing dimensions.", error_category="corrupt_image")
        return DecodedImagePayload(data=raw, mime_type="image/jpeg", extension="jpg", width=dims[0], height=dims[1])

    if raw.startswith(b"RIFF") and raw[8:12] == b"WEBP":
        dims = _parse_webp_dimensions(raw)
        if not dims or dims[0] <= 0 or dims[1] <= 0:
            raise VisualGenerationError("WebP image header is corrupt or missing dimensions.", error_category="corrupt_image")
        return DecodedImagePayload(data=raw, mime_type="image/webp", extension="webp", width=dims[0], height=dims[1])

    raise VisualGenerationError(
        "Unsupported or corrupted image format returned by provider.",
        error_category="corrupt_image",
    )


def decode_base64_image_string(b64_text: str) -> DecodedImagePayload:
    """Strictly decode a Base64 (or data-URI) image string and validate its header."""
    if not isinstance(b64_text, str) or not b64_text.strip():
        raise VisualGenerationError(
            "Provider response contained empty image data.",
            error_category="missing_image_data",
        )
    cleaned = b64_text.strip()
    if cleaned.startswith("data:") and "," in cleaned:
        cleaned = cleaned.split(",", 1)[1].strip()
    # Strip whitespace/newlines that some gateways wrap base64 with
    cleaned = re.sub(r"\s+", "", cleaned)
    try:
        raw = base64.b64decode(cleaned, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise VisualGenerationError(
            f"Invalid Base64 image payload from Cloudflare: {exc}",
            error_category="invalid_base64",
        ) from exc
    return inspect_and_validate_image_bytes(raw)


class VisualRequestManager:
    """
    Process-wide manager for Visual Generation tracking, deduplication,
    per-session caps, concurrency throttling, and async status polling.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._in_flight: int = 0
        self._results_by_request: dict[str, VisualResult] = {}
        self._session_counts: dict[str, int] = {}
        self._usage_log: list[dict[str, Any]] = []
        self._daily_neurons_exhausted_until: float = 0.0
        self._stats = {
            "total_requests": 0,
            "completed": 0,
            "skipped": 0,
            "failed": 0,
            "unavailable": 0,
            "rate_limited": 0,
            "dedup_hits": 0,
        }

    def get_result(self, request_id: str) -> VisualResult | None:
        with self._lock:
            return self._results_by_request.get(request_id)

    def set_result(self, request_id: str, result: VisualResult) -> None:
        with self._lock:
            self._results_by_request[request_id] = result
            if len(self._results_by_request) > 400:
                oldest = next(iter(self._results_by_request))
                self._results_by_request.pop(oldest, None)

    def count_dedup_hit(self) -> None:
        with self._lock:
            self._stats["dedup_hits"] += 1

    def can_consume_session_quota(self, session_id: str, limit: int) -> bool:
        with self._lock:
            return self._session_counts.get(session_id, 0) < limit

    def is_daily_quota_exhausted(self) -> bool:
        with self._lock:
            return time.monotonic() < self._daily_neurons_exhausted_until

    def mark_daily_quota_exhausted(self, cooldown_s: float = 1800.0) -> None:
        with self._lock:
            self._daily_neurons_exhausted_until = time.monotonic() + max(60.0, cooldown_s)

    def try_acquire_slot(self, max_concurrency: int) -> bool:
        with self._lock:
            if self._in_flight >= max_concurrency:
                return False
            self._in_flight += 1
            return True

    def release_slot(self) -> None:
        with self._lock:
            self._in_flight = max(0, self._in_flight - 1)

    def record_outcome(
        self,
        *,
        session_id: str,
        result: VisualResult,
        counted_image: bool,
    ) -> None:
        with self._lock:
            self._results_by_request[result.request_id] = result
            self._stats["total_requests"] += 1
            if result.visual_status == "completed":
                self._stats["completed"] += 1
                if counted_image:
                    self._session_counts[session_id] = self._session_counts.get(session_id, 0) + 1
            elif result.visual_status == "skipped":
                self._stats["skipped"] += 1
            elif result.visual_status == "unavailable":
                self._stats["unavailable"] += 1
            elif result.visual_status == "failed":
                self._stats["failed"] += 1
                if result.error_category in ("rate_limit", "quota_exhausted"):
                    self._stats["rate_limited"] += 1

            self._usage_log.append(
                {
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "request_id": result.request_id,
                    "visual_id": result.visual_id,
                    "source_pipeline": result.source_pipeline,
                    "model": result.image_model,
                    "steps": result.steps,
                    "width": result.width,
                    "height": result.height,
                    "visual_type": result.visual_type,
                    "status": result.visual_status,
                    "duration_ms": result.duration_ms,
                    "error_category": result.error_category,
                }
            )
            if len(self._usage_log) > 100:
                self._usage_log = self._usage_log[-100:]

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "in_flight": self._in_flight,
                "stats": dict(self._stats),
                "recent_requests": list(self._usage_log[-15:]),
            }

    def reset(self) -> None:
        with self._lock:
            self._in_flight = 0
            self._results_by_request.clear()
            self._session_counts.clear()
            self._usage_log.clear()
            self._daily_neurons_exhausted_until = 0.0
            for k in self._stats:
                self._stats[k] = 0


_VISUAL_MANAGER = VisualRequestManager()


def get_visual_request_manager() -> VisualRequestManager:
    return _VISUAL_MANAGER


class CloudflareImageGenerator:
    """Async/sync Cloudflare Workers AI FLUX.1 Schnell HTTP client."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def build_endpoint_url(self) -> str:
        account_id = (self.settings.cloudflare_account_id or "").strip()
        model_id = (self.settings.cloudflare_image_model or "@cf/black-forest-labs/flux-1-schnell").strip().lstrip("/")
        return f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run/{model_id}"

    @staticmethod
    def _classify_http_error(
        *,
        status_code: int,
        body: Any,
        headers: dict[str, str],
        settings: Settings,
    ) -> VisualGenerationError:
        err_msg = ""
        err_code = None
        if isinstance(body, dict):
            errors = body.get("errors")
            if isinstance(errors, list) and errors:
                first = errors[0]
                if isinstance(first, dict):
                    err_code = first.get("code")
                    err_msg = str(first.get("message") or "")
            if not err_msg and body.get("message"):
                err_msg = str(body.get("message"))
        elif isinstance(body, str):
            err_msg = body[:300]

        safe_msg = redact_cloudflare_secrets(err_msg or f"HTTP {status_code}", settings)
        low = safe_msg.lower()

        retry_after_s: float | None = None
        raw_ra = headers.get("retry-after")
        if raw_ra:
            try:
                retry_after_s = max(0.5, min(60.0, float(raw_ra.strip())))
            except ValueError:
                retry_after_s = None

        if status_code in (401, 403):
            return VisualGenerationError(
                f"Cloudflare authentication/permission failed (HTTP {status_code}). Check CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN.",
                error_category="auth_error",
                http_status=status_code,
                retryable=False,
            )
        if status_code == 404:
            return VisualGenerationError(
                f"Cloudflare account or model endpoint not found (HTTP 404): {safe_msg}",
                error_category="invalid_account_or_model",
                http_status=status_code,
                retryable=False,
            )
        if status_code in (400, 413):
            return VisualGenerationError(
                f"Invalid Cloudflare image generation request (HTTP {status_code}): {safe_msg}",
                error_category="invalid_request",
                http_status=status_code,
                retryable=False,
            )
        if status_code == 429 or any(k in low for k in ("neuron", "daily", "quota", "allocation", "limit exceeded")):
            is_daily_quota = any(k in low for k in ("neuron", "daily", "allocation", "free tier"))
            if is_daily_quota:
                return VisualGenerationError(
                    "Cloudflare Workers AI daily free allocation (Neurons) exhausted. Visual generation will resume after quota reset.",
                    error_category="quota_exhausted",
                    http_status=status_code,
                    retryable=False,
                    retry_after_s=retry_after_s,
                )
            return VisualGenerationError(
                f"Cloudflare rate limit reached (HTTP {status_code}). Please retry shortly.",
                error_category="rate_limit",
                http_status=status_code,
                retryable=True,
                retry_after_s=retry_after_s,
            )
        if status_code in (408, 500, 502, 503, 504):
            return VisualGenerationError(
                f"Cloudflare Workers AI temporary error (HTTP {status_code}): {safe_msg}",
                error_category="server_unavailable" if status_code >= 500 else "timeout",
                http_status=status_code,
                retryable=True,
                retry_after_s=retry_after_s,
            )
        return VisualGenerationError(
            f"Cloudflare API error (HTTP {status_code}{f', code={err_code}' if err_code else ''}): {safe_msg}",
            error_category="provider_error",
            http_status=status_code,
            retryable=False,
        )

    @classmethod
    def parse_response_to_image(cls, response: httpx.Response, settings: Settings) -> DecodedImagePayload:
        headers_low = {k.lower(): v for k, v in response.headers.items()}
        content_type = headers_low.get("content-type", "").lower()

        if response.status_code != 200:
            try:
                body: Any = response.json()
            except Exception:
                body = response.text[:300]
            raise cls._classify_http_error(
                status_code=response.status_code,
                body=body,
                headers=headers_low,
                settings=settings,
            )

        # Case A: Direct binary image response
        if content_type.startswith("image/"):
            return inspect_and_validate_image_bytes(response.content)

        # Case B: Official Cloudflare JSON envelope {"result": {"image": "<base64>"}, "success": true, ...}
        if not response.content:
            raise VisualGenerationError(
                "Cloudflare returned an empty HTTP 200 response.",
                error_category="empty_response",
            )
        try:
            payload = response.json()
        except Exception as exc:
            raise VisualGenerationError(
                f"Cloudflare returned non-JSON response ({content_type or 'unknown content-type'}).",
                error_category="corrupt_response",
            ) from exc

        if not isinstance(payload, dict):
            raise VisualGenerationError(
                "Unexpected Cloudflare response structure.",
                error_category="corrupt_response",
            )

        if payload.get("success") is False:
            raise cls._classify_http_error(
                status_code=502,
                body=payload,
                headers=headers_low,
                settings=settings,
            )

        result_obj = payload.get("result")
        b64_str = (
            result_obj.get("image")
            if isinstance(result_obj, dict)
            else payload.get("image")
        )
        if not isinstance(b64_str, str) or not b64_str.strip():
            raise VisualGenerationError(
                "Cloudflare response succeeded but did not include result.image Base64 data.",
                error_category="missing_image_data",
            )
        return decode_base64_image_string(b64_str)

    async def generate_image_async(
        self,
        *,
        prompt: str,
        steps: int | None = None,
        seed: int | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> tuple[DecodedImagePayload, float]:
        """Call Cloudflare FLUX.1 Schnell with validated prompt, bounded transient backoff, and strict output checks."""
        ok, unavailable_reason = validate_cloudflare_visual_config(self.settings)
        if not ok:
            raise VisualGenerationError(
                unavailable_reason or "Cloudflare configuration unavailable.",
                error_category="missing_credentials",
                retryable=False,
            )

        clean_prompt = (prompt or "").strip()
        if not clean_prompt:
            raise VisualGenerationError("Visual prompt cannot be empty.", error_category="invalid_prompt")
        if len(clean_prompt) > self.settings.visual_max_prompt_length:
            raise VisualGenerationError(
                f"Visual prompt exceeds maximum length ({self.settings.visual_max_prompt_length} chars).",
                error_category="invalid_prompt",
            )

        eff_steps = max(1, min(8, steps if steps is not None else self.settings.visual_image_steps))
        url = self.build_endpoint_url()
        req_headers = {
            "Authorization": f"Bearer {(self.settings.cloudflare_api_token or '').strip()}",
            "Content-Type": "application/json",
        }
        payload: dict[str, Any] = {"prompt": clean_prompt, "steps": eff_steps}
        if seed is not None:
            payload["seed"] = int(seed)

        t0 = time.perf_counter()
        last_err: VisualGenerationError | None = None

        async def _send(http_client: httpx.AsyncClient) -> httpx.Response:
            return await http_client.post(
                url,
                headers=req_headers,
                json=payload,
                timeout=self.settings.visual_image_timeout,
            )

        owns_client = client is None
        http_client = client or httpx.AsyncClient(timeout=self.settings.visual_image_timeout)
        try:
            for attempt in range(2):  # at most 1 controlled transient retry
                try:
                    resp = await _send(http_client)
                    decoded = self.parse_response_to_image(resp, self.settings)
                    dur_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                    return decoded, dur_ms
                except VisualGenerationError as exc:
                    last_err = exc
                    if not exc.retryable or attempt >= 1:
                        raise
                    wait_s = exc.retry_after_s or (1.2 * (2 ** attempt) + random.uniform(0.1, 0.5))
                    await asyncio.sleep(min(wait_s, 10.0))
                except httpx.TimeoutException as exc:
                    last_err = VisualGenerationError(
                        f"Cloudflare image generation timed out after {self.settings.visual_image_timeout}s.",
                        error_category="timeout",
                        http_status=408,
                        retryable=True,
                    )
                    if attempt >= 1:
                        raise last_err from exc
                    await asyncio.sleep(1.0 + random.uniform(0.1, 0.4))
                except httpx.RequestError as exc:
                    last_err = VisualGenerationError(
                        f"Network error contacting Cloudflare Workers AI: {redact_cloudflare_secrets(str(exc), self.settings)}",
                        error_category="connection_error",
                        retryable=True,
                    )
                    if attempt >= 1:
                        raise last_err from exc
                    await asyncio.sleep(1.0 + random.uniform(0.1, 0.4))
        finally:
            if owns_client:
                await http_client.aclose()

        raise last_err or VisualGenerationError("Visual generation failed.", error_category="provider_error")
