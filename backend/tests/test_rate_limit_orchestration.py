"""Comprehensive tests for Phase 2-5 LLM request orchestration, caching, streaming & observability."""

from __future__ import annotations

import asyncio
import json
import tempfile
import threading
import time
import unittest
import uuid
from collections.abc import AsyncGenerator
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from unittest.mock import patch

from fastapi.testclient import TestClient
from langchain_core.documents import Document
from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage

from app.config import AIProvider
from app.intelligent_rag.document_profile import (
    DocumentProfileService,
    clear_document_profile_cache,
)
from app.intelligent_rag.orchestrator import IntelligentRAGOrchestrator
from app.intelligent_rag.query_planner import (
    QueryPlannerService,
    clear_query_plan_cache,
)
from app.main import app
from app.services.llm_request_manager import (
    extract_rate_limit_details,
    get_llm_request_manager,
    parse_duration_seconds,
)
from app.services.llm_service import (
    LLMService,
    StreamInterruptedError,
    clear_model_cooldowns,
)


class _DummyHTTPResponse:
    def __init__(self, status_code: int, headers: dict[str, str], payload: dict[str, Any]):
        self.status_code = status_code
        self.headers = headers
        self._payload = payload

    def json(self) -> dict[str, Any]:
        return self._payload


class _RateLimitHTTPException(RuntimeError):
    def __init__(
        self,
        message: str,
        *,
        status_code: int = 429,
        headers: dict[str, str] | None = None,
        payload: dict[str, Any] | None = None,
    ):
        super().__init__(message)
        self.status_code = status_code
        self.response = _DummyHTTPResponse(status_code, headers or {}, payload or {})


class _ScriptedChatLLM:
    def __init__(
        self,
        *,
        invoke_fn: Any = None,
        stream_chunks: list[Any] | None = None,
    ):
        self._invoke_fn = invoke_fn
        self._stream_chunks = list(stream_chunks or [])

    def invoke(self, _messages: Any) -> Any:
        if callable(self._invoke_fn):
            res = self._invoke_fn()
            if isinstance(res, Exception):
                raise res
            return res
        return AIMessage(content="ok", response_metadata={"finish_reason": "stop"})

    async def astream(self, _messages: Any) -> AsyncGenerator[Any, None]:
        for chunk in self._stream_chunks:
            if isinstance(chunk, Exception):
                raise chunk
            yield chunk


class _MockVectorStore:
    def __init__(self, tmpdir: str, docs: list[Document] | None = None):
        self.session_id = str(uuid.uuid4())
        self._tmpdir = tmpdir
        self.docs = docs or [
            Document(
                page_content=(
                    "Aarav Sharma, B.Tech CSE, IIT Delhi. ML Engineer Intern built FAISS RAG "
                    "pipeline reducing latency from 2.4s to 0.9s. Skills: Python, FastAPI, React, Docker."
                ),
                metadata={"page": 0, "chunk_index": 0, "source_file": "resume.pdf"},
            ),
            Document(
                page_content="Fine-tuned Llama-3-8B with LoRA on 50k examples; Kubernetes microservice CI/CD.",
                metadata={"page": 1, "chunk_index": 1, "source_file": "resume.pdf"},
            ),
        ]

    @property
    def is_ready(self) -> bool:
        return True

    def similarity_search(self, _query: str, k: int | None = None) -> list[Document]:
        return self.docs[: (k or 4)]

    def similarity_search_with_score(self, query: str, k: int | None = None) -> list[tuple[Document, float]]:
        return [(d, 0.25) for d in self.similarity_search(query, k=k)]

    def get_all_documents(self) -> list[Document]:
        return self.docs

    def embed_query(self, _text: str) -> None:
        return None

    def embed_documents(self, _texts: list[str]) -> None:
        return None

    def profile_path(self) -> str:
        return f"{self._tmpdir}/{self.session_id}_profile.json"


