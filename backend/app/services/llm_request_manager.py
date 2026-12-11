"""
Centralized LLM Request Orchestration & Observability Registry.

Shared across Pipeline 1 (Existing RAG) and Pipeline 2 (Intelligent RAG):
- Global and per-provider concurrency caps (sync + async non-blocking acquisition).
- Rate-limit header & error inspection (Retry-After, X-RateLimit-*, Groq headers, OpenRouter metadata).
- Exponential backoff with full jitter respecting Retry-After.
- Separate per-provider rate-limit tracking (OpenRouter vs Groq vs others).
- Thread-safe runtime telemetry per pipeline, per Intelligent RAG stage/role, and per provider.
"""

from __future__ import annotations

import asyncio
import email.utils
import json
import logging
import random
import re
import threading
import time
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass, field
from typing import Any

from ..config import get_settings

logger = logging.getLogger(__name__)

_HEADER_ALLOWLIST: tuple[str, ...] = (
    "retry-after",
    "x-ratelimit-limit",
    "x-ratelimit-remaining",
    "x-ratelimit-reset",
    "x-ratelimit-limit-requests",
    "x-ratelimit-remaining-requests",
    "x-ratelimit-reset-requests",
    "x-ratelimit-limit-tokens",
    "x-ratelimit-remaining-tokens",
    "x-ratelimit-reset-tokens",
    "x-request-id",
    "openai-request-id",
    "x-groq-id",
    "x-openrouter-request-id",
    "cf-ray",
)


def redact_secrets(text: str) -> str:
    """Redact accidental bearer tokens or API keys from error strings."""
    cleaned = re.sub(r"Bearer\s+[A-Za-z0-9\-._~+/]+=*", "Bearer [REDACTED]", text, flags=re.IGNORECASE)
    cleaned = re.sub(r"\b(?:sk|gsk|AIza)[A-Za-z0-9_\-]{8,}", "[REDACTED_KEY]", cleaned)
    return cleaned


def format_exception_detail(exc: Exception) -> str:
    """Return a non-empty, secret-redacted description for any exception or empty error body."""
    parts: list[str] = []
    msg = str(exc).strip()
    if msg and msg.lower() != "none":
        parts.append(msg)
    attr_msg = getattr(exc, "message", None)
    if isinstance(attr_msg, str) and attr_msg.strip() and attr_msg.strip() not in parts:
        parts.append(attr_msg.strip())
    resp = getattr(exc, "response", None)
    if not parts and resp is not None:
        resp_text = getattr(resp, "text", None)
        if isinstance(resp_text, str) and resp_text.strip():
            parts.append(resp_text.strip()[:300])
    if not parts:
        parts.append(type(exc).__name__)
    return redact_secrets(" | ".join(parts))[:400]


def parse_duration_seconds(raw_val: str | None) -> float | None:
    """Parse numeric seconds, HTTP-date, or Groq duration strings like '1m30s' / '250ms'."""
    if not raw_val:
        return None
    text = str(raw_val).strip()
    if not text:
        return None
    try:
        val = float(text)
        return max(0.0, val)
    except ValueError:
        pass

    # Groq reset formats: "250ms", "1.5s", "1m30s", "2m5.5s"
    duration_match = re.fullmatch(
        r"(?:(\d+)h)?(?:(\d+)m(?!s))?(?:(\d+(?:\.\d+)?)s)?(?:(\d+(?:\.\d+)?)ms)?",
        text.lower(),
    )
    if duration_match and any(duration_match.groups()):
        hours = float(duration_match.group(1) or 0)
        mins = float(duration_match.group(2) or 0)
        secs = float(duration_match.group(3) or 0)
        ms = float(duration_match.group(4) or 0)
        return max(0.0, hours * 3600.0 + mins * 60.0 + secs + ms / 1000.0)

    # HTTP-date Retry-After
    try:
        dt = email.utils.parsedate_to_datetime(text)
        if dt is not None:
            return max(0.0, dt.timestamp() - time.time())
    except Exception:
        pass
    return None


