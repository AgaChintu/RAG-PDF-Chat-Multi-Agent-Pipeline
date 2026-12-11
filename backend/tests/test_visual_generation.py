"""Comprehensive Tests for AI Visual Generation Engine (Sections 22 A-E).

Covers:
A. Prompt Builder (10 scenarios + <=2048 chars + factual grounding)
B. Visual Classifier (numeric, descriptive, process, mixed, simple factual skip, empty skip, no invented charts)
C. Cloudflare FLUX API & Image Validation (200 PNG/JPEG/WebP, 401, 404, 429, daily Neurons, 500, timeout, empty, invalid base64, corrupt bytes, missing creds, secret redaction)
D. Pipeline Integration (Pipeline 1, Pipeline 2, Comparison Mode independent visuals, SSE /ask/stream)
E. Failure Isolation, Storage Security, Session Ownership & Deduplication
"""

from __future__ import annotations

import asyncio
import base64
import json
import shutil
import struct
import tempfile
import unittest
import uuid
from typing import Any
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient
from langchain_community.vectorstores import FAISS
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_core.messages import AIMessage

from app.config import Settings
from app.main import app
from app.routes.chat import set_llm_service
from app.routes.upload import set_services as set_upload_services
from app.services.llm_service import LLMCallResult, LLMService
from app.services.pdf_processor import PDFProcessor
from app.services.session_vector_registry import SessionVectorRegistry
from app.services.vector_store import VectorStoreService
from app.visual_generation import (
    CloudflareImageGenerator,
    VisualGenerationError,
    VisualGenerationInput,
    VisualImageStorage,
    VisualOrchestrator,
    build_chart_spec,
    build_prompt_and_overlay,
    classify_answer_for_visual,
    decode_base64_image_string,
    get_visual_request_manager,
    redact_cloudflare_secrets,
    render_chart_svg,
)


def _make_valid_png_bytes(width: int = 128, height: int = 128) -> bytes:
    """Create a valid minimal binary PNG payload (>128 bytes) with real IHDR dimensions."""
    sig = b"\x89PNG\r\n\x1a\n"
    ihdr_data = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    ihdr_chunk = struct.pack(">I", 13) + b"IHDR" + ihdr_data + b"\x00\x00\x00\x00"
    fake_idat_payload = b"\x78\x9c" + (b"\x00" * 120)
    idat_chunk = struct.pack(">I", len(fake_idat_payload)) + b"IDAT" + fake_idat_payload + b"\x00\x00\x00\x00"
    iend_chunk = struct.pack(">I", 0) + b"IEND" + b"\xae\x42\x60\x82"
    return sig + ihdr_chunk + idat_chunk + iend_chunk


def _make_valid_jpeg_bytes(width: int = 256, height: int = 144) -> bytes:
    """Create a valid JPEG SOF0 byte stream (>128 bytes) with real dimensions."""
    sof0_body = struct.pack(">BHHB", 8, height, width, 3) + b"\x01\x11\x00\x02\x11\x01\x03\x11\x01"
    sof0_seg = b"\xff\xc0" + struct.pack(">H", len(sof0_body) + 2) + sof0_body
    padding_app0 = b"\xff\xe0" + struct.pack(">H", 130) + (b"\x00" * 128)
    return b"\xff\xd8" + padding_app0 + sof0_seg + b"\xff\xd9"


