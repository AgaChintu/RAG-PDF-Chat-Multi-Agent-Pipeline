"""Stress tests for blank assistant response prevention, failover, and streaming."""

from __future__ import annotations

import asyncio
import json
import unittest
import uuid
from collections.abc import AsyncGenerator
from typing import Any
from unittest.mock import patch

from fastapi.testclient import TestClient
from langchain_core.documents import Document
from langchain_core.messages import AIMessage, AIMessageChunk

from app.config import AI_PROVIDERS, AIProvider
from app.main import app
from app.routes.chat import _stream_pipeline, set_llm_service
from app.routes.upload import set_services as set_upload_services
from app.services.llm_service import (
    EmptyLLMResponseError,
    LLMService,
    StreamInterruptedError,
    clear_model_cooldowns,
    validate_llm_text_response,
)
from app.services.pdf_processor import PDFProcessor
from app.services.session_vector_registry import SessionVectorRegistry


class _MockFakeChatLLM:
    """Simulates a LangChain ChatOpenAI client with scripted invoke/astream behaviors."""

    def __init__(self, invoke_plan: list[Any] | None = None, stream_plan: list[Any] | None = None):
        self._invoke_plan = list(invoke_plan or [])
        self._stream_plan = list(stream_plan or [])

    def invoke(self, _messages: Any) -> Any:
        if not self._invoke_plan:
            return AIMessage(content="Default valid answer.", response_metadata={"finish_reason": "stop"})
        step = self._invoke_plan.pop(0)
        if isinstance(step, Exception):
            raise step
        return step

    async def astream(self, _messages: Any) -> AsyncGenerator[Any, None]:
        if not self._stream_plan:
            yield AIMessageChunk(content="Hello ")
            yield AIMessageChunk(content="world.", response_metadata={"finish_reason": "stop"})
            return
        for item in self._stream_plan:
            if isinstance(item, Exception):
                raise item
            yield item


class _MockVectorService:
    def __init__(self, docs: list[Document] | None = None, fail_search: bool = False):
        self.session_id = str(uuid.uuid4())
        self.docs = docs if docs is not None else [
            Document(page_content="FastAPI handles PDF uploads and RAG queries cleanly.", metadata={"page": 0, "chunk_index": 0})
        ]
        self.fail_search = fail_search

    @property
    def is_ready(self) -> bool:
        return True

    def similarity_search(self, _query: str, k: int | None = None) -> list[Document]:
        if self.fail_search:
            raise RuntimeError("FAISS index corrupted")
        return self.docs[: (k or 4)]

    def similarity_search_with_score(self, query: str, k: int | None = None) -> list[tuple[Document, float]]:
        return [(d, 0.1) for d in self.similarity_search(query, k=k)]

    def get_all_documents(self) -> list[Document]:
        return self.docs

    def embed_query(self, _text: str) -> None:
        return None

    def embed_documents(self, _texts: list[str]) -> None:
        return None

    def profile_path(self) -> str:
        return "/tmp/nonexistent_profile.json"


def _parse_sse(raw_text: str) -> list[tuple[str, dict[str, Any]]]:
    events: list[tuple[str, dict[str, Any]]] = []
    for block in raw_text.strip().split("\n\n"):
        if not block.strip():
            continue
        ev = ""
        payload: dict[str, Any] = {}
        for line in block.splitlines():
            if line.startswith("event: "):
                ev = line[7:].strip()
            elif line.startswith("data: "):
                payload = json.loads(line[6:])
        events.append((ev, payload))
    return events