@dataclass
class RateLimitDetails:
    """Safe rate-limit metadata extracted from HTTP responses / exceptions."""

    retry_after_s: float | None = None
    headers: dict[str, str] = field(default_factory=dict)
    limit_source: str | None = None
    upstream_provider: str | None = None
    raw_message: str | None = None
    request_id: str | None = None
    http_status: int | None = None


def extract_rate_limit_details(exc: Exception) -> RateLimitDetails:
    """Extract Retry-After, X-RateLimit-*, request ID, and OpenRouter/Groq error metadata safely."""
    headers: dict[str, str] = {}
    retry_after_s: float | None = None
    limit_source: str | None = None
    upstream_provider: str | None = None
    raw_message: str | None = None
    request_id: str | None = None
    http_status: int | None = None

    raw_sc = getattr(exc, "status_code", None)
    if isinstance(raw_sc, int):
        http_status = raw_sc

    resp = getattr(exc, "response", None)
    if http_status is None and resp is not None:
        r_sc = getattr(resp, "status_code", None)
        if isinstance(r_sc, int):
            http_status = r_sc
    resp_headers = getattr(resp, "headers", None) if resp is not None else None
    if resp_headers is not None:
        try:
            for k, v in resp_headers.items():
                lk = str(k).lower()
                if lk in _HEADER_ALLOWLIST:
                    headers[lk] = str(v)[:120]
        except Exception:
            pass

    for rid_key in ("x-request-id", "openai-request-id", "x-groq-id", "x-openrouter-request-id", "cf-ray"):
        if rid_key in headers and request_id is None:
            request_id = headers[rid_key]

    for h_key in ("retry-after", "x-ratelimit-reset-requests", "x-ratelimit-reset-tokens"):
        if h_key in headers and retry_after_s is None:
            parsed = parse_duration_seconds(headers[h_key])
            if parsed is not None:
                retry_after_s = parsed

    if "x-ratelimit-reset" in headers and retry_after_s is None:
        raw_reset = headers["x-ratelimit-reset"]
        parsed = parse_duration_seconds(raw_reset)
        if parsed is not None:
            if parsed > 1_000_000_000_000:
                # Epoch milliseconds (e.g. OpenRouter x-ratelimit-reset: 1796342400000)
                retry_after_s = max(0.0, (parsed / 1000.0) - time.time())
            elif parsed > 1_000_000_000:
                # Epoch seconds
                retry_after_s = max(0.0, parsed - time.time())
            else:
                retry_after_s = parsed

    body = getattr(exc, "body", None)
    if body is None and resp is not None:
        try:
            body = resp.json()
        except Exception:
            body = None

    if isinstance(body, str):
        try:
            body = json.loads(body)
        except Exception:
            body = None

    if isinstance(body, dict):
        err_obj = body.get("error") if isinstance(body.get("error"), dict) else body
        if isinstance(err_obj, dict):
            meta = err_obj.get("metadata")
            if isinstance(meta, dict):
                if meta.get("limit_source"):
                    limit_source = str(meta["limit_source"])[:120]
                if meta.get("provider_name"):
                    upstream_provider = str(meta["provider_name"])[:120]
                if meta.get("raw"):
                    raw_message = str(meta["raw"])[:240]
            if not raw_message and err_obj.get("message"):
                raw_message = str(err_obj["message"])[:240]

    # Parse Groq "Please try again in X.Xs" text hint if header missing
    if retry_after_s is None:
        msg_str = str(exc)
        m = re.search(r"try again in\s+(\d+(?:\.\d+)?(?:ms|s|m))", msg_str, re.IGNORECASE)
        if m:
            retry_after_s = parse_duration_seconds(m.group(1))

    return RateLimitDetails(
        retry_after_s=retry_after_s,
        headers=headers,
        limit_source=limit_source,
        upstream_provider=upstream_provider,
        raw_message=redact_secrets(raw_message) if raw_message else None,
        request_id=request_id,
        http_status=http_status,
    )


def compute_backoff_seconds(
    attempt: int,
    *,
    retry_after_s: float | None = None,
    base_s: float = 1.5,
    max_s: float = 20.0,
) -> float:
    """Compute jittered exponential backoff respecting Retry-After when supplied."""
    if retry_after_s is not None and retry_after_s > 0:
        capped = min(max(retry_after_s, 0.2), max_s)
        return round(capped + random.uniform(0.05, 0.45), 3)
    exp = min(max_s, base_s * (2 ** max(0, attempt)))
    jittered = exp * random.uniform(0.55, 1.0)
    return round(max(0.25, jittered), 3)