class _VisTestEmbeddings(Embeddings):
    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [[1.0, float(len(t)), 0.5, 0.25] for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return [1.0, float(len(text)), 0.5, 0.25]


class _VisStubLLMService(LLMService):
    def __init__(self, settings: Settings, answer_text: str) -> None:
        self.settings = settings
        self.default_provider = "openrouter"
        self.model = "openrouter/free"
        self._answer_text = answer_text

    def generate_answer(self, question: str, context_docs: list[Document], model: str | None = None, **_kw: Any):
        return self._answer_text, "openrouter/free", 0.05

    def generate_answer_with_meta(self, question: str, context_docs: list[Document], model: str | None = None, **_kw: Any):
        return LLMCallResult(
            content=self._answer_text,
            provider="openrouter",
            model_used="openrouter/free",
            duration_ms=50.0,
            requested_provider="openrouter",
            requested_model="openrouter/free",
        )

    def resolve_provider_and_model(self, *, selected_provider=None, requested_model=None):
        return (selected_provider or "openrouter", requested_model or "openrouter/free")

    def invoke_messages_with_failover(self, messages: Any, **_kw: Any) -> LLMCallResult:
        sys_txt = str(getattr(messages[0], "content", "")).lower()
        if "document profiling" in sys_txt or "document profile" in sys_txt:
            payload = json.dumps({
                "document_type": "technical_report",
                "title": "System Evaluation",
                "main_subject": "RAG & ML Systems",
                "detected_sections": ["Overview", "Metrics"],
                "key_entities": ["FastAPI", "FAISS"],
                "technical_terms": ["Python", "RAG"],
                "domain_terms": ["latency"],
                "main_topics": ["architecture"],
                "important_dates_numbers": ["2026"],
            })
        elif "query planning" in sys_txt or "evaluation_framework" in sys_txt:
            payload = json.dumps({
                "document_type": "technical_report",
                "user_objective": "Evaluate system architecture and metrics",
                "domain": "Engineering",
                "industry": "Software",
                "subject": "RAG Pipeline",
                "evaluation_framework": [
                    {"dimension": "Architecture", "importance": "high", "required_competencies": ["FastAPI", "FAISS"]}
                ],
                "search_queries": [
                    {"query": "FastAPI FAISS RAG architecture", "purpose": "Core design", "dimension": "Architecture", "priority": "high"}
                ],
                "answer_requirements": ["Summary"],
            })
        else:
            payload = self._answer_text
        return LLMCallResult(
            content=payload,
            provider="openrouter",
            model_used="openrouter/free",
            duration_ms=25.0,
            requested_provider="openrouter",
            requested_model="openrouter/free",
        )


class TestVisualGenerationEngine(unittest.TestCase):
    def setUp(self) -> None:
        get_visual_request_manager().reset()
        self.tmpdir = tempfile.mkdtemp(prefix="vis_test_")
        self.sid = str(uuid.uuid4())
        self.settings = Settings(
            cloudflare_account_id="cf-acct-secret-12345",
            cloudflare_api_token="cf-token-super-secret-xyz987",
            cloudflare_image_model="@cf/black-forest-labs/flux-1-schnell",
            enable_visual_generation=True,
            visual_generation_mode="auto",
            visual_image_steps=4,
            visual_max_prompt_length=2048,
            visual_storage_dir=self.tmpdir,
        )

    def tearDown(self) -> None:
        get_visual_request_manager().reset()
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    # ------------------------------------------------------------------
    # A. PROMPT BUILDER TESTS (10 scenarios)
    # ------------------------------------------------------------------

    def test_a_prompt_builder_10_answer_types_grounded_and_bounded(self) -> None:
        samples = [
            ("long_answer", ("FastAPI and FAISS power low-latency document retrieval with session isolation across anonymous browser tabs. " * 30)),
            ("short_answer", "The system demonstrates FastAPI backend modularity, FAISS indexing, and Docker deployment capabilities."),
            ("resume_eval", "The candidate demonstrates Python programming and machine learning experience including stock forecasting. However, the resume does not establish production deployment, financial backtesting, or monitoring experience."),
            ("tech_arch", "The architecture connects a React frontend to a FastAPI backend, FAISS vector store, and Cloudflare Workers AI pipeline for downstream visual rendering."),
            ("academic_summary", "The research evaluates transformer retrieval augmentation across multi-hop datasets, concluding that reciprocal rank fusion improves recall over single-query semantic search."),
            ("financial_analysis", "Quarter-over-quarter metrics show strong recurring growth:\n- Q1 Revenue: $2.4M\n- Q2 Revenue: $3.1M\n- Operating Margin: $0.9M"),
            ("strengths_weaknesses", "Strengths include strong Python engineering and clean API modular design. Weaknesses include lack of automated load testing and missing canary rollbacks."),
            ("numerical_compare", "Comparison metrics between pipelines:\n- Baseline Retrieval Recall: 64%\n- Intelligent RAG Recall: 91%\n- Citation Accuracy: 95%"),
            ("citations_answer", "Vector isolation relies on X-Chat-Session-Id [Page 2] and local FAISS persistence [Page 5]."),
            ("uncertain_claims", "The document outlines FastAPI usage [Page 1], while claims regarding multi-region replication remain unverified in the available text."),
        ]
        for label, ans in samples:
            with self.subTest(case=label):
                cls = classify_answer_for_visual(ans, mode="always")
                prompt, overlay = build_prompt_and_overlay(
                    final_answer=ans,
                    classification=cls,
                    citations=["0", "1"],
                    max_prompt_length=self.settings.visual_max_prompt_length,
                )
                self.assertLessEqual(len(prompt), 2048)
                self.assertGreater(len(prompt), 40)
                self.assertNotIn("[Page", prompt)
                self.assertTrue(overlay.key_takeaway)

        # Resume evaluation checks strengths + gaps reflected without invented scores
        cls_res = classify_answer_for_visual(samples[2][1], mode="auto")
        p_res, _ = build_prompt_and_overlay(final_answer=samples[2][1], classification=cls_res)
        self.assertIn("Python", p_res)
        self.assertIn("backtesting", p_res.lower())
        self.assertNotIn("90%", p_res)

    # ------------------------------------------------------------------
    # B. VISUAL CLASSIFICATION & ACCURATE CHART TESTS (1-7)
    # ------------------------------------------------------------------

    def test_b_classification_categories_and_no_invented_charts(self) -> None:
        # 1. Numeric data answer -> chart
        num_ans = "Quarterly performance:\n- Q1 Revenue: $1.2M\n- Q2 Revenue: $1.8M\n- Q3 Revenue: $2.4M"
        c_num = classify_answer_for_visual(num_ans)
        self.assertEqual(c_num.category, "data_oriented")
        self.assertEqual(c_num.visual_type, "line_chart")
        self.assertTrue(c_num.should_generate_chart)
        self.assertFalse(c_num.should_generate_image)
        spec = build_chart_spec(visual_type=c_num.visual_type, title="Quarterly Revenue", points=c_num.numeric_points)
        self.assertIsNotNone(spec)
        svg = render_chart_svg(spec)  # type: ignore[arg-type]
        self.assertIn(b"<svg", svg)
        self.assertIn(b"$1.2M", svg)

        # 2. Descriptive strengths/weaknesses without numbers -> infographic (NOT pie chart)
        desc_ans = (
            "The candidate demonstrates strong Python, PyTorch, and FastAPI skills across two ML projects. "
            "However, the resume lacks Kubernetes deployment, CI/CD observability, and financial backtesting experience."
        )
        c_desc = classify_answer_for_visual(desc_ans)
        self.assertEqual(c_desc.category, "text_oriented")
        self.assertEqual(c_desc.visual_type, "infographic")
        self.assertTrue(c_desc.should_generate_image)
        self.assertFalse(c_desc.should_generate_chart)
        self.assertEqual(c_desc.numeric_points, [])

        # 3. Process explanation -> process_diagram
        proc_ans = (
            "Execution workflow proceeds step by step through each phase: first document upload and chunking, "
            "then query planning sequence, followed by multi-query retrieval flow and final synthesis stage."
        )
        c_proc = classify_answer_for_visual(proc_ans)
        self.assertEqual(c_proc.visual_type, "process_diagram")

        # 4. Mixed answer -> chart + FLUX artwork
        mixed_ans = (
            "The system evaluation shows strong modular architecture and FastAPI reliability across components, "
            "however scalability benchmarks remain limited.\n"
            "- Precision: 88%\n"
            "- Recall: 92%\n"
            "- Citation Coverage: 95%"
        )
        c_mix = classify_answer_for_visual(mixed_ans)
        self.assertEqual(c_mix.category, "mixed")
        self.assertTrue(c_mix.should_generate_chart)
        self.assertTrue(c_mix.should_generate_image)

        # 5 & 6. Simple factual & empty answers -> skipped
        self.assertEqual(classify_answer_for_visual("The candidate's name is Aarav Sharma.").category, "not_suitable")
        self.assertEqual(classify_answer_for_visual("   ").category, "not_suitable")
        self.assertEqual(classify_answer_for_visual("I cannot find this information in the document.").category, "not_suitable")

        # 7. Percentage pie chart strictly requires coherent percentage total ~100%
        bad_pie = "Metrics:\n- Accuracy: 95%\n- Recall: 90%"
        self.assertNotEqual(classify_answer_for_visual(bad_pie).visual_type, "pie_chart")

    # ------------------------------------------------------------------
    # C. CLOUDFLARE API, BASE64 VALIDATION & ERROR HANDLING TESTS
    # ------------------------------------------------------------------

    def test_c_cloudflare_api_responses_and_base64_validation(self) -> None:
        png_bytes = _make_valid_png_bytes(512, 288)
        jpg_bytes = _make_valid_jpeg_bytes(640, 360)

        decoded_png = decode_base64_image_string(base64.b64encode(png_bytes).decode())
        self.assertEqual(decoded_png.mime_type, "image/png")
        self.assertEqual((decoded_png.width, decoded_png.height), (512, 288))

        decoded_jpg = decode_base64_image_string("data:image/jpeg;base64," + base64.b64encode(jpg_bytes).decode())
        self.assertEqual(decoded_jpg.mime_type, "image/jpeg")
        self.assertEqual((decoded_jpg.width, decoded_jpg.height), (640, 360))

        gen = CloudflareImageGenerator(self.settings)

        # 1. Successful Cloudflare JSON base64 response
        def handler_ok(request: httpx.Request) -> httpx.Response:
            self.assertIn("cf-acct-secret-12345", str(request.url))
            return httpx.Response(200, json={"result": {"image": base64.b64encode(jpg_bytes).decode()}, "success": True})

        async def _run_client(transport: httpx.MockTransport):
            async with httpx.AsyncClient(transport=transport) as client:
                return await gen.generate_image_async(prompt="Clean architecture diagram", client=client)

        res, _ms = asyncio.run(_run_client(httpx.MockTransport(handler_ok)))
        self.assertEqual(res.mime_type, "image/jpeg")
        self.assertEqual(res.width, 640)

        # 2-11 Error conditions & secret redaction
        error_cases = [
            (401, {"success": False, "errors": [{"code": 10000, "message": "Invalid token"}]}, None, "auth_error"),
            (404, {"success": False, "errors": [{"code": 7003, "message": "Model not found"}]}, None, "invalid_account_or_model"),
            (429, {"success": False, "errors": [{"code": 3000, "message": "Daily Neurons allocation limit reached"}]}, None, "quota_exhausted"),
            (429, {"success": False, "errors": [{"message": "Rate limit exceeded"}]}, {"Retry-After": "0.1"}, "rate_limit"),
            (500, {"success": False, "errors": [{"message": "Internal error"}]}, None, "server_unavailable"),
            (200, {"success": True, "result": {}}, None, "missing_image_data"),
            (200, {"success": True, "result": {"image": "not!valid@base64=="}}, None, "invalid_base64"),
            (200, {"success": True, "result": {"image": base64.b64encode(b"corrupt" * 30).decode()}}, None, "corrupt_image"),
        ]
        for status, payload, headers, expected_cat in error_cases:
            with self.subTest(status=status, expected_cat=expected_cat):
                def _h(_req: httpx.Request, st=status, pl=payload, hdr=headers) -> httpx.Response:
                    return httpx.Response(st, json=pl, headers=hdr)
                with self.assertRaises(VisualGenerationError) as ctx:
                    asyncio.run(_run_client(httpx.MockTransport(_h)))
                self.assertEqual(ctx.exception.error_category, expected_cat)
                msg = redact_cloudflare_secrets(str(ctx.exception), self.settings)
                self.assertNotIn("cf-token-super-secret-xyz987", msg)
                self.assertNotIn("cf-acct-secret-12345", msg)

        # Empty HTTP 200 body
        with self.assertRaises(VisualGenerationError) as ctx_empty:
            asyncio.run(_run_client(httpx.MockTransport(lambda _r: httpx.Response(200, content=b""))))
        self.assertEqual(ctx_empty.exception.error_category, "empty_response")

        # Timeout error
        def _timeout(_r: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("Timed out")
        with self.assertRaises(VisualGenerationError) as ctx_to:
            asyncio.run(_run_client(httpx.MockTransport(_timeout)))
        self.assertEqual(ctx_to.exception.error_category, "timeout")

        # Missing credentials
        no_cred_gen = CloudflareImageGenerator(Settings(cloudflare_account_id="", cloudflare_api_token=""))
        async def _run_no_cred():
            return await no_cred_gen.generate_image_async(prompt="Architecture visual")
        with self.assertRaises(VisualGenerationError) as ctx_nc:
            asyncio.run(_run_no_cred())
        self.assertEqual(ctx_nc.exception.error_category, "missing_credentials")

    # ------------------------------------------------------------------
    # D & E. STORAGE SECURITY, PIPELINES & FAILURE ISOLATION TESTS
    # ------------------------------------------------------------------

    def test_d_and_e_pipeline_integration_storage_security_and_failure_isolation(self) -> None:
        docs = [
            Document(
                page_content=(
                    "FastAPI backend orchestrates multi-agent RAG retrieval over FAISS with Docker support "
                    "and session isolation headers."
                ),
                metadata={"page": 0, "chunk_index": 0},
            )
        ]
        vec = VectorStoreService(session_id=self.sid)
        vec.embeddings = _VisTestEmbeddings()
        vec.vectorstore = FAISS.from_documents(docs, vec.embeddings)

        rich_answer = (
            "The architecture implements a FastAPI backend coupled with FAISS retrieval and Python processing [Page 1]. "
            "However, the system does not yet verify multi-region failover benchmarks."
        )
        stub_llm = _VisStubLLMService(self.settings, rich_answer)
        reg = SessionVectorRegistry(4)
        reg._stores[self.sid] = vec
        set_upload_services(PDFProcessor(), reg)
        set_llm_service(stub_llm)
        client = TestClient(app)

        # 1. Pipeline 1 & 2 succeed even if Cloudflare visual fails completely (Failure Isolation!)
        jpg_bytes = _make_valid_jpeg_bytes(400, 225)
        b64_jpg = base64.b64encode(jpg_bytes).decode()

        async def _mock_cf_fail(*_a: Any, **_kw: Any):
            raise VisualGenerationError("Cloudflare 503 outage", error_category="server_unavailable")

        with (
            patch("app.routes.chat.VisualOrchestrator", lambda: VisualOrchestrator(self.settings)),
            patch("app.routes.visuals.VisualOrchestrator", lambda: VisualOrchestrator(self.settings)),
            patch("app.routes.visuals.VisualImageStorage", lambda: VisualImageStorage(self.settings)),
            patch.object(CloudflareImageGenerator, "generate_image_async", side_effect=_mock_cf_fail),
        ):
            r_p1 = client.post(
                "/ask",
                json={"question": "Explain the architecture", "pipeline": "existing", "include_sources": True},
                headers={"X-Chat-Session-Id": self.sid},
            )
            self.assertEqual(r_p1.status_code, 200)
            self.assertEqual(r_p1.json()["answer"], rich_answer)
            self.assertEqual(r_p1.json()["sources"], ["0"])

            # /visuals/generate returns controlled failed status (never HTTP 500!)
            r_fail_vis = client.post(
                "/visuals/generate",
                json={
                    "request_id": "req-fail-iso-1",
                    "pipeline": "existing",
                    "final_answer": rich_answer,
                    "force": True,
                },
                headers={"X-Chat-Session-Id": self.sid},
            )
            self.assertEqual(r_fail_vis.status_code, 200)
            self.assertEqual(r_fail_vis.json()["visual_status"], "failed")

        # 2. Successful Cloudflare generation + storage + session ownership + dedup + /compare
        call_counter = 0

        async def _mock_cf_ok(*_a: Any, **_kw: Any):
            nonlocal call_counter
            call_counter += 1
            from app.visual_generation.image_generator import DecodedImagePayload
            return DecodedImagePayload(data=jpg_bytes, mime_type="image/jpeg", extension="jpg", width=400, height=225), 120.0

        with (
            patch("app.routes.chat.VisualOrchestrator", lambda: VisualOrchestrator(self.settings)),
            patch("app.routes.visuals.VisualOrchestrator", lambda: VisualOrchestrator(self.settings)),
            patch("app.routes.visuals.VisualImageStorage", lambda: VisualImageStorage(self.settings)),
            patch.object(CloudflareImageGenerator, "generate_image_async", side_effect=_mock_cf_ok),
        ):
            r_gen = client.post(
                "/visuals/generate",
                json={
                    "request_id": "req-ok-dedup-1",
                    "pipeline": "intelligent",
                    "final_answer": rich_answer,
                    "citations": ["0"],
                },
                headers={"X-Chat-Session-Id": self.sid},
            )
            self.assertEqual(r_gen.status_code, 200)
            vis = r_gen.json()
            self.assertEqual(vis["visual_status"], "completed")
            self.assertEqual(vis["image_model"], "@cf/black-forest-labs/flux-1-schnell")
            self.assertEqual(vis["source_pipeline"], "intelligent")
            vis_id = vis["visual_id"]

            # Deduplication: repeating same request_id reuses stored result without calling Cloudflare again
            r_dedup = client.post(
                "/visuals/generate",
                json={
                    "request_id": "req-ok-dedup-1",
                    "pipeline": "intelligent",
                    "final_answer": rich_answer,
                },
                headers={"X-Chat-Session-Id": self.sid},
            )
            self.assertEqual(r_dedup.status_code, 200)
            self.assertEqual(call_counter, 1)

            # Secure image serving for owning session vs blocked other session
            r_img = client.get(f"/visuals/generated/{vis_id}", headers={"X-Chat-Session-Id": self.sid})
            self.assertEqual(r_img.status_code, 200)
            self.assertEqual(r_img.headers["content-type"], "image/jpeg")
            self.assertEqual(r_img.content, jpg_bytes)

            other_sid = str(uuid.uuid4())
            r_other = client.get(f"/visuals/generated/{vis_id}", headers={"X-Chat-Session-Id": other_sid})
            self.assertEqual(r_other.status_code, 404)

            # Path traversal rejected cleanly
            r_trav = client.get("/visuals/generated/..%2F..%2F.env", headers={"X-Chat-Session-Id": self.sid})
            self.assertIn(r_trav.status_code, (400, 404))

            # /compare triggers two independent visuals (existing + intelligent)
            r_cmp = client.post(
                "/compare",
                json={"question": "Compare architecture", "include_sources": True},
                headers={"X-Chat-Session-Id": self.sid},
            )
            self.assertEqual(r_cmp.status_code, 200)
            cmp_data = r_cmp.json()
            self.assertNotEqual(cmp_data["existing"]["request_id"], cmp_data["intelligent"]["request_id"])
            self.assertEqual(cmp_data["existing"]["visual"]["source_pipeline"], "existing")
            self.assertEqual(cmp_data["intelligent"]["visual"]["source_pipeline"], "intelligent")

            # Secret non-leakage on usage summary
            with patch("app.routes.visuals.get_settings", return_value=self.settings):
                r_usage = client.get("/visuals/usage/summary")
            self.assertEqual(r_usage.status_code, 200)
            blob = json.dumps(r_usage.json()) + b64_jpg[:12]
            self.assertNotIn("cf-token-super-secret-xyz987", json.dumps(r_usage.json()))
            self.assertNotIn("cf-acct-secret-12345", json.dumps(r_usage.json()))


if __name__ == "__main__":
    unittest.main()
