"""Comprehensive Dual-Provider Architecture Tests (Tests 1-17).

Verifies strict OpenRouter vs Groq isolation across Pipeline 1 (Existing RAG),
Pipeline 2 (Intelligent RAG), /ask, /ask/stream, /compare, /models, caching,
model compatibility enforcement, HTTP 401/429 handling, optional explicit
cross-provider fallback, FAISS/embedding invariance, and secret non-leakage.
"""

from __future__ import annotations

import asyncio
import json
import shutil
import tempfile
import unittest
import uuid
from collections.abc import AsyncIterator
from typing import Any
from unittest.mock import patch

from fastapi.testclient import TestClient
from langchain_community.vectorstores import FAISS
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage

from app.config import AIProvider, Settings, get_provider_default_model
from app.intelligent_rag.document_profile import clear_document_profile_cache
from app.intelligent_rag.orchestrator import IntelligentRAGOrchestrator
from app.intelligent_rag.query_planner import clear_query_plan_cache
from app.main import app
from app.routes.chat import set_llm_service
from app.routes.upload import set_services as set_upload_services
from app.services.llm_request_manager import get_llm_request_manager
from app.services.llm_service import (
    AllProvidersFailedError,
    IncompatibleModelError,
    LLMService,
    clear_model_cooldowns,
)
from app.services.pdf_processor import PDFProcessor
from app.services.session_vector_registry import SessionVectorRegistry
from app.services.vector_store import VectorStoreService