class TestLLMResponseValidationAndFailover(unittest.TestCase):
    def setUp(self) -> None:
        clear_model_cooldowns()
        self.openrouter = AIProvider("openrouter", "https://openrouter.ai/api/v1", "OPENROUTER_API_KEY", ["openai/gpt-oss-20b:free"])
        self.groq = AIProvider("groq", "https://api.groq.com/openai/v1", "GROQ_API_KEY", ["openai/gpt-oss-120b"])
        self.docs = [Document(page_content="Test document content about FastAPI.", metadata={"page": 0})]

    def tearDown(self) -> None:
        clear_model_cooldowns()

    def test_validate_llm_text_response_rejects_empty_and_null(self) -> None:
        with self.assertRaises(EmptyLLMResponseError):
            validate_llm_text_response(AIMessage(content="", response_metadata={"finish_reason": "length"}))
        with self.assertRaises(EmptyLLMResponseError):
            validate_llm_text_response(AIMessage(content="   \n\t  "))
        with self.assertRaises(EmptyLLMResponseError):
            validate_llm_text_response(AIMessage.model_construct(content=None, response_metadata={}))
        with self.assertRaises(EmptyLLMResponseError):
            validate_llm_text_response(None)

        text, fr = validate_llm_text_response(AIMessage(content="Valid answer.", response_metadata={"finish_reason": "stop"}))
        self.assertEqual(text, "Valid answer.")
        self.assertEqual(fr, "stop")

    def test_normal_successful_response(self) -> None:
        svc = LLMService()
        fake = _MockFakeChatLLM(invoke_plan=[AIMessage(content="Normal answer.", response_metadata={"finish_reason": "stop"})])
        with (
            patch.object(svc, "_llm_attempt_sequence", return_value=[(self.openrouter, "openai/gpt-oss-20b:free")]),
            patch.object(svc, "_build_llm", return_value=fake),
        ):
            ans, model_used, _ = svc.generate_answer("What is this?", self.docs)
        self.assertEqual(ans, "Normal answer.")
        self.assertEqual(model_used, "openai/gpt-oss-20b:free")

    def test_http_200_empty_and_null_content_retries_and_fails_over_to_groq(self) -> None:
        svc = LLMService()
        # OpenRouter returns empty "" then null None -> retries once -> fails over to Groq!
        openrouter_llm = _MockFakeChatLLM(
            invoke_plan=[
                AIMessage(content="", response_metadata={"finish_reason": "length"}),
                AIMessage.model_construct(content=None, response_metadata={}),
            ]
        )
        groq_llm = _MockFakeChatLLM(
            invoke_plan=[AIMessage(content="Groq fallback answer.", response_metadata={"finish_reason": "stop"})]
        )
        with (
            patch.object(
                svc,
                "_llm_attempt_sequence",
                return_value=[
                    (self.openrouter, "openai/gpt-oss-20b:free"),
                    (self.groq, "openai/gpt-oss-120b"),
                ],
            ),
            patch.object(svc, "_build_llm", side_effect=[openrouter_llm, openrouter_llm, groq_llm]),
        ):
            ans, model_used, _ = svc.generate_answer("Question?", self.docs)
        self.assertEqual(ans, "Groq fallback answer.")
        self.assertEqual(model_used, "openai/gpt-oss-120b")

    def test_timeout_rate_limit_and_both_providers_failing(self) -> None:
        svc = LLMService()
        timeout_llm = _MockFakeChatLLM(invoke_plan=[TimeoutError("Request timed out")])
        rate_limit_llm = _MockFakeChatLLM(invoke_plan=[RuntimeError("429 Rate limit exceeded")])
        groq_fail_llm = _MockFakeChatLLM(invoke_plan=[RuntimeError("Groq 503 unavailable")])

        with (
            patch.object(svc.settings, "llm_max_backoff_retries", 0),
            patch.object(
                svc,
                "_llm_attempt_sequence",
                return_value=[
                    (self.openrouter, "openai/gpt-oss-20b:free"),
                    (self.openrouter, "openrouter/free"),
                    (self.groq, "openai/gpt-oss-120b"),
                ],
            ),
            patch.object(svc, "_build_llm", side_effect=[rate_limit_llm, timeout_llm, groq_fail_llm]),
        ):
            with self.assertRaises(RuntimeError) as ctx:
                svc.generate_answer("Question?", self.docs)
        self.assertIn("Unable to generate a response", str(ctx.exception))

    def test_stream_multiple_chunks_and_empty_stream_failover(self) -> None:
        svc = LLMService()
        empty_stream_llm = _MockFakeChatLLM(
            stream_plan=[
                AIMessageChunk(content=""),
                AIMessageChunk.model_construct(content=None, response_metadata={}),
            ]
        )
        good_stream_llm = _MockFakeChatLLM(
            stream_plan=[
                AIMessageChunk(content="Chunk 1 "),
                AIMessageChunk(content="Chunk 2", response_metadata={"finish_reason": "stop"}),
            ]
        )

        async def _collect() -> list[dict[str, Any]]:
            out: list[dict[str, Any]] = []
            with (
                patch.object(
                    svc,
                    "_llm_attempt_sequence",
                    return_value=[
                        (self.openrouter, "openai/gpt-oss-20b:free"),
                        (self.groq, "openai/gpt-oss-120b"),
                    ],
                ),
                patch.object(svc, "_build_llm", side_effect=[empty_stream_llm, empty_stream_llm, good_stream_llm]),
            ):
                async for ev in svc.stream_answer_with_failover("Q?", self.docs):
                    out.append(ev)
            return out

        events = asyncio.run(_collect())
        tokens = "".join(e["content"] for e in events if e["type"] == "token")
        self.assertEqual(tokens, "Chunk 1 Chunk 2")
        self.assertEqual(events[-1]["type"], "complete")
        self.assertEqual(events[-1]["model_used"], "openai/gpt-oss-120b")

    def test_stream_interrupted_halfway_raises_stream_interrupted(self) -> None:
        svc = LLMService()
        broken_stream_llm = _MockFakeChatLLM(
            stream_plan=[
                AIMessageChunk(content="Partial answer "),
                ConnectionError("TCP reset mid-stream"),
            ]
        )

        async def _run() -> None:
            with (
                patch.object(svc, "_llm_attempt_sequence", return_value=[(self.openrouter, "openai/gpt-oss-20b:free")]),
                patch.object(svc, "_build_llm", return_value=broken_stream_llm),
            ):
                async for _ in svc.stream_answer_with_failover("Q?", self.docs):
                    pass

        with self.assertRaises(StreamInterruptedError) as ctx:
            asyncio.run(_run())
        self.assertTrue(ctx.exception.partial_received)

    def test_empty_final_streaming_response_never_emits_done_in_route(self) -> None:
        svc = LLMService()
        empty_llm = _MockFakeChatLLM(stream_plan=[AIMessageChunk(content="   ")])
        vec = _MockVectorService()

        async def _collect_sse() -> list[tuple[str, dict[str, Any]]]:
            raw_blocks: list[str] = []
            with (
                patch.object(svc, "_llm_attempt_sequence", return_value=[(self.openrouter, "openai/gpt-oss-20b:free")]),
                patch.object(svc, "_build_llm", return_value=empty_llm),
            ):
                async for raw in _stream_pipeline("Q?", None, True, vec, svc):  # type: ignore[arg-type]
                    raw_blocks.append(raw)
            return _parse_sse("".join(raw_blocks))

        events = asyncio.run(_collect_sse())
        names = [name for name, _ in events]
        self.assertNotIn("done", names)
        self.assertIn("error", names)

    def test_api_ask_zero_retrieval_and_context_exception(self) -> None:
        sid = str(uuid.uuid4())
        reg = SessionVectorRegistry(4)
        # 1. Zero retrieval chunks
        reg._stores[sid] = _MockVectorService(docs=[])  # type: ignore[assignment]
        llm = LLMService()
        fake = _MockFakeChatLLM(invoke_plan=[AIMessage(content="I cannot find this information in the document.")])
        set_upload_services(PDFProcessor(), reg)
        set_llm_service(llm)

        client = TestClient(app)
        with (
            patch.object(llm, "_llm_attempt_sequence", return_value=[(self.openrouter, "openai/gpt-oss-20b:free")]),
            patch.object(llm, "_build_llm", return_value=fake),
        ):
            r_empty_ret = client.post("/ask", json={"question": "Anything?"}, headers={"X-Chat-Session-Id": sid})
        self.assertEqual(r_empty_ret.status_code, 200)
        self.assertTrue(r_empty_ret.json()["answer"].strip())

        # 2. Context/retrieval exception must return HTTP 500 error, never HTTP 200 blank answer
        reg._stores[sid] = _MockVectorService(fail_search=True)  # type: ignore[assignment]
        r_err = client.post("/ask", json={"question": "Anything?"}, headers={"X-Chat-Session-Id": sid})
        self.assertEqual(r_err.status_code, 500)
        self.assertIn("detail", r_err.json())

        # 3. Empty answer returned on HTTP 200 from provider -> HTTP 500/502 error, never blank 200
        reg._stores[sid] = _MockVectorService()  # type: ignore[assignment]
        always_empty = _MockFakeChatLLM(invoke_plan=[AIMessage(content=""), AIMessage(content="  ")])
        with (
            patch.object(llm, "_llm_attempt_sequence", return_value=[(self.openrouter, "openai/gpt-oss-20b:free")]),
            patch.object(llm, "_build_llm", return_value=always_empty),
        ):
            r_blank = client.post("/ask", json={"question": "Anything?"}, headers={"X-Chat-Session-Id": sid})
        self.assertGreaterEqual(r_blank.status_code, 500)

    def test_intelligent_stream_empty_and_interrupted_handling(self) -> None:
        from langchain_core.messages import HumanMessage

        svc = LLMService()
        empty_llm = _MockFakeChatLLM(stream_plan=[AIMessageChunk(content="  ")])
        good_llm = _MockFakeChatLLM(stream_plan=[AIMessageChunk(content="Intelligent fallback stream.")])

        async def _collect() -> list[dict[str, Any]]:
            out: list[dict[str, Any]] = []
            with (
                patch.object(
                    svc,
                    "_intelligent_attempt_sequence",
                    return_value=[
                        (self.openrouter, "openai/gpt-oss-20b:free"),
                        (self.groq, "openai/gpt-oss-120b"),
                    ],
                ),
                patch.object(svc, "_build_custom_llm", side_effect=[empty_llm, empty_llm, good_llm]),
            ):
                async for ev in svc.stream_messages_with_failover([HumanMessage(content="Hi")]):
                    out.append(ev)
            return out

        events = asyncio.run(_collect())
        self.assertEqual("".join(e["content"] for e in events if e["type"] == "token"), "Intelligent fallback stream.")
        self.assertEqual(events[-1]["type"], "complete")
        self.assertEqual(events[-1]["provider"], "groq")

        # Mid-stream interruption in Intelligent RAG raises StreamInterruptedError
        broken = _MockFakeChatLLM(stream_plan=[AIMessageChunk(content="Part 1 "), TimeoutError("Socket drop")])

        async def _broken() -> None:
            with (
                patch.object(svc, "_intelligent_attempt_sequence", return_value=[(self.openrouter, "openai/gpt-oss-20b:free")]),
                patch.object(svc, "_build_custom_llm", return_value=broken),
            ):
                async for _ in svc.stream_messages_with_failover([HumanMessage(content="Hi")]):
                    pass

        with self.assertRaises(StreamInterruptedError):
            asyncio.run(_broken())