@dataclass
class _PipelineCounter:
    total_calls: int = 0
    successful_calls: int = 0
    failed_calls: int = 0
    rate_limit_429_count: int = 0
    fallback_count: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    total_duration_ms: float = 0.0
    last_provider_used: str | None = None
    last_model_used: str | None = None
    cache_hits: int = 0
    cache_misses: int = 0

    def to_dict(self) -> dict[str, Any]:
        total_lookups = self.cache_hits + self.cache_misses
        hit_rate = round(self.cache_hits / total_lookups, 4) if total_lookups > 0 else 0.0
        return {
            "total_calls": self.total_calls,
            "successful_calls": self.successful_calls,
            "failed_calls": self.failed_calls,
            "rate_limit_429_count": self.rate_limit_429_count,
            "fallback_count": self.fallback_count,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.total_tokens,
            "total_duration_ms": round(self.total_duration_ms, 2),
            "last_provider_used": self.last_provider_used,
            "last_model_used": self.last_model_used,
            "cache_hits": self.cache_hits,
            "cache_misses": self.cache_misses,
            "cache_hit_rate": hit_rate,
        }


@dataclass
class _ProviderRateState:
    max_concurrency: int = 2
    in_flight: int = 0
    total_calls: int = 0
    successful_calls: int = 0
    failed_calls: int = 0
    rate_limit_429_count: int = 0
    consecutive_429s: int = 0
    cooldown_until: float = 0.0
    daily_quota_exhausted: bool = False
    last_retry_after_s: float | None = None
    last_limit_source: str | None = None
    last_headers: dict[str, str] = field(default_factory=dict)
    last_http_status: int | None = None
    last_error_body: str | None = None
    last_request_id: str | None = None

    def to_dict(self, now_mono: float) -> dict[str, Any]:
        rem = max(0.0, round(self.cooldown_until - now_mono, 2))
        return {
            "max_concurrency": self.max_concurrency,
            "in_flight": self.in_flight,
            "total_calls": self.total_calls,
            "successful_calls": self.successful_calls,
            "failed_calls": self.failed_calls,
            "rate_limit_429_count": self.rate_limit_429_count,
            "consecutive_429s": self.consecutive_429s,
            "cooldown_remaining_s": rem,
            "daily_quota_exhausted": self.daily_quota_exhausted,
            "last_retry_after_s": self.last_retry_after_s,
            "last_limit_source": self.last_limit_source,
            "last_http_status": self.last_http_status,
            "last_request_id": self.last_request_id,
            "rate_limit_headers": dict(self.last_headers),
        }