class _DualTestEmbeddings(Embeddings):
    _TERMS = [
        "python",
        "fastapi",
        "faiss",
        "authentication",
        "groq",
        "openrouter",
        "docker",
        "architecture",
    ]

    def _vec(self, text: str) -> list[float]:
        low = text.lower()
        vec = [float(low.count(t)) for t in self._TERMS]
        if not any(vec):
            vec[0] = 1.0
        return vec

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._vec(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vec(text)


class _DummyHTTPResp:
    def __init__(self, status_code: int, headers: dict[str, str], payload: dict[str, Any]):
        self.status_code = status_code
        self.headers = headers
        self._payload = payload

    def json(self) -> dict[str, Any]:
        return self._payload


class _ProviderHTTPException(Exception):
    def __init__(
        self,
        message: str,
        *,
        status_code: int,
        headers: dict[str, str] | None = None,
        body: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.response = _DummyHTTPResp(
            status_code,
            headers or {},
            body or {"error": {"message": message}},
        )
        self.body = body or {"error": {"message": message}}


class _ScriptedLLM:
    def __init__(self, invoke_fn: Any = None, stream_items: list[Any] | None = None) -> None:
        self._invoke_fn = invoke_fn
        self._stream_items = stream_items or []

    def invoke(self, _messages: Any) -> Any:
        if callable(self._invoke_fn):
            res = self._invoke_fn()
            if isinstance(res, Exception):
                raise res
            return res
        raise RuntimeError("No invoke_fn")

    async def astream(self, _messages: Any) -> AsyncIterator[Any]:
        for item in self._stream_items:
            if isinstance(item, Exception):
                raise item
            yield item


def _make_svc(settings: Settings) -> LLMService:
    svc = LLMService()
    svc.settings = settings
    return svc


def _reset_runtime_state() -> None:
    clear_model_cooldowns()
    clear_document_profile_cache()
    clear_query_plan_cache()
    get_llm_request_manager().reset()


def _build_session_vector_service(tmpdir: str, sid: str) -> VectorStoreService:
    docs = [
        Document(
            page_content=(
                "FastAPI backend uses FAISS vector retrieval with session isolation "
                "and supports Python 3.11 and Docker deployment."
            ),
            metadata={"page": 0, "chunk_index": 0, "source": "arch.pdf"},
        ),
        Document(
            page_content=(
                "Authentication uses X-Chat-Session-Id headers to isolate uploaded PDFs "
                "and embeddings per user session."
            ),
            metadata={"page": 1, "chunk_index": 1, "source": "arch.pdf"},
        ),
    ]
    vec = VectorStoreService(session_id=sid)
    vec.embeddings = _DualTestEmbeddings()
    vec.vectorstore = FAISS.from_documents(docs, vec.embeddings)
    return vec


class TestDualProviderArchitecture(unittest.TestCase):
    def setUp(self) -> None:
        _reset_runtime_state()
        self.tmpdir = tempfile.mkdtemp(prefix="dual_prov_test_")
        self.sid = str(uuid.uuid4())
        self.vec = _build_session_vector_service(self.tmpdir, self.sid)
        self.p_openrouter = AIProvider(
            name="openrouter",
            base_url="https://openrouter.ai/api/v1",
            api_key_env="OPENROUTER_API_KEY",
            models=["openrouter/free", "nvidia/nemotron-3.5-super-vl:free"],
        )
        self.p_groq = AIProvider(
            name="groq",
            base_url="https://api.groq.com/openai/v1",
            api_key_env="GROQ_API_KEY",
            models=["openai/gpt-oss-120b", "openai/gpt-oss-20b"],
        )
        self.providers = {"openrouter": self.p_openrouter, "groq": self.p_groq}
        self.settings = Settings(
            openrouter_api_key="or-secret-key-test-value-999",
            groq_api_key="gsk-secret-key-test-value-888",
            enable_cross_provider_fallback=False,
            llm_max_backoff_retries=1,
            llm_backoff_base_seconds=0.05,
        )

    def tearDown(self) -> None:
        _reset_runtime_state()
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    @staticmethod
    def _planner_json(dimension: str = "System Architecture") -> str:
        return json.dumps(
            {
                "document_type": "technical_spec",
                "user_objective": "Understand backend architecture and session isolation",
                "domain": "Software Engineering",
                "industry": "Cloud",
                "subject": "FastAPI RAG",
                "evaluation_framework": [
                    {
                        "dimension": dimension,
                        "importance": "high",
                        "required_competencies": ["FastAPI", "FAISS", "X-Chat-Session-Id"],
                    }
                ],
                "search_queries": [
                    {
                        "query": "FastAPI FAISS architecture session isolation",
                        "purpose": "Locate architecture overview",
                        "dimension": dimension,
                        "priority": "high",
                    }
                ],
                "answer_requirements": ["Architecture summary [Page 1]", "Session auth [Page 2]"],
            }
        )

    @staticmethod
    def _profile_json() -> str:
        return json.dumps(
            {
                "document_type": "technical_spec",
                "title": "RAG Architecture Spec",
                "main_subject": "FastAPI + FAISS RAG",
                "detected_sections": ["Overview", "Auth"],
                "key_entities": ["FastAPI", "FAISS"],
                "technical_terms": ["embeddings", "X-Chat-Session-Id"],
                "domain_terms": ["vector retrieval"],
                "main_topics": ["architecture", "security"],
                "important_dates_numbers": ["3.11"],
            }
        )

    def _setup_api_svc(self, svc: LLMService) -> TestClient:
        reg = SessionVectorRegistry(4)
        reg._stores[self.sid] = self.vec
        set_upload_services(PDFProcessor(), reg)
        set_llm_service(svc)
        return TestClient(app)

    # ------------------------------------------------------------------
    # TEST 1 & TEST 2 — Pipeline 1 OpenRouter / Groq strict isolation
    # ------------------------------------------------------------------

    def test_01_and_02_pipeline1_strict_openrouter_and_groq(self) -> None:
        svc = _make_svc(self.settings)
        calls: list[tuple[str, str]] = []

        def fake_build(prov: AIProvider, model_id: str, **_kw: Any) -> _ScriptedLLM:
            calls.append((prov.name, model_id))
            return _ScriptedLLM(
                invoke_fn=lambda: AIMessage(content=f"Baseline answer from {prov.name}/{model_id}")
            )

        client = self._setup_api_svc(svc)
        with (
            patch.dict("app.services.llm_service.AI_PROVIDERS", self.providers, clear=True),
            patch("app.services.llm_service.PROVIDER_PRIORITY", ["openrouter", "groq"]),
            patch("app.services.llm_service.provider_has_credentials", return_value=True),
            patch.object(svc, "_build_llm", side_effect=fake_build),
        ):
            r_or = client.post(
                "/ask",
                json={"question": "What is the backend?", "pipeline": "existing", "provider": "openrouter"},
                headers={"X-Chat-Session-Id": self.sid},
            )
            self.assertEqual(r_or.status_code, 200)
            d_or = r_or.json()
            self.assertEqual(d_or["provider_used"], "openrouter")
            self.assertEqual(d_or["requested_provider"], "openrouter")
            self.assertFalse(d_or["fallback_used"])
            self.assertEqual(calls, [("openrouter", "openrouter/free")])

            calls.clear()
            r_groq = client.post(
                "/ask",
                json={"question": "What is the backend?", "pipeline": "existing", "provider": "groq"},
                headers={"X-Chat-Session-Id": self.sid},
            )
            self.assertEqual(r_groq.status_code, 200)
            d_groq = r_groq.json()
            self.assertEqual(d_groq["provider_used"], "groq")
            self.assertEqual(d_groq["requested_provider"], "groq")
            self.assertFalse(d_groq["fallback_used"])
            self.assertEqual(calls, [("groq", "openai/gpt-oss-120b")])

    # ------------------------------------------------------------------
    # TEST 3 & TEST 4 — Pipeline 2 ALL stages strict OpenRouter / Groq
    # ------------------------------------------------------------------

    def test_03_and_04_pipeline2_all_stages_isolated_per_provider(self) -> None:
        svc = _make_svc(self.settings)
        calls: list[tuple[str, str]] = []

        def fake_build_custom(prov: AIProvider, model_id: str, **_kw: Any) -> _ScriptedLLM:
            calls.append((prov.name, model_id))
            idx = len(calls)
            if idx == 1:
                return _ScriptedLLM(invoke_fn=lambda: AIMessage(content=self._profile_json()))
            if idx == 2:
                return _ScriptedLLM(invoke_fn=lambda: AIMessage(content=self._planner_json()))
            return _ScriptedLLM(
                invoke_fn=lambda: AIMessage(content="FastAPI uses FAISS [Page 1] and session headers [Page 2].")
            )

        with (
            patch.dict("app.services.llm_service.AI_PROVIDERS", self.providers, clear=True),
            patch("app.services.llm_service.PROVIDER_PRIORITY", ["openrouter", "groq"]),
            patch("app.services.llm_service.provider_has_credentials", return_value=True),
            patch.object(svc, "_build_custom_llm", side_effect=fake_build_custom),
            patch.object(VectorStoreService, "sessions_directory", return_value=self.tmpdir),
        ):
            orch = IntelligentRAGOrchestrator(self.vec, svc, self.settings)

            # TEST 3: OpenRouter only
            res_or = orch.run(question="Explain architecture", provider="openrouter")
            self.assertTrue(res_or.success)
            self.assertEqual(res_or.provider_used, "openrouter")
            self.assertEqual(res_or.requested_provider, "openrouter")
            self.assertTrue(all(p == "openrouter" for p, _ in calls))
            self.assertGreaterEqual(len(calls), 3)

            # TEST 4: Groq only (new session so profile also regenerates under Groq)
            calls.clear()
            vec2 = _build_session_vector_service(self.tmpdir, str(uuid.uuid4()))
            orch2 = IntelligentRAGOrchestrator(vec2, svc, self.settings)
            res_groq = orch2.run(question="Explain architecture", provider="groq")
            self.assertTrue(res_groq.success)
            self.assertEqual(res_groq.provider_used, "groq")
            self.assertEqual(res_groq.requested_provider, "groq")
            self.assertTrue(all(p == "groq" for p, _ in calls))
            self.assertTrue(all(m == "openai/gpt-oss-120b" for _, m in calls))

    # ------------------------------------------------------------------
    # TEST 5 — Model Compatibility Enforcement
    # ------------------------------------------------------------------

    def test_05_incompatible_model_and_provider_rejected(self) -> None:
        svc = _make_svc(self.settings)
        client = self._setup_api_svc(svc)
        http_calls: list[str] = []

        with (
            patch.dict("app.services.llm_service.AI_PROVIDERS", self.providers, clear=True),
            patch("app.services.llm_service.provider_has_credentials", return_value=True),
            patch.object(svc, "_build_llm", side_effect=lambda *a, **kw: http_calls.append("called")),
            patch.object(svc, "_build_custom_llm", side_effect=lambda *a, **kw: http_calls.append("called")),
        ):
            # OpenRouter model with Groq provider
            r1 = client.post(
                "/ask",
                json={
                    "question": "Test?",
                    "provider": "groq",
                    "model": "nvidia/nemotron-3.5-super-vl:free",
                    "pipeline": "existing",
                },
                headers={"X-Chat-Session-Id": self.sid},
            )
            self.assertEqual(r1.status_code, 400)
            self.assertEqual(r1.json()["error_category"], "incompatible_model")

            # Groq model with OpenRouter provider on Pipeline 2
            r2 = client.post(
                "/ask",
                json={
                    "question": "Test?",
                    "provider": "openrouter",
                    "model": "openai/gpt-oss-120b",
                    "pipeline": "intelligent",
                },
                headers={"X-Chat-Session-Id": self.sid},
            )
            self.assertEqual(r2.status_code, 400)
            self.assertEqual(r2.json()["error_category"], "incompatible_model")
            self.assertEqual(http_calls, [])

            with self.assertRaises(IncompatibleModelError):
                svc.resolve_provider_and_model(
                    selected_provider="groq",
                    requested_model="openrouter/free",
                )

    # ------------------------------------------------------------------
    # TEST 6 — Provider Switching Consistency & Plan Cache Isolation
    # ------------------------------------------------------------------

    def test_06_consecutive_provider_switching_consistency_and_cache_isolation(self) -> None:
        svc = _make_svc(self.settings)
        calls: list[str] = []

        def fake_build_custom(prov: AIProvider, model_id: str, **_kw: Any) -> _ScriptedLLM:
            calls.append(f"{prov.name}:{model_id}")
            if len(calls) in (1,):  # first profile call
                return _ScriptedLLM(invoke_fn=lambda: AIMessage(content=self._profile_json()))
            return _ScriptedLLM(
                invoke_fn=lambda: AIMessage(
                    content=(
                        self._planner_json()
                        if any(k in model_id for k in ("free", "120b"))
                        and calls.count(f"{prov.name}:{model_id}") <= 2
                        else f"Answer via {prov.name} [Page 1]"
                    )
                )
            )

        # Clean deterministic planner vs answer routing via message system role
        calls.clear()

        def smart_custom(prov: AIProvider, model_id: str, **_kw: Any) -> _ScriptedLLM:
            class _RoleLLM:
                def invoke(self, msgs: Any) -> AIMessage:
                    calls.append(prov.name)
                    sys_text = str(getattr(msgs[0], "content", ""))
                    if "document profiling" in sys_text.lower() or "document profile" in sys_text.lower():
                        return AIMessage(content=TestDualProviderArchitecture._profile_json())
                    if "query planning" in sys_text.lower() or "evaluation_framework" in sys_text.lower():
                        return AIMessage(content=TestDualProviderArchitecture._planner_json())
                    return AIMessage(content=f"Evidence answer by {prov.name} [Page 1]")

            return _RoleLLM()  # type: ignore[return-value]

        with (
            patch.dict("app.services.llm_service.AI_PROVIDERS", self.providers, clear=True),
            patch("app.services.llm_service.PROVIDER_PRIORITY", ["openrouter", "groq"]),
            patch("app.services.llm_service.provider_has_credentials", return_value=True),
            patch.object(svc, "_build_custom_llm", side_effect=smart_custom),
            patch.object(VectorStoreService, "sessions_directory", return_value=self.tmpdir),
        ):
            orch = IntelligentRAGOrchestrator(self.vec, svc, self.settings)
            r1 = orch.run(question="Explain auth", provider="openrouter")
            self.assertEqual(r1.provider_used, "openrouter")
            self.assertTrue(all(p == "openrouter" for p in calls))

            calls.clear()
            r2 = orch.run(question="Explain auth", provider="groq")
            self.assertEqual(r2.provider_used, "groq")
            # Must NOT reuse OpenRouter's plan cache blindly when Groq is selected
            self.assertIn("groq", calls)
            self.assertTrue(all(p == "groq" for p in calls))

            calls.clear()
            r3 = orch.run(question="Explain auth", provider="openrouter")
            self.assertEqual(r3.provider_used, "openrouter")
            self.assertTrue(all(p == "openrouter" for p in calls))

    # ------------------------------------------------------------------
    # TEST 7 & TEST 8 — Invalid API Key Isolation (401 on OpenRouter / Groq)
    # ------------------------------------------------------------------

    def test_07_and_08_invalid_api_key_isolation_openrouter_and_groq(self) -> None:
        svc = _make_svc(self.settings)
        client = self._setup_api_svc(svc)
        seen_providers: list[str] = []

        def fake_401(prov: AIProvider, _mid: str, **_kw: Any) -> _ScriptedLLM:
            seen_providers.append(prov.name)
            return _ScriptedLLM(
                invoke_fn=lambda: _ProviderHTTPException("401 Unauthorized: Invalid API key", status_code=401)
            )

        with (
            patch.dict("app.services.llm_service.AI_PROVIDERS", self.providers, clear=True),
            patch("app.services.llm_service.PROVIDER_PRIORITY", ["openrouter", "groq"]),
            patch("app.services.llm_service.provider_has_credentials", return_value=True),
            patch.object(svc, "_build_llm", side_effect=fake_401),
        ):
            # TEST 7: OpenRouter 401 -> zero Groq calls
            r_or = client.post(
                "/ask",
                json={"question": "Hi", "provider": "openrouter", "pipeline": "existing"},
                headers={"X-Chat-Session-Id": self.sid},
            )
            self.assertEqual(r_or.status_code, 502)
            self.assertEqual(r_or.json()["failed_providers"], ["openrouter"])
            self.assertTrue(all(p == "openrouter" for p in seen_providers))

            # TEST 8: Groq 401 -> zero OpenRouter calls
            seen_providers.clear()
            r_groq = client.post(
                "/ask",
                json={"question": "Hi", "provider": "groq", "pipeline": "existing"},
                headers={"X-Chat-Session-Id": self.sid},
            )
            self.assertEqual(r_groq.status_code, 502)
            self.assertEqual(r_groq.json()["failed_providers"], ["groq"])
            self.assertTrue(all(p == "groq" for p in seen_providers))

    # ------------------------------------------------------------------
    # TEST 9 & TEST 10 — HTTP 429 Handling (OpenRouter & Groq Strict Isolation)
    # ------------------------------------------------------------------

    def test_09_and_10_http_429_strict_isolation_both_providers(self) -> None:
        svc = _make_svc(self.settings)
        client = self._setup_api_svc(svc)
        seen_providers: list[str] = []

        def fake_429(prov: AIProvider, _mid: str, **_kw: Any) -> _ScriptedLLM:
            seen_providers.append(prov.name)
            return _ScriptedLLM(
                invoke_fn=lambda: _ProviderHTTPException(
                    "429 Rate limit exceeded",
                    status_code=429,
                    headers={"retry-after": "4"},
                )
            )

        with (
            patch.dict("app.services.llm_service.AI_PROVIDERS", self.providers, clear=True),
            patch("app.services.llm_service.PROVIDER_PRIORITY", ["openrouter", "groq"]),
            patch("app.services.llm_service.provider_has_credentials", return_value=True),
            patch.object(svc.settings, "llm_max_backoff_retries", 0),
            patch.object(svc, "_build_llm", side_effect=fake_429),
        ):
            r_or = client.post(
                "/ask",
                json={"question": "Hi", "provider": "openrouter", "pipeline": "existing"},
                headers={"X-Chat-Session-Id": self.sid},
            )
            self.assertEqual(r_or.status_code, 429)
            self.assertEqual(r_or.json()["failed_providers"], ["openrouter"])
            self.assertEqual(r_or.headers.get("retry-after"), "4")
            self.assertTrue(all(p == "openrouter" for p in seen_providers))

            seen_providers.clear()
            r_groq = client.post(
                "/ask",
                json={"question": "Hi", "provider": "groq", "pipeline": "existing"},
                headers={"X-Chat-Session-Id": self.sid},
            )
            self.assertEqual(r_groq.status_code, 429)
            self.assertEqual(r_groq.json()["failed_providers"], ["groq"])
            self.assertTrue(all(p == "groq" for p in seen_providers))

    # ------------------------------------------------------------------
    # TEST 11 — Optional Cross-Provider Fallback Explicitly Logged
    # ------------------------------------------------------------------

    def test_11_optional_cross_provider_fallback_explicitly_recorded(self) -> None:
        fb_settings = Settings(
            openrouter_api_key="or-secret",
            groq_api_key="gsk-secret",
            enable_cross_provider_fallback=True,
            llm_max_backoff_retries=0,
        )
        svc = _make_svc(fb_settings)

        def fake_build_custom(prov: AIProvider, mid: str, **_kw: Any) -> _ScriptedLLM:
            if prov.name == "openrouter":
                return _ScriptedLLM(
                    invoke_fn=lambda: _ProviderHTTPException("429 Rate limit", status_code=429)
                )
            return _ScriptedLLM(invoke_fn=lambda: AIMessage(content=f"Recovered on {prov.name}/{mid}"))

        with (
            patch.dict("app.services.llm_service.AI_PROVIDERS", self.providers, clear=True),
            patch("app.services.llm_service.PROVIDER_PRIORITY", ["openrouter", "groq"]),
            patch("app.services.llm_service.provider_has_credentials", return_value=True),
            patch.object(svc, "_build_custom_llm", side_effect=fake_build_custom),
        ):
            res = svc.invoke_messages_with_failover(
                [HumanMessage(content="Test")],
                selected_provider="openrouter",
            )
        self.assertEqual(res.provider, "groq")
        self.assertEqual(res.requested_provider, "openrouter")
        self.assertEqual(res.model_used, get_provider_default_model("groq", fb_settings))
        self.assertTrue(res.fallback_used)
        self.assertIsNotNone(res.fallback_reason)
        self.assertIn("openrouter", res.fallback_reason or "")

    # ------------------------------------------------------------------
    # TEST 12 & TEST 13 — Streaming & Non-Streaming Across Both Providers
    # ------------------------------------------------------------------

    def test_12_and_13_streaming_and_non_streaming_both_providers(self) -> None:
        svc = _make_svc(self.settings)

        def fake_stream_llm(prov: AIProvider, mid: str, **_kw: Any) -> _ScriptedLLM:
            return _ScriptedLLM(
                stream_items=[
                    AIMessageChunk(content="Hello "),
                    AIMessageChunk(content=f"from {prov.name} [Page 1].", response_metadata={"finish_reason": "stop"}),
                ]
            )

        def fake_sync_llm(prov: AIProvider, mid: str, **_kw: Any) -> _ScriptedLLM:
            class _RoleLLM:
                def invoke(self, msgs: Any) -> AIMessage:
                    txt = str(getattr(msgs[0], "content", ""))
                    if "document profiling" in txt.lower() or "document profile" in txt.lower():
                        return AIMessage(content=TestDualProviderArchitecture._profile_json())
                    if "query planning" in txt.lower() or "evaluation_framework" in txt.lower():
                        return AIMessage(content=TestDualProviderArchitecture._planner_json())
                    return AIMessage(content=f"Sync {prov.name} answer [Page 1].")

            return _RoleLLM()  # type: ignore[return-value]

        with (
            patch.dict("app.services.llm_service.AI_PROVIDERS", self.providers, clear=True),
            patch("app.services.llm_service.PROVIDER_PRIORITY", ["openrouter", "groq"]),
            patch("app.services.llm_service.provider_has_credentials", return_value=True),
            patch.object(svc, "_build_llm", side_effect=lambda p, m, **kw: fake_stream_llm(p, m, **kw) if kw.get("streaming") or True else fake_sync_llm(p, m, **kw)),
            patch.object(svc, "_build_custom_llm", side_effect=lambda p, m, **kw: fake_sync_llm(p, m, **kw)),
            patch.object(VectorStoreService, "sessions_directory", return_value=self.tmpdir),
        ):
            # Pipeline 1 streaming on Groq & OpenRouter
            client = self._setup_api_svc(svc)
            for prov in ("openrouter", "groq"):
                with client.stream(
                    "POST",
                    "/ask/stream",
                    json={"question": "Hi", "provider": prov, "pipeline": "existing"},
                    headers={"X-Chat-Session-Id": self.sid},
                ) as resp:
                    self.assertEqual(resp.status_code, 200)
                    body = resp.read().decode("utf-8")
                self.assertIn("event: done", body)
                self.assertIn(f'"provider_used": "{prov}"', body)

            # Pipeline 2 non-streaming /ask on OpenRouter & Groq
            for prov in ("openrouter", "groq"):
                r_non = client.post(
                    "/ask",
                    json={"question": "Architecture?", "provider": prov, "pipeline": "intelligent"},
                    headers={"X-Chat-Session-Id": self.sid},
                )
                self.assertEqual(r_non.status_code, 200)
                self.assertEqual(r_non.json()["provider_used"], prov)
                self.assertEqual(r_non.json()["requested_provider"], prov)

            # Pipeline 2 streaming on Groq (astream on answer_generator + sync on profile/planner)
            def intel_stream_custom(prov: AIProvider, mid: str, **_kw: Any) -> _ScriptedLLM:
                class _HybridLLM:
                    def invoke(self, msgs: Any) -> AIMessage:
                        return fake_sync_llm(prov, mid).invoke(msgs)

                    async def astream(self, msgs: Any) -> AsyncIterator[Any]:
                        async for ch in fake_stream_llm(prov, mid).astream(msgs):
                            yield ch

                return _HybridLLM()  # type: ignore[return-value]

            with patch.object(svc, "_build_custom_llm", side_effect=intel_stream_custom):
                with client.stream(
                    "POST",
                    "/ask/stream",
                    json={"question": "Stream architecture", "provider": "groq", "pipeline": "intelligent"},
                    headers={"X-Chat-Session-Id": self.sid},
                ) as resp_p2:
                    self.assertEqual(resp_p2.status_code, 200)
                    body_p2 = resp_p2.read().decode("utf-8")
                self.assertIn("event: done", body_p2)
                self.assertIn('"provider_used": "groq"', body_p2)

    # ------------------------------------------------------------------
    # TEST 14 — Comparison Mode Uses Selected Provider on Both Sides
    # ------------------------------------------------------------------

    def test_14_compare_mode_routes_both_pipelines_through_selected_provider(self) -> None:
        svc = _make_svc(self.settings)
        used: list[tuple[str, str]] = []

        def fake_sync(prov: AIProvider, mid: str, **_kw: Any) -> _ScriptedLLM:
            used.append((prov.name, mid))

            class _RespLLM:
                def invoke(self, msgs: Any) -> AIMessage:
                    txt = str(getattr(msgs[0], "content", ""))
                    if "document profiling" in txt.lower() or "document profile" in txt.lower():
                        return AIMessage(content=TestDualProviderArchitecture._profile_json())
                    if "query planning" in txt.lower() or "evaluation_framework" in txt.lower():
                        return AIMessage(content=TestDualProviderArchitecture._planner_json())
                    return AIMessage(content=f"Comparison answer via {prov.name} [Page 1].")

            return _RespLLM()  # type: ignore[return-value]

        client = self._setup_api_svc(svc)
        with (
            patch.dict("app.services.llm_service.AI_PROVIDERS", self.providers, clear=True),
            patch("app.services.llm_service.PROVIDER_PRIORITY", ["openrouter", "groq"]),
            patch("app.services.llm_service.provider_has_credentials", return_value=True),
            patch.object(svc, "_build_llm", side_effect=fake_sync),
            patch.object(svc, "_build_custom_llm", side_effect=fake_sync),
            patch.object(VectorStoreService, "sessions_directory", return_value=self.tmpdir),
        ):
            r = client.post(
                "/compare",
                json={"question": "Compare architecture", "provider": "groq", "include_sources": True},
                headers={"X-Chat-Session-Id": self.sid},
            )
            self.assertEqual(r.status_code, 200)
            data = r.json()
            self.assertEqual(data["provider_requested"], "groq")
            self.assertEqual(data["existing"]["provider_used"], "groq")
            self.assertEqual(data["intelligent"]["provider_used"], "groq")
            self.assertTrue(all(p == "groq" for p, _ in used))

    # ------------------------------------------------------------------
    # TEST 15 — Embedding & FAISS Invariance
    # ------------------------------------------------------------------

    def test_15_embedding_and_faiss_unchanged_across_provider_switches(self) -> None:
        svc = _make_svc(self.settings)
        docs_before = [d.page_content for d in self.vec.similarity_search("FastAPI FAISS", k=2)]
        dim_before = self.vec.vectorstore.index.d  # type: ignore[union-attr]

        def fake_any(prov: AIProvider, mid: str, **_kw: Any) -> _ScriptedLLM:
            return _ScriptedLLM(invoke_fn=lambda: AIMessage(content=f"Ok {prov.name}"))

        with (
            patch.dict("app.services.llm_service.AI_PROVIDERS", self.providers, clear=True),
            patch("app.services.llm_service.provider_has_credentials", return_value=True),
            patch.object(svc, "_build_llm", side_effect=fake_any),
        ):
            svc.generate_answer("FastAPI FAISS", self.vec.similarity_search("FastAPI FAISS", k=2), selected_provider="openrouter")
            svc.generate_answer("FastAPI FAISS", self.vec.similarity_search("FastAPI FAISS", k=2), selected_provider="groq")

        docs_after = [d.page_content for d in self.vec.similarity_search("FastAPI FAISS", k=2)]
        dim_after = self.vec.vectorstore.index.d  # type: ignore[union-attr]
        self.assertEqual(dim_before, dim_after)
        self.assertEqual(docs_before, docs_after)

    # ------------------------------------------------------------------
    # TEST 16 — /models Catalog & Zero Secret Key Leakage
    # ------------------------------------------------------------------

    def test_16_models_catalog_and_no_secret_key_leaks(self) -> None:
        svc = _make_svc(self.settings)
        client = self._setup_api_svc(svc)
        with (
            patch("app.routes.health.get_settings", return_value=self.settings),
            patch("app.services.llm_service.get_settings", return_value=self.settings),
        ):
            r_models = client.get("/models")
            r_summary = client.get("/runtime-summary")
        self.assertEqual(r_models.status_code, 200)
        d_models = r_models.json()
        self.assertEqual(d_models["default_provider"], "openrouter")
        prov_ids = {p["id"] for p in d_models["providers"]}
        self.assertEqual(prov_ids, {"openrouter", "groq"})
        raw_blob = json.dumps(d_models) + json.dumps(r_summary.json())
        self.assertNotIn("or-secret-key-test-value-999", raw_blob)
        self.assertNotIn("gsk-secret-key-test-value-888", raw_blob)


if __name__ == "__main__":
    unittest.main()