class TestRateLimitOrchestrationAndObservability(unittest.TestCase):
    def setUp(self) -> None:
        clear_model_cooldowns()
        clear_query_plan_cache()
        clear_document_profile_cache()
        get_llm_request_manager().reset()

    def tearDown(self) -> None:
        clear_model_cooldowns()
        clear_query_plan_cache()
        clear_document_profile_cache()
        get_llm_request_manager().reset()

    def test_header_and_duration_extraction_for_openrouter_and_groq(self) -> None:
        self.assertEqual(parse_duration_seconds("2.5"), 2.5)
        self.assertAlmostEqual(parse_duration_seconds("250ms") or 0.0, 0.25, places=3)
        self.assertEqual(parse_duration_seconds("1m30s"), 90.0)

        or_exc = _RateLimitHTTPException(
            "Error code: 429 - Provider returned error",
            headers={"Retry-After": "4", "X-RateLimit-Remaining": "0"},
            payload={
                "error": {
                    "code": 429,
                    "message": "Provider returned error",
                    "metadata": {
                        "provider_name": "Google AI Studio",
                        "limit_source": "upstream_provider_shared_pool",
                        "raw": "rate-limited upstream",
                    },
                }
            },
        )
        or_info = extract_rate_limit_details(or_exc)
        self.assertEqual(or_info.retry_after_s, 4.0)
        self.assertEqual(or_info.limit_source, "upstream_provider_shared_pool")
        self.assertEqual(or_info.upstream_provider, "Google AI Studio")

        groq_exc = _RateLimitHTTPException(
            "Rate limit reached: Please try again in 1.75s",
            headers={"x-ratelimit-reset-requests": "1.5s", "x-ratelimit-remaining-requests": "0"},
        )
        groq_info = extract_rate_limit_details(groq_exc)
        self.assertEqual(groq_info.retry_after_s, 1.5)
        self.assertEqual(groq_info.headers.get("x-ratelimit-remaining-requests"), "0")

    def test_openrouter_429_and_groq_429_fallback_with_separate_provider_tracking(self) -> None:
        svc = LLMService()
        p_or = AIProvider("openrouter", "https://openrouter.ai/api/v1", "OPENROUTER_API_KEY", ["google/gemma-4-31b-it:free"])
        p_groq = AIProvider("groq", "https://api.groq.com/openai/v1", "GROQ_API_KEY", ["openai/gpt-oss-120b"])

        or_429 = _RateLimitHTTPException(
            "Error code: 429 - Provider returned error",
            headers={"Retry-After": "2"},
            payload={"error": {"metadata": {"limit_source": "upstream_provider_shared_pool"}}},
        )
        groq_ok = AIMessage(
            content="Fallback from Groq succeeded.",
            usage_metadata={"input_tokens": 120, "output_tokens": 45, "total_tokens": 165},
            response_metadata={"finish_reason": "stop"},
        )

        with (
            patch.object(svc, "_intelligent_attempt_sequence", return_value=[(p_or, "google/gemma-4-31b-it:free"), (p_groq, "openai/gpt-oss-120b")]),
            patch.object(
                svc,
                "_build_custom_llm",
                side_effect=[
                    _ScriptedChatLLM(invoke_fn=lambda: or_429),
                    _ScriptedChatLLM(invoke_fn=lambda: groq_ok),
                ],
            ),
        ):
            res = svc.invoke_messages_with_failover(
                [HumanMessage(content="Evaluate resume")],
                preferred_model="google/gemma-4-31b-it:free",
                stage="query_planner",
            )

        self.assertEqual(res.provider, "groq")
        self.assertTrue(res.fallback_used)
        self.assertIn("openrouter/google/gemma-4-31b-it:free:rate_limit", res.fallback_reason or "")

        snap = get_llm_request_manager().snapshot()
        self.assertEqual(snap["providers"]["openrouter"]["rate_limit_429_count"], 1)
        self.assertEqual(snap["providers"]["openrouter"]["last_limit_source"], "upstream_provider_shared_pool")
        self.assertEqual(snap["providers"]["groq"]["successful_calls"], 1)
        self.assertEqual(snap["providers"]["groq"]["rate_limit_429_count"], 0)
        self.assertEqual(snap["intelligent_roles"]["query_planner"]["total_tokens"], 165)

        # Simulate Groq returning 429 and falling back to OpenRouter
        clear_model_cooldowns()
        groq_429 = _RateLimitHTTPException(
            "429 Too Many Requests",
            headers={"x-ratelimit-reset-requests": "3s"},
        )
        or_ok = AIMessage(
            content="OpenRouter fallback succeeded.",
            usage_metadata={"input_tokens": 80, "output_tokens": 20, "total_tokens": 100},
            response_metadata={"finish_reason": "stop"},
        )
        with (
            patch.object(svc, "_intelligent_attempt_sequence", return_value=[(p_groq, "openai/gpt-oss-120b"), (p_or, "google/gemma-4-31b-it:free")]),
            patch.object(
                svc,
                "_build_custom_llm",
                side_effect=[
                    _ScriptedChatLLM(invoke_fn=lambda: groq_429),
                    _ScriptedChatLLM(invoke_fn=lambda: or_ok),
                ],
            ),
        ):
            res2 = svc.invoke_messages_with_failover(
                [HumanMessage(content="Answer")],
                preferred_model="openai/gpt-oss-120b",
                stage="answer_generator",
            )
        self.assertEqual(res2.provider, "openrouter")
        snap2 = get_llm_request_manager().snapshot()
        self.assertEqual(snap2["providers"]["groq"]["rate_limit_429_count"], 1)
        self.assertEqual(snap2["intelligent_roles"]["answer_generator"]["total_tokens"], 100)

    def test_both_providers_429_uses_bounded_backoff_and_never_retries_permanent_404(self) -> None:
        svc = LLMService()
        p_or = AIProvider("openrouter", "https://openrouter.ai/api/v1", "OPENROUTER_API_KEY", ["m-or"])
        p_groq = AIProvider("groq", "https://api.groq.com/openai/v1", "GROQ_API_KEY", ["m-groq"])
        or_429 = _RateLimitHTTPException("429 limit", headers={"Retry-After": "1.2"})
        groq_429 = _RateLimitHTTPException("429 limit", headers={"x-ratelimit-reset-requests": "1.0s"})
        permanent_404 = _RateLimitHTTPException("404 model unavailable", status_code=404)

        sleep_calls: list[float] = []
        build_calls = 0

        def fake_build(_p: AIProvider, model_id: str, **_kw: Any) -> _ScriptedChatLLM:
            nonlocal build_calls
            build_calls += 1
            if model_id == "m-or":
                return _ScriptedChatLLM(invoke_fn=lambda: or_429)
            if model_id == "m-groq":
                return _ScriptedChatLLM(invoke_fn=lambda: groq_429)
            return _ScriptedChatLLM(invoke_fn=lambda: permanent_404)

        with (
            patch.object(svc.settings, "llm_max_backoff_retries", 1),
            patch.object(
                svc,
                "_intelligent_attempt_sequence",
                return_value=[(p_or, "m-or"), (p_groq, "m-groq"), (p_or, "m-dead-404")],
            ),
            patch.object(svc, "_build_custom_llm", side_effect=fake_build),
            patch("app.services.llm_service.time.sleep", side_effect=lambda s: sleep_calls.append(s)),
        ):
            with self.assertRaises(RuntimeError) as ctx:
                svc.invoke_messages_with_failover([HumanMessage(content="Test")])
        self.assertIn("429", str(ctx.exception))
        # Round 0: 3 models (m-or, m-groq, m-dead-404) -> sleep once -> Round 1: only 2 transient (m-or, m-groq), NEVER m-dead-404
        self.assertEqual(build_calls, 5)
        self.assertEqual(len(sleep_calls), 1)
        self.assertGreaterEqual(sleep_calls[0], 1.2)

    def test_simultaneous_requests_respect_configured_concurrency_caps(self) -> None:
        svc = LLMService()
        p_or = AIProvider("openrouter", "https://openrouter.ai/api/v1", "OPENROUTER_API_KEY", ["openrouter/free"])
        lock = threading.Lock()
        active = 0
        max_seen = 0

        def slow_invoke() -> AIMessage:
            nonlocal active, max_seen
            with lock:
                active += 1
                max_seen = max(max_seen, active)
            time.sleep(0.05)
            with lock:
                active -= 1
            return AIMessage(content="done", response_metadata={"finish_reason": "stop"})

        with (
            patch.object(svc, "_intelligent_attempt_sequence", return_value=[(p_or, "openrouter/free")]),
            patch.object(svc, "_build_custom_llm", side_effect=lambda *_a, **_k: _ScriptedChatLLM(invoke_fn=slow_invoke)),
        ):
            with ThreadPoolExecutor(max_workers=6) as pool:
                futures = [
                    pool.submit(
                        svc.invoke_messages_with_failover,
                        [HumanMessage(content=f"q{i}")],
                        preferred_model="openrouter/free",
                    )
                    for i in range(6)
                ]
                results = [f.result() for f in futures]

        self.assertEqual(len(results), 6)
        # Configured openrouter_max_concurrency is 2
        self.assertLessEqual(max_seen, 2)

    def test_pipeline2_10_consecutive_questions_and_caching_plus_observability_endpoint(self) -> None:
        svc = LLMService()
        planner_plan_json = json.dumps(
            {
                "document_type": "Resume",
                "user_objective": "Evaluate ML engineering seniority",
                "domain": "Software Engineering",
                "industry": "AI/ML",
                "subject": "Aarav Sharma",
                "evaluation_framework": [
                    {
                        "dimension": "RAG Systems",
                        "importance": "high",
                        "required_competencies": ["FAISS", "latency"],
                    }
                ],
                "search_queries": [
                    {
                        "query": "FAISS RAG pipeline latency optimization experience",
                        "purpose": "Check RAG systems experience",
                        "dimension": "RAG Systems",
                        "priority": "high",
                    }
                ],
                "answer_requirements": ["Cited evaluation"],
            }
        )
        profile_json = json.dumps(
            {
                "document_type": "Resume",
                "title": "Aarav Sharma Resume",
                "main_subject": "ML Engineer candidate resume",
                "detected_sections": ["Experience", "Skills"],
                "key_entities": ["IIT Delhi", "FAISS"],
                "technical_terms": ["RAG", "LoRA"],
                "domain_terms": ["latency"],
                "main_topics": ["ML Engineering"],
                "important_dates_numbers": ["0.9s"],
            }
        )
        p_or = AIProvider("openrouter", "https://openrouter.ai/api/v1", "OPENROUTER_API_KEY", ["openrouter/free"])

        def scripted_call(messages: list[Any], **kwargs: Any) -> Any:
            stage = kwargs.get("stage", "answer_generator")
            if stage == "document_profile":
                return AIMessage(content=profile_json, usage_metadata={"input_tokens": 50, "output_tokens": 40, "total_tokens": 90})
            if stage == "query_planner":
                return AIMessage(content=planner_plan_json, usage_metadata={"input_tokens": 60, "output_tokens": 55, "total_tokens": 115})
            return AIMessage(content="Candidate shows strong FAISS RAG experience [Page 1].", usage_metadata={"input_tokens": 100, "output_tokens": 30, "total_tokens": 130})

        with tempfile.TemporaryDirectory() as tmpdir:
            vec = _MockVectorStore(tmpdir)
            orch = IntelligentRAGOrchestrator(vec, svc)  # type: ignore[arg-type]

            with (
                patch.object(svc, "_intelligent_attempt_sequence", return_value=[(p_or, "openrouter/free")]),
                patch.object(
                    svc,
                    "_build_custom_llm",
                    side_effect=lambda *_a, **_kw: _ScriptedChatLLM(
                        invoke_fn=lambda: scripted_call([], stage=_kw.get("json_mode") and "query_planner" or "answer_generator")
                    ),
                ),
            ):
                pass  # Use direct build routing below by checking system prompt content

            def build_by_prompt(_prov: Any, _mid: str, **kwargs: Any) -> Any:
                class _PromptRouter:
                    def invoke(self, msgs: list[Any]) -> Any:
                        sys_txt = str(msgs[0].content).lower()
                        if "profiling assistant" in sys_txt:
                            return scripted_call(msgs, stage="document_profile")
                        if "retrieval strategist" in sys_txt:
                            return scripted_call(msgs, stage="query_planner")
                        return scripted_call(msgs, stage="answer_generator")

                return _PromptRouter()

            with (
                patch.object(svc, "_intelligent_attempt_sequence", return_value=[(p_or, "openrouter/free")]),
                patch.object(svc, "_build_custom_llm", side_effect=build_by_prompt),
            ):
                # 1. Simple question (builds profile once + plans once + answers once = 3 calls)
                r1 = orch.run(question="What tools does Aarav use?")
                self.assertTrue(r1.success)
                self.assertEqual(r1.trace.llm_calls, 3)

                # 2. Complex evaluation + repeat consecutive questions -> Query Plan cache eliminates duplicate planner calls!
                r2 = orch.run(question="Evaluate ML engineering experience and latency impact.")
                self.assertTrue(r2.success)
                self.assertEqual(r2.trace.llm_calls, 2)  # profile cached -> only planner + answer

                for i in range(8):
                    rk = orch.run(question="Evaluate ML engineering experience and latency impact.")
                    self.assertTrue(rk.success)
                    self.assertEqual(rk.trace.llm_calls, 1)  # profile + query plan BOTH cached -> only 1 answer call!

        # Verify /runtime-summary exposes separate pipeline + Query Planner vs Answer Generator stats
        client = TestClient(app)
        summary_resp = client.get("/runtime-summary")
        self.assertEqual(summary_resp.status_code, 200)
        obs = summary_resp.json()["llm_observability"]
        intel_stats = obs["pipelines"]["intelligent"]
        self.assertEqual(intel_stats["successful_calls"], 13)  # 3 + 2 + 8*1
        self.assertGreater(intel_stats["cache_hit_rate"], 0.5)
        self.assertEqual(obs["intelligent_roles"]["query_planner"]["successful_calls"], 2)
        self.assertEqual(obs["intelligent_roles"]["answer_generator"]["successful_calls"], 10)
        self.assertEqual(obs["intelligent_roles"]["document_profile"]["successful_calls"], 1)

    def test_streaming_mid_stream_error_raises_without_silent_retry(self) -> None:
        svc = LLMService()
        p_or = AIProvider("openrouter", "https://openrouter.ai/api/v1", "OPENROUTER_API_KEY", ["openrouter/free"])
        p_groq = AIProvider("groq", "https://api.groq.com/openai/v1", "GROQ_API_KEY", ["openai/gpt-oss-120b"])

        mid_stream_err_llm = _ScriptedChatLLM(
            stream_chunks=[
                AIMessageChunk(content="Partial token "),
                AIMessageChunk(content="", response_metadata={"error": {"code": 429, "message": "Mid-stream rate limit"}}),
            ]
        )

        async def _run() -> None:
            with (
                patch.object(svc, "_intelligent_attempt_sequence", return_value=[(p_or, "openrouter/free"), (p_groq, "openai/gpt-oss-120b")]),
                patch.object(svc, "_build_custom_llm", return_value=mid_stream_err_llm),
            ):
                async for _ in svc.stream_messages_with_failover([HumanMessage(content="Stream test")]):
                    pass

        with self.assertRaises(StreamInterruptedError) as ctx:
            asyncio.run(_run())
        self.assertTrue(ctx.exception.partial_received)

        # Also test QueryPlanner local JSON repair avoids extra LLM repair call on trailing comma
        planner = QueryPlannerService(svc)
        p_ok = '{"document_type":"Resume","user_objective":"Test","domain":"CS","industry":"Tech","subject":"Dev","evaluation_framework":[],"search_queries":[{"query":"Python FastAPI experience","purpose":"Check stack","dimension":"Stack","priority":"high",},],"answer_requirements":["Cited answer"],}'
        with (
            patch.object(svc, "_intelligent_attempt_sequence", return_value=[(p_or, "openrouter/free")]),
            patch.object(svc, "_build_custom_llm", return_value=_ScriptedChatLLM(invoke_fn=lambda: AIMessage(content=p_ok))),
        ):
            plan, calls = planner.plan(question="Check FastAPI experience", profile=None, session_id="s-repair")
        self.assertFalse(plan.used_fallback)
        self.assertEqual(len(calls), 1)  # Zero extra JSON repair LLM calls!

    def test_openrouter_daily_quota_ms_reset_skips_same_provider_models_and_fails_over(self) -> None:
        svc = LLMService()
        p_or = AIProvider(
            "openrouter",
            "https://openrouter.ai/api/v1",
            "OPENROUTER_API_KEY",
            ["openrouter/free", "nvidia/nemotron-3.5-super-vl:free", "baidu/ernie-5.5-flash-preview:free"],
        )
        p_groq = AIProvider("groq", "https://api.groq.com/openai/v1", "GROQ_API_KEY", ["openai/gpt-oss-120b"])

        ms_reset = str(int((time.time() + 3600) * 1000))
        daily_exc = _RateLimitHTTPException(
            "Error code: 429 - Rate limit exceeded: free-models-per-day",
            headers={"x-ratelimit-limit": "50", "x-ratelimit-remaining": "0", "x-ratelimit-reset": ms_reset},
            payload={"error": {"code": 429, "metadata": {"limit_source": "openrouter_free_tier_daily"}}},
        )
        info = extract_rate_limit_details(daily_exc)
        self.assertIsNotNone(info.retry_after_s)
        self.assertLessEqual(info.retry_after_s or 0.0, 3605.0)
        self.assertGreater(info.retry_after_s or 0.0, 3500.0)

        invoked_models: list[str] = []

        def fake_build(_p: AIProvider, mid: str, **_kw: Any) -> _ScriptedChatLLM:
            invoked_models.append(mid)
            if mid != "openai/gpt-oss-120b":
                return _ScriptedChatLLM(invoke_fn=lambda: daily_exc)
            return _ScriptedChatLLM(invoke_fn=lambda: AIMessage(content="Groq saved the day."))

        with (
            patch.object(
                svc,
                "_intelligent_attempt_sequence",
                return_value=[
                    (p_or, "openrouter/free"),
                    (p_or, "nvidia/nemotron-3.5-super-vl:free"),
                    (p_or, "baidu/ernie-5.5-flash-preview:free"),
                    (p_groq, "openai/gpt-oss-120b"),
                ],
            ),
            patch.object(svc, "_build_custom_llm", side_effect=fake_build),
        ):
            res = svc.invoke_messages_with_failover([HumanMessage(content="Test")])

        # Only 1 OpenRouter model tried -> remaining 2 OpenRouter models skipped immediately -> Groq called!
        self.assertEqual(invoked_models, ["openrouter/free", "openai/gpt-oss-120b"])
        self.assertEqual(res.provider, "groq")
        self.assertTrue(get_llm_request_manager().is_provider_quota_exhausted("openrouter"))

    def test_quota_skip_never_raises_none_and_post_ask_returns_structured_429(self) -> None:
        from app.routes.chat import set_llm_service
        from app.routes.upload import set_services as set_upload_services
        from app.services.llm_service import AllProvidersFailedError
        from app.services.pdf_processor import PDFProcessor
        from app.services.session_vector_registry import SessionVectorRegistry

        svc = LLMService()
        p_or = AIProvider(
            "openrouter",
            "https://openrouter.ai/api/v1",
            "OPENROUTER_API_KEY",
            ["nvidia/nemotron-3.5-super-vl:free", "openrouter/free"],
        )
        daily_exc = _RateLimitHTTPException(
            "Error code: 429 - Rate limit exceeded: free-models-per-day",
            headers={
                "x-ratelimit-limit": "50",
                "x-ratelimit-remaining": "0",
                "x-ratelimit-reset": str(int((time.time() + 1200) * 1000)),
                "cf-ray": "ray-test-429",
            },
            payload={"error": {"code": 429, "metadata": {"limit_source": "openrouter_free_tier_daily", "raw": "Daily free quota exhausted"}}},
        )
        with (
            patch.object(svc.settings, "llm_max_backoff_retries", 0),
            patch.object(svc, "_intelligent_attempt_sequence", return_value=[(p_or, "nvidia/nemotron-3.5-super-vl:free"), (p_or, "openrouter/free")]),
            patch.object(svc, "_build_custom_llm", return_value=_ScriptedChatLLM(invoke_fn=lambda: daily_exc)),
        ):
            # Call 1 hits 429 and sets openrouter daily quota exhausted
            with self.assertRaises(AllProvidersFailedError) as ctx1:
                svc.invoke_messages_with_failover(
                    [HumanMessage(content="Q1")],
                    preferred_model="nvidia/nemotron-3.5-super-vl:free",
                )
            self.assertNotIn("None", str(ctx1.exception))

            # Call 2 skips all openrouter models cleanly -> MUST NOT raise 'All OpenRouter/Groq providers failed: None'
            with self.assertRaises(AllProvidersFailedError) as ctx2:
                svc.invoke_messages_with_failover(
                    [HumanMessage(content="Q2")],
                    preferred_model="nvidia/nemotron-3.5-super-vl:free",
                )
        msg2 = str(ctx2.exception)
        self.assertNotIn(": None", msg2)
        self.assertEqual(ctx2.exception.error_category, "quota_exhausted")
        self.assertEqual(ctx2.exception.failed_providers, ["openrouter"])
        self.assertIsNotNone(ctx2.exception.retry_after_s)
        self.assertEqual(ctx2.exception.provider_details[0]["request_id"], "ray-test-429")

        # Verify POST /ask returns structured HTTP 429 (not raw 500) with error_category, failed_providers, retry_after_seconds, request_id
        with tempfile.TemporaryDirectory() as tmpdir:
            sid = str(uuid.uuid4())
            reg = SessionVectorRegistry(4)
            reg._stores[sid] = _MockVectorStore(tmpdir)  # type: ignore[assignment]
            set_upload_services(PDFProcessor(), reg)
            set_llm_service(svc)
            client = TestClient(app)
            with (
                patch.object(svc.settings, "llm_max_backoff_retries", 0),
                patch.object(svc, "_intelligent_attempt_sequence", return_value=[(p_or, "nvidia/nemotron-3.5-super-vl:free")]),
                patch.object(svc, "_build_custom_llm", return_value=_ScriptedChatLLM(invoke_fn=lambda: daily_exc)),
            ):
                resp = client.post(
                    "/ask",
                    json={
                        "question": "Evaluate resume",
                        "model": "nvidia/nemotron-3.5-super-vl:free",
                        "pipeline": "intelligent",
                    },
                    headers={"X-Chat-Session-Id": sid},
                )
        self.assertEqual(resp.status_code, 429)
        body = resp.json()
        self.assertEqual(body["error_category"], "quota_exhausted")
        self.assertEqual(body["failed_providers"], ["openrouter"])
        self.assertIsNotNone(body["retry_after_seconds"])
        self.assertIn("retry_message", body)
        self.assertIn("request_id", body)
        self.assertNotIn("Traceback", json.dumps(body))

    def test_empty_error_body_and_unexpected_exception_never_produce_none_and_groq_uses_own_model(self) -> None:
        from app.services.llm_service import AllProvidersFailedError

        svc = LLMService()
        p_or = AIProvider("openrouter", "https://openrouter.ai/api/v1", "OPENROUTER_API_KEY", ["nvidia/nemotron-3.5-super-vl:free"])
        p_groq = AIProvider("groq", "https://api.groq.com/openai/v1", "GROQ_API_KEY", ["openai/gpt-oss-120b"])

        # 1. Empty exception body + unexpected KeyError never produce ": None"
        empty_err = RuntimeError("")
        unexpected_err = KeyError("choices")
        with (
            patch.object(svc.settings, "llm_max_backoff_retries", 0),
            patch.object(svc, "_intelligent_attempt_sequence", return_value=[(p_or, "nvidia/nemotron-3.5-super-vl:free"), (p_groq, "openai/gpt-oss-120b")]),
            patch.object(
                svc,
                "_build_custom_llm",
                side_effect=[
                    _ScriptedChatLLM(invoke_fn=lambda: empty_err),
                    _ScriptedChatLLM(invoke_fn=lambda: unexpected_err),
                ],
            ),
        ):
            with self.assertRaises(AllProvidersFailedError) as ctx:
                svc.invoke_messages_with_failover(
                    [HumanMessage(content="Test")],
                    preferred_model="nvidia/nemotron-3.5-super-vl:free",
                )
        self.assertNotIn(": None", str(ctx.exception))
        self.assertIn("choices", str(ctx.exception))
        self.assertEqual(ctx.exception.failed_providers, ["openrouter", "groq"])

        # 2. Verify OpenRouter failure with selected frontend model passes Groq's OWN model ID (never OpenRouter slug)
        seen_groq_models: list[str] = []

        def fake_build(prov: AIProvider, mid: str, **_kw: Any) -> _ScriptedChatLLM:
            if prov.name == "groq":
                seen_groq_models.append(mid)
                return _ScriptedChatLLM(invoke_fn=lambda: AIMessage(content="Groq own model answer."))
            return _ScriptedChatLLM(invoke_fn=lambda: _RateLimitHTTPException("404 model unavailable", status_code=404))

        fake_providers = {"openrouter": p_or, "groq": p_groq}
        with (
            patch.dict("app.services.llm_service.AI_PROVIDERS", fake_providers, clear=True),
            patch("app.services.llm_service.PROVIDER_PRIORITY", ["openrouter", "groq"]),
            patch("app.services.llm_service.provider_has_credentials", return_value=True),
            patch.object(svc.settings, "enable_cross_provider_fallback", True),
            patch.object(svc, "_build_custom_llm", side_effect=fake_build),
        ):
            res = svc.invoke_messages_with_failover(
                [HumanMessage(content="Fallback test")],
                preferred_model="nvidia/nemotron-3.5-super-vl:free",
            )
        self.assertEqual(res.provider, "groq")
        self.assertEqual(res.model_used, "openai/gpt-oss-120b")
        self.assertEqual(seen_groq_models, ["openai/gpt-oss-120b"])


if __name__ == "__main__":
    unittest.main()