class LLMRequestManager:
    """Centralized concurrency gate, rate-limit tracker, and metrics collector."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._global_in_flight = 0
        self._pipelines: dict[str, _PipelineCounter] = {
            "existing": _PipelineCounter(),
            "intelligent": _PipelineCounter(),
        }
        self._roles: dict[str, _PipelineCounter] = {
            "query_planner": _PipelineCounter(),
            "answer_generator": _PipelineCounter(),
            "document_profile": _PipelineCounter(),
            "retrieval_refiner": _PipelineCounter(),
        }
        self._providers: dict[str, _ProviderRateState] = {}

    def _provider_limit(self, provider_name: str) -> int:
        s = get_settings()
        if provider_name == "openrouter":
            return s.openrouter_max_concurrency
        if provider_name == "groq":
            return s.groq_max_concurrency
        return 2

    def _get_provider_state(self, provider_name: str) -> _ProviderRateState:
        state = self._providers.get(provider_name)
        if state is None:
            state = _ProviderRateState(max_concurrency=self._provider_limit(provider_name))
            self._providers[provider_name] = state
        else:
            state.max_concurrency = self._provider_limit(provider_name)
        return state

    def _try_acquire(self, provider_name: str) -> bool:
        global_cap = get_settings().llm_global_max_concurrency
        with self._lock:
            p_state = self._get_provider_state(provider_name)
            if self._global_in_flight >= global_cap:
                return False
            if p_state.in_flight >= p_state.max_concurrency:
                return False
            self._global_in_flight += 1
            p_state.in_flight += 1
            return True

    def _release(self, provider_name: str) -> None:
        with self._lock:
            self._global_in_flight = max(0, self._global_in_flight - 1)
            p_state = self._get_provider_state(provider_name)
            p_state.in_flight = max(0, p_state.in_flight - 1)

    @contextmanager
    def sync_slot(self, provider_name: str) -> Iterator[None]:
        """Acquire global + provider concurrency slot synchronously without busy-spinning."""
        while not self._try_acquire(provider_name):
            time.sleep(0.04)
        try:
            yield
        finally:
            self._release(provider_name)

    @asynccontextmanager
    async def async_slot(self, provider_name: str) -> AsyncIterator[None]:
        """Acquire global + provider concurrency slot without blocking the asyncio loop."""
        while not self._try_acquire(provider_name):
            await asyncio.sleep(0.04)
        try:
            yield
        finally:
            self._release(provider_name)

    def get_provider_cooldown_remaining(self, provider_name: str) -> float:
        now = time.monotonic()
        with self._lock:
            state = self._providers.get(provider_name)
            if not state or state.cooldown_until <= now:
                return 0.0
            return round(state.cooldown_until - now, 2)

    def is_provider_quota_exhausted(self, provider_name: str) -> bool:
        now = time.monotonic()
        with self._lock:
            state = self._providers.get(provider_name)
            if not state or not state.daily_quota_exhausted:
                return False
            if state.cooldown_until <= now:
                state.daily_quota_exhausted = False
                return False
            return True

    def record_provider_error_snapshot(
        self,
        provider_name: str,
        *,
        http_status: int | None = None,
        error_body: str | None = None,
        request_id: str | None = None,
        retry_after_s: float | None = None,
    ) -> None:
        with self._lock:
            state = self._get_provider_state(provider_name)
            if http_status is not None:
                state.last_http_status = http_status
            if error_body:
                state.last_error_body = redact_secrets(error_body)[:400]
            if request_id:
                state.last_request_id = request_id
            if retry_after_s is not None:
                state.last_retry_after_s = retry_after_s

    def get_provider_error_summary(self, provider_name: str) -> dict[str, Any]:
        now = time.monotonic()
        with self._lock:
            state = self._providers.get(provider_name)
            if not state:
                return {"provider": provider_name, "error_body": "provider cooldown active"}
            rem = max(0.0, round(state.cooldown_until - now, 2))
            return {
                "provider": provider_name,
                "http_status": state.last_http_status,
                "error_body": state.last_error_body or state.last_limit_source or "provider quota/rate limit active",
                "request_id": state.last_request_id,
                "retry_after_s": state.last_retry_after_s or (rem if rem > 0 else None),
                "limit_source": state.last_limit_source,
            }

    def record_provider_rate_limit(
        self,
        provider_name: str,
        details: RateLimitDetails,
    ) -> float:
        """Update separate rate-limit state for the provider and return suggested wait seconds."""
        s = get_settings()
        with self._lock:
            state = self._get_provider_state(provider_name)
            state.consecutive_429s += 1
            wait_s = compute_backoff_seconds(
                state.consecutive_429s - 1,
                retry_after_s=details.retry_after_s,
                base_s=s.llm_backoff_base_s,
                max_s=s.llm_backoff_max_s,
            )
            state.last_retry_after_s = details.retry_after_s
            if details.http_status is not None:
                state.last_http_status = details.http_status
            if details.raw_message:
                state.last_error_body = details.raw_message
            if details.request_id:
                state.last_request_id = details.request_id
            if details.limit_source:
                state.last_limit_source = details.limit_source
            if details.headers:
                state.last_headers = dict(details.headers)
            # Apply short provider-level spacing for shared limits, or full cooldown on daily quota exhaustion
            if details.limit_source == "openrouter_free_tier_daily" or (
                details.headers.get("x-ratelimit-remaining") == "0"
                and (details.retry_after_s or 0.0) > 120.0
            ):
                cap_ttl = min(max(details.retry_after_s or 600.0, 60.0), 3600.0)
                state.daily_quota_exhausted = True
                state.cooldown_until = max(state.cooldown_until, time.monotonic() + cap_ttl)
            elif details.retry_after_s is not None or state.consecutive_429s >= 2:
                state.cooldown_until = max(
                    state.cooldown_until,
                    time.monotonic() + min(wait_s, s.llm_backoff_max_s),
                )
            return wait_s

    def record_call_outcome(
        self,
        *,
        pipeline: str,
        role: str,
        provider: str,
        model: str,
        success: bool,
        duration_ms: float,
        error_category: str | None = None,
        fallback_used: bool = False,
        prompt_tokens: int | None = None,
        completion_tokens: int | None = None,
        total_tokens: int | None = None,
    ) -> None:
        with self._lock:
            p_key = pipeline if pipeline in self._pipelines else "existing"
            pipe = self._pipelines[p_key]
            pipe.total_calls += 1
            pipe.total_duration_ms += duration_ms
            if success:
                pipe.successful_calls += 1
                pipe.last_provider_used = provider
                pipe.last_model_used = model
                if fallback_used:
                    pipe.fallback_count += 1
            else:
                pipe.failed_calls += 1
                if error_category == "rate_limit":
                    pipe.rate_limit_429_count += 1

            pt = int(prompt_tokens or 0)
            ct = int(completion_tokens or 0)
            tt = int(total_tokens if total_tokens is not None else (pt + ct))
            pipe.prompt_tokens += pt
            pipe.completion_tokens += ct
            pipe.total_tokens += tt

            if p_key == "intelligent":
                r_key = role if role in self._roles else "answer_generator"
                r_stat = self._roles[r_key]
                r_stat.total_calls += 1
                r_stat.total_duration_ms += duration_ms
                if success:
                    r_stat.successful_calls += 1
                    r_stat.last_provider_used = provider
                    r_stat.last_model_used = model
                    if fallback_used:
                        r_stat.fallback_count += 1
                else:
                    r_stat.failed_calls += 1
                    if error_category == "rate_limit":
                        r_stat.rate_limit_429_count += 1
                r_stat.prompt_tokens += pt
                r_stat.completion_tokens += ct
                r_stat.total_tokens += tt

            prov = self._get_provider_state(provider)
            prov.total_calls += 1
            if success:
                prov.successful_calls += 1
                prov.consecutive_429s = 0
                prov.cooldown_until = 0.0
                prov.daily_quota_exhausted = False
            else:
                prov.failed_calls += 1
                if error_category == "rate_limit":
                    prov.rate_limit_429_count += 1

    def record_cache_event(self, *, pipeline: str = "intelligent", hit: bool) -> None:
        with self._lock:
            pipe = self._pipelines.get(pipeline, self._pipelines["intelligent"])
            if hit:
                pipe.cache_hits += 1
            else:
                pipe.cache_misses += 1

    def snapshot(self) -> dict[str, Any]:
        now = time.monotonic()
        s = get_settings()
        with self._lock:
            return {
                "concurrency": {
                    "global_in_flight": self._global_in_flight,
                    "global_max_concurrency": s.llm_global_max_concurrency,
                    "openrouter_max_concurrency": s.openrouter_max_concurrency,
                    "groq_max_concurrency": s.groq_max_concurrency,
                },
                "pipelines": {k: v.to_dict() for k, v in self._pipelines.items()},
                "intelligent_roles": {k: v.to_dict() for k, v in self._roles.items()},
                "providers": {
                    name: st.to_dict(now) for name, st in self._providers.items()
                },
            }

    def reset(self) -> None:
        with self._lock:
            self._global_in_flight = 0
            for c in self._pipelines.values():
                c.__init__()  # type: ignore[misc]
            for c in self._roles.values():
                c.__init__()  # type: ignore[misc]
            self._providers.clear()


_GLOBAL_REQUEST_MANAGER = LLMRequestManager()


def get_llm_request_manager() -> LLMRequestManager:
    """Return the shared process-wide LLMRequestManager singleton."""
    return _GLOBAL_REQUEST_MANAGER