class TestModelAvailabilityAndCooldownFailover(unittest.TestCase):
    def setUp(self) -> None:
        clear_model_cooldowns()

    def tearDown(self) -> None:
        clear_model_cooldowns()

    def test_configured_openrouter_models_exclude_retired_404_slugs(self) -> None:
        models = AI_PROVIDERS["openrouter"].models
        self.assertIn("openrouter/free", models)
        for retired in (
            "openai/gpt-oss-20b:free",
            "nvidia/nemotron-3-nano-30b-a3b:free",
            "nvidia/nemotron-3-super-120b-a12b:free",
        ):
            self.assertNotIn(retired, models)

    def test_404_model_unavailable_no_blind_retry_and_cooldown_skips(self) -> None:
        from langchain_core.messages import HumanMessage

        svc = LLMService()
        svc.model = "openrouter/broken:free"
        p_or = AIProvider(
            "openrouter",
            "https://openrouter.ai/api/v1",
            "OPENROUTER_API_KEY",
            ["openrouter/broken:free", "openrouter/free"],
        )
        seen_builds: list[tuple[str, bool]] = []

        def fake_build(provider: AIProvider, model_id: str, **kwargs: Any) -> _MockFakeChatLLM:
            seen_builds.append((model_id, bool(kwargs.get("json_mode"))))
            if model_id == "openrouter/broken:free":
                return _MockFakeChatLLM(
                    invoke_plan=[
                        RuntimeError(
                            "Error code: 404 - This model is unavailable for free. "
                            "The paid version is available now"
                        )
                    ]
                )
            return _MockFakeChatLLM(
                invoke_plan=[AIMessage(content='{"ok": true}', response_metadata={"finish_reason": "stop"})]
            )

        fake_providers = {"openrouter": p_or}
        with (
            patch.dict("app.services.llm_service.AI_PROVIDERS", fake_providers, clear=True),
            patch("app.services.llm_service.PROVIDER_PRIORITY", ["openrouter"]),
            patch("app.services.llm_service.provider_has_credentials", return_value=True),
            patch.object(svc, "_build_custom_llm", side_effect=fake_build),
            self.assertLogs("app.services.llm_service", level="WARNING") as logs,
        ):
            res = svc.invoke_messages_with_failover(
                [HumanMessage(content="Plan JSON")],
                preferred_model="openrouter/broken:free",
                json_mode=True,
                request_id="req-404",
            )
            # Subsequent attempt sequence skips cooled-down 404 model automatically
            next_seq = [m for _, m in svc._llm_attempt_sequence("openrouter/broken:free")]

        # 404 model called ONCE with json_mode=True, NOT blindly retried with json_mode=False
        self.assertEqual(
            seen_builds,
            [("openrouter/broken:free", True), ("openrouter/free", True)],
        )
        self.assertEqual(res.model_used, "openrouter/free")
        self.assertEqual(res.requested_model, "openrouter/broken:free")
        self.assertTrue(res.fallback_used)
        self.assertIn("model_unavailable", res.fallback_reason or "")
        self.assertTrue(any("llm_fallback_switched" in line for line in logs.output))
        self.assertEqual(next_seq, ["openrouter/free"])

    def test_400_unsupported_response_format_retries_same_model_without_json_mode(self) -> None:
        from langchain_core.messages import HumanMessage

        svc = LLMService()
        p_or = AIProvider("openrouter", "https://openrouter.ai/api/v1", "OPENROUTER_API_KEY", ["openrouter/free"])
        seen_builds: list[tuple[str, bool]] = []

        class _BadRequest400(RuntimeError):
            status_code = 400

        def fake_build(provider: AIProvider, model_id: str, **kwargs: Any) -> _MockFakeChatLLM:
            jm = bool(kwargs.get("json_mode"))
            seen_builds.append((model_id, jm))
            if jm:
                return _MockFakeChatLLM(invoke_plan=[_BadRequest400("response_format json_object not supported")])
            return _MockFakeChatLLM(invoke_plan=[AIMessage(content='{"ok": true}')])

        with (
            patch.object(svc, "_intelligent_attempt_sequence", return_value=[(p_or, "openrouter/free")]),
            patch.object(svc, "_build_custom_llm", side_effect=fake_build),
        ):
            res = svc.invoke_messages_with_failover(
                [HumanMessage(content="JSON")],
                preferred_model="openrouter/free",
                json_mode=True,
            )

        self.assertEqual(seen_builds, [("openrouter/free", True), ("openrouter/free", False)])
        self.assertFalse(res.fallback_used)
        self.assertEqual(res.model_used, "openrouter/free")

    def test_429_and_503_failover_recorded_in_existing_and_orchestrator(self) -> None:
        svc = LLMService()
        p_or = AIProvider(
            "openrouter",
            "https://openrouter.ai/api/v1",
            "OPENROUTER_API_KEY",
            ["openrouter/rate-limited:free", "openrouter/free"],
        )
        p_groq = AIProvider("groq", "https://api.groq.com/openai/v1", "GROQ_API_KEY", ["openai/gpt-oss-120b"])

        # Existing RAG: 429 on first model -> 503 on second -> Groq answers and logs llm_fallback_switched
        with (
            patch.object(
                svc,
                "_llm_attempt_sequence",
                return_value=[
                    (p_or, "openrouter/rate-limited:free"),
                    (p_or, "openrouter/free"),
                    (p_groq, "openai/gpt-oss-120b"),
                ],
            ),
            patch.object(
                svc,
                "_build_llm",
                side_effect=[
                    _MockFakeChatLLM(invoke_plan=[RuntimeError("Error code: 429 rate limit exceeded")]),
                    _MockFakeChatLLM(invoke_plan=[RuntimeError("Error code: 503 service unavailable")]),
                    _MockFakeChatLLM(invoke_plan=[AIMessage(content="Recovered answer via Groq.")]),
                ],
            ),
            self.assertLogs("app.services.llm_service", level="WARNING") as logs,
        ):
            ans, model_used, _ = svc.generate_answer(
                "What happened?",
                [Document(page_content="Doc text", metadata={"page": 0})],
                model="openrouter/rate-limited:free",
            )
        self.assertEqual(ans, "Recovered answer via Groq.")
        self.assertEqual(model_used, "openai/gpt-oss-120b")
        self.assertTrue(
            any("llm_fallback_switched" in line and "rate_limit" in line and "server_unavailable" in line for line in logs.output)
        )


if __name__ == "__main__":
    unittest.main()
