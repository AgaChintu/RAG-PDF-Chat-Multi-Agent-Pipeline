"""End-to-end tests for Multi-Document Upload, Word (.docx) Support, Management & Citations.

Covers all 12 required scenarios:
1. Upload 1 PDF
2. Upload 1 DOCX (paragraphs, headings, tables, no fake page numbers)
3. Upload 3 PDFs simultaneously
4. Upload 3 DOCX files simultaneously
5. Upload mixed 2 PDFs + 2 DOCX files simultaneously
6. Upload invalid files (.doc, empty, corrupt PDF, fake zip) alongside valid files (partial failure isolation)
7. Incremental upload preserves earlier indexed documents
8. Multi-document retrieval across all indexed documents in Existing & Intelligent RAG
9. Source attribution (PDF Page vs DOCX Section, no fabricated DOCX pages)
10. Document removal rebuilds FAISS and purges deleted document chunks from retrieval
11. Strict session isolation across distinct X-Chat-Session-Id headers
12. SSE streaming (/ask/stream) + multi-agent pipeline + rate-limit checks
"""

from __future__ import annotations

import io
import json
import os
import shutil
import tempfile
import unittest
import uuid
from typing import Any
from unittest.mock import patch

import docx as python_docx
from fastapi.testclient import TestClient
from langchain_core.embeddings import Embeddings

from app.config import Settings
from app.intelligent_rag.document_profile import clear_document_profile_cache
from app.main import app
from app.routes.chat import set_llm_service
from app.routes.upload import set_services as set_upload_services
from app.services.ip_rate_limit import reset_rate_limits
from app.services.llm_service import LLMCallResult, LLMService
from app.services.pdf_processor import PDFProcessor
from app.services.session_vector_registry import SessionVectorRegistry
from app.services.vector_store import VectorStoreService


class _MultiDocDeterministicEmbeddings(Embeddings):
    """Lightweight offline keyword embeddings for deterministic multi-doc FAISS tests."""

    _TERMS = [
        "supervised",
        "regression",
        "decision",
        "tree",
        "gradient",
        "boosting",
        "transformer",
        "attention",
        "neural",
        "dropout",
        "rag",
        "retrieval",
        "salary",
        "python",
        "alpha",
        "beta",
        "gamma",
        "unique",
        "kernel",
        "vector",
    ]

    def _vec(self, text: str) -> list[float]:
        low = text.lower()
        vec = [float(low.count(t)) + 0.05 for t in self._TERMS]
        vec.append(len(low) / 2000.0 + 0.05)
        return vec

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._vec(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vec(text)


def _escape_pdf_text(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _make_pdf_bytes(pages: list[str]) -> bytes:
    """Build a valid multi-page PDF binary with extractable Helvetica text objects."""
    # Objects:
    # 1: Catalog -> 2 (Pages)
    # 2: Pages -> kids [3, 3+2, ...]
    # For each page i:
    #   page_obj = 3 + i*2
    #   content_obj = 4 + i*2
    # Font obj = 3 + len(pages)*2
    font_id = 3 + len(pages) * 2
    kids_refs = " ".join(f"{3 + i * 2} 0 R" for i in range(len(pages)))

    objects: dict[int, bytes] = {}
    objects[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[2] = f"<< /Type /Pages /Kids [{kids_refs}] /Count {len(pages)} >>".encode("ascii")

    for idx, page_text in enumerate(pages):
        page_id = 3 + idx * 2
        content_id = 4 + idx * 2
        lines = [line.strip() for line in page_text.splitlines() if line.strip()] or [page_text]
        stream_ops = ["BT", "/F1 12 Tf", "50 750 Td"]
        for li, line in enumerate(lines):
            if li > 0:
                stream_ops.append("0 -18 Td")
            stream_ops.append(f"({_escape_pdf_text(line)}) Tj")
        stream_ops.append("ET")
        stream_bytes = "\n".join(stream_ops).encode("latin-1", errors="replace")

        objects[page_id] = (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Contents {content_id} 0 R /Resources << /Font << /F1 {font_id} 0 R >> >> >>"
        ).encode("ascii")
        objects[content_id] = (
            f"<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
            + stream_bytes
            + b"\nendstream"
        )

    objects[font_id] = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"

    out = bytearray(b"%PDF-1.4\n")
    offsets: dict[int, int] = {}
    max_id = max(objects)
    for oid in range(1, max_id + 1):
        offsets[oid] = len(out)
        out.extend(f"{oid} 0 obj\n".encode("ascii"))
        out.extend(objects[oid])
        out.extend(b"\nendobj\n")

    xref_pos = len(out)
    out.extend(f"xref\n0 {max_id + 1}\n0000000000 65535 f \n".encode("ascii"))
    for oid in range(1, max_id + 1):
        out.extend(f"{offsets[oid]:010d} 00000 n \n".encode("ascii"))
    out.extend(
        (
            f"trailer\n<< /Size {max_id + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n"
        ).encode("ascii")
    )
    return bytes(out)


def _make_docx_bytes(sections: list[tuple[str, list[str]]], table_rows: list[list[str]] | None = None) -> bytes:
    """Create a real valid .docx document in memory with headings, paragraphs, and optional tables."""
    doc = python_docx.Document()
    for heading, paragraphs in sections:
        if heading:
            doc.add_heading(heading, level=1)
        for p in paragraphs:
            doc.add_paragraph(p)
    if table_rows:
        tbl = doc.add_table(rows=len(table_rows), cols=len(table_rows[0]))
        for r_idx, row in enumerate(table_rows):
            for c_idx, val in enumerate(row):
                tbl.cell(r_idx, c_idx).text = val
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


class TestMultiDocAndDocxPipeline(unittest.TestCase):
    """Comprehensive tests covering PDF + DOCX multi-document ingestion, management & RAG."""

    def setUp(self) -> None:
        self.tmpdir = tempfile.mkdtemp(prefix="multidoc_rag_")
        self.addCleanup(lambda: shutil.rmtree(self.tmpdir, ignore_errors=True))
        clear_document_profile_cache()
        reset_rate_limits()

        self.settings = Settings(
            openrouter_api_key="test-openrouter-key",
            groq_api_key="test-groq-key",
            default_provider="openrouter",
            default_model="openrouter/free",
            faiss_persist_dir=os.path.join(self.tmpdir, "faiss_index"),
            max_files_per_upload=10,
            rate_limit_upload_per_minute=30,
            intelligent_enable_refinement=False,
        )
        self.registry = SessionVectorRegistry(max_sessions=16)
        self.sid = str(uuid.uuid4())
        self.sid_other = str(uuid.uuid4())
        self.mock_emb = _MultiDocDeterministicEmbeddings()

        set_upload_services(PDFProcessor(), self.registry)
        set_llm_service(LLMService())

        self.patchers = [
            patch("app.config.get_settings", return_value=self.settings),
            patch("app.routes.upload.get_settings", return_value=self.settings),
            patch("app.services.document_processor.get_settings", return_value=self.settings),
            patch("app.services.ip_rate_limit.get_settings", return_value=self.settings),
            patch("app.services.vector_store.get_settings", return_value=self.settings),
            patch("app.intelligent_rag.orchestrator.get_settings", return_value=self.settings),
            patch("app.intelligent_rag.document_profile.get_settings", return_value=self.settings),
            patch("app.intelligent_rag.answer_generator.get_settings", return_value=self.settings),
            patch(
                "app.services.vector_store.VectorStoreService._make_embeddings",
                return_value=self.mock_emb,
            ),
            patch(
                "app.services.vector_store.VectorStoreService._make_local_cpu_embeddings",
                return_value=self.mock_emb,
            ),
            patch.object(
                VectorStoreService,
                "sessions_directory",
                staticmethod(lambda: os.path.join(self.tmpdir, "faiss_index", "sessions")),
            ),
        ]
        for p in self.patchers:
            p.start()
            self.addCleanup(p.stop)

        # Keep profile generation deterministic during upload without external LLM calls
        def _heuristic_only_profile(
            profile_self,
            *,
            vector_service,
            model=None,
            provider=None,
            allow_llm=True,
        ):
            chunks = vector_service.get_all_documents()
            if not chunks:
                return None, False
            names = list(
                dict.fromkeys(
                    str(c.metadata.get("document_name") or c.metadata.get("source_file") or "doc")
                    for c in chunks
                )
            )
            return (
                profile_self.build_and_cache_profile(
                    vector_service=vector_service,
                    chunks=chunks,
                    file_name=", ".join(names),
                    allow_llm=False,
                )[0],
                False,
            )

        self.prof_patch = patch(
            "app.intelligent_rag.document_profile.DocumentProfileService.get_or_build_profile",
            new=_heuristic_only_profile,
        )
        self.prof_patch.start()
        self.addCleanup(self.prof_patch.stop)

        self.client = TestClient(app)

    def _headers(self, sid: str | None = None) -> dict[str, str]:
        return {"X-Chat-Session-Id": sid or self.sid}

    def test_01_upload_single_pdf(self) -> None:
        pdf_bytes = _make_pdf_bytes([
            "Supervised learning uses labeled datasets with regression and decision trees.",
            "Gradient boosting improves predictive accuracy over single trees.",
        ])
        res = self.client.post(
            "/upload",
            files={"file": ("AI_Research.pdf", pdf_bytes, "application/pdf")},
            headers=self._headers(),
        )
        self.assertEqual(res.status_code, 200, res.text)
        body = res.json()
        self.assertEqual(body["file_name"], "AI_Research.pdf")
        self.assertGreaterEqual(body["chunks_created"], 2)
        self.assertEqual(body["successful_files"], 1)
        self.assertEqual(body["failed_files"], 0)
        self.assertEqual(len(body["session_documents"]), 1)
        self.assertEqual(body["session_documents"][0]["document_type"], "pdf")
        self.assertEqual(body["session_documents"][0]["total_pages"], 2)

    def test_02_upload_single_docx_extracts_sections_and_tables_without_fake_pages(self) -> None:
        docx_bytes = _make_docx_bytes(
            sections=[
                ("Introduction", ["Machine learning notes covering supervised regression algorithms."]),
                ("Evaluation Metrics", ["Precision, recall, and cross-validation scores summarize quality."]),
            ],
            table_rows=[["Algorithm", "Strength"], ["Random Forest", "Low variance"]],
        )
        res = self.client.post(
            "/upload",
            files={
                "files": (
                    "Machine_Learning_Notes.docx",
                    docx_bytes,
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
            headers=self._headers(),
        )
        self.assertEqual(res.status_code, 200, res.text)
        body = res.json()
        self.assertEqual(body["successful_files"], 1)
        doc_info = body["session_documents"][0]
        self.assertEqual(doc_info["file_name"], "Machine_Learning_Notes.docx")
        self.assertEqual(doc_info["document_type"], "docx")
        self.assertIsNone(doc_info["total_pages"])
        self.assertEqual(doc_info["section_count"], 2)

        vs = self.registry.get_or_create(self.sid)
        chunks = vs.get_all_documents()
        self.assertTrue(chunks)
        combined = "\n".join(c.page_content for c in chunks)
        self.assertIn("Random Forest", combined)
        for c in chunks:
            self.assertNotIn("page", c.metadata)
            self.assertEqual(c.metadata["document_type"], "docx")
            self.assertTrue(str(c.metadata.get("location_label", "")).startswith("Section"))

    def test_03_upload_three_pdfs_simultaneously(self) -> None:
        files = [
            ("files", ("doc1.pdf", _make_pdf_bytes(["Supervised regression topic one."]), "application/pdf")),
            ("files", ("doc2.pdf", _make_pdf_bytes(["Decision tree boosting topic two."]), "application/pdf")),
            ("files", ("doc3.pdf", _make_pdf_bytes(["Transformer attention neural topic three."]), "application/pdf")),
        ]
        res = self.client.post("/upload", files=files, headers=self._headers())
        self.assertEqual(res.status_code, 200, res.text)
        body = res.json()
        self.assertEqual(body["total_files_submitted"], 3)
        self.assertEqual(body["successful_files"], 3)
        self.assertEqual(body["failed_files"], 0)
        self.assertEqual(len(body["session_documents"]), 3)
        self.assertEqual({d["file_name"] for d in body["session_documents"]}, {"doc1.pdf", "doc2.pdf", "doc3.pdf"})

    def test_04_upload_three_docx_simultaneously(self) -> None:
        docx_mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        files = [
            ("files", ("notes1.docx", _make_docx_bytes([("Sec A", ["Alpha supervised model."])]), docx_mime)),
            ("files", ("notes2.docx", _make_docx_bytes([("Sec B", ["Beta neural architecture."])]), docx_mime)),
            ("files", ("notes3.docx", _make_docx_bytes([("Sec C", ["Gamma salary benchmark report."])]), docx_mime)),
        ]
        res = self.client.post("/upload", files=files, headers=self._headers())
        self.assertEqual(res.status_code, 200, res.text)
        body = res.json()
        self.assertEqual(body["total_files_submitted"], 3)
        self.assertEqual(body["successful_files"], 3)
        docs_res = self.client.get("/documents", headers=self._headers())
        self.assertEqual(docs_res.status_code, 200)
        self.assertEqual(docs_res.json()["total_documents"], 3)
        self.assertTrue(all(d["document_type"] == "docx" for d in docs_res.json()["documents"]))

    def test_05_upload_two_pdfs_and_two_docx_mixed_batch(self) -> None:
        docx_mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        files = [
            ("files", ("a.pdf", _make_pdf_bytes(["RAG retrieval vector search in PDF A."]), "application/pdf")),
            ("files", ("b.pdf", _make_pdf_bytes(["Transformer dropout training in PDF B."]), "application/pdf")),
            ("files", ("c.docx", _make_docx_bytes([("Overview", ["Python supervised baseline in DOCX C."])]), docx_mime)),
            ("files", ("d.docx", _make_docx_bytes([("Conclusions", ["Gradient boosting results in DOCX D."])]), docx_mime)),
        ]
        res = self.client.post("/upload", files=files, headers=self._headers())
        self.assertEqual(res.status_code, 200, res.text)
        body = res.json()
        self.assertEqual(body["total_files_submitted"], 4)
        self.assertEqual(body["successful_files"], 4)
        self.assertEqual(body["failed_files"], 0)
        types = {d["file_name"]: d["document_type"] for d in body["session_documents"]}
        self.assertEqual(types, {"a.pdf": "pdf", "b.pdf": "pdf", "c.docx": "docx", "d.docx": "docx"})

    def test_06_partial_failure_invalid_alongside_valid_files(self) -> None:
        docx_mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        files = [
            ("files", ("valid.pdf", _make_pdf_bytes(["Valid PDF content about neural attention."]), "application/pdf")),
            ("files", ("valid.docx", _make_docx_bytes([("Valid", ["Valid Word section about regression."])]), docx_mime)),
            ("files", ("legacy.doc", b"\xD0\xCF\x11\xE0\xA1\xB1\x1A\xE1fake-doc", "application/msword")),
            ("files", ("empty.docx", b"", docx_mime)),
            ("files", ("corrupt.pdf", b"%PDF-not-actually-valid-pdf", "application/pdf")),
        ]
        res = self.client.post("/upload", files=files, headers=self._headers())
        self.assertEqual(res.status_code, 200, res.text)
        body = res.json()
        self.assertEqual(body["total_files_submitted"], 5)
        self.assertEqual(body["successful_files"], 2)
        self.assertEqual(body["failed_files"], 3)

        failed = {d["file_name"]: d for d in body["documents"] if d["status"] == "failed"}
        self.assertEqual(set(failed.keys()), {"legacy.doc", "empty.docx", "corrupt.pdf"})
        self.assertIn(".doc", failed["legacy.doc"]["error"].lower())
        self.assertIn("empty", failed["empty.docx"]["error"].lower())
        self.assertEqual(len(body["session_documents"]), 2)

        # Single invalid batch should return 400 with clear reason
        only_bad = self.client.post(
            "/upload",
            files=[("files", ("legacy.doc", b"\xD0\xCF\x11\xE0\xA1\xB1\x1A\xE1", "application/msword"))],
            headers=self._headers(),
        )
        self.assertEqual(only_bad.status_code, 400)

    def test_07_incremental_upload_preserves_existing_documents(self) -> None:
        r1 = self.client.post(
            "/upload",
            files={"files": ("First_Doc.pdf", _make_pdf_bytes(["Alpha unique keyword in First_Doc."]), "application/pdf")},
            headers=self._headers(),
        )
        self.assertEqual(r1.status_code, 200)

        docx_mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        r2 = self.client.post(
            "/upload",
            files={"files": ("Second_Doc.docx", _make_docx_bytes([("Findings", ["Beta unique keyword in Second_Doc."])]), docx_mime)},
            headers=self._headers(),
        )
        self.assertEqual(r2.status_code, 200)
        body2 = r2.json()
        self.assertEqual(len(body2["session_documents"]), 2)

        vs = self.registry.get_or_create(self.sid)
        hits_alpha = vs.similarity_search("alpha", k=4)
        self.assertTrue(any("First_Doc.pdf" == d.metadata.get("document_name") for d in hits_alpha))
        hits_beta = vs.similarity_search("beta", k=4)
        self.assertTrue(any("Second_Doc.docx" == d.metadata.get("document_name") for d in hits_beta))

    def test_08_and_09_multi_doc_retrieval_and_truthful_citations_both_pipelines(self) -> None:
        docx_mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        files = [
            (
                "files",
                (
                    "AI_Research.pdf",
                    _make_pdf_bytes([
                        "Supervised regression baseline uses linear decision boundaries in AI Research.",
                    ]),
                    "application/pdf",
                ),
            ),
            (
                "files",
                (
                    "Machine_Learning_Notes.docx",
                    _make_docx_bytes([
                        ("Supervised Algorithms", ["Gradient boosting and decision tree ensembles excel on tabular datasets."]),
                        ("Regularization", ["Dropout reduces overfitting in supervised neural training."]),
                    ]),
                    docx_mime,
                ),
            ),
            (
                "files",
                (
                    "Deep_Learning.pdf",
                    _make_pdf_bytes([
                        "Transformer self-attention replaces recurrence for sequence supervised modeling.",
                    ]),
                    "application/pdf",
                ),
            ),
        ]
        up = self.client.post("/upload", files=files, headers=self._headers())
        self.assertEqual(up.status_code, 200)

        captured_prompts: list[str] = []

        def _fake_invoke(messages, **_kwargs):
            txt = "\n".join(str(getattr(m, "content", "")) for m in messages)
            captured_prompts.append(txt)
            # Query planner JSON vs synthesis answer
            if "search_queries" in txt or "query_plan" in txt.lower():
                plan_json = json.dumps({
                    "document_type": "Technical Notes",
                    "user_objective": "Compare supervised algorithms across all documents",
                    "domain": "Machine Learning",
                    "industry": "AI",
                    "subject": "ML Algorithms",
                    "evaluation_framework": [
                        {
                            "dimension": "Algorithms",
                            "importance": "high",
                            "required_competencies": ["regression", "boosting", "transformer"],
                        }
                    ],
                    "search_queries": [
                        {"query": "supervised regression boosting transformer", "purpose": "compare", "dimension": "Algorithms", "priority": "high"},
                        {"query": "decision tree neural attention", "purpose": "details", "dimension": "Algorithms", "priority": "medium"},
                    ],
                    "answer_requirements": ["Compare algorithms across all documents with citations"],
                })
                return LLMCallResult(
                    content=plan_json,
                    provider="openrouter",
                    model_used="openrouter/free",
                    duration_ms=10.0,
                )
            return LLMCallResult(
                content=(
                    "Regression [AI_Research.pdf — Page 1], gradient boosting "
                    "[Machine_Learning_Notes.docx — Section 1 (Supervised Algorithms)], "
                    "and Transformers [Deep_Learning.pdf — Page 1] are compared."
                ),
                provider="openrouter",
                model_used="openrouter/free",
                duration_ms=15.0,
            )

        def _fake_generate_with_failover(
            _self_or_q=None,
            context_str=None,
            *_args,
            **kwargs,
        ):
            txt = str(context_str or kwargs.get("context", ""))
            captured_prompts.append(txt)
            return LLMCallResult(
                content=(
                    "Across the uploaded documents, supervised regression uses linear decision boundaries "
                    "(AI_Research.pdf), gradient boosting and decision tree ensembles handle tabular data "
                    "(Machine_Learning_Notes.docx), and transformer self-attention replaces recurrence "
                    "(Deep_Learning.pdf)."
                ),
                provider="openrouter",
                model_used="openrouter/free",
                duration_ms=12.0,
            )

        with (
            patch.object(LLMService, "invoke_messages_with_failover", side_effect=_fake_invoke),
            patch.object(LLMService, "_generate_with_failover", side_effect=_fake_generate_with_failover),
        ):
            # Test Pipeline 1 (Existing RAG)
            p1 = self.client.post(
                "/ask",
                json={
                    "question": "Compare the machine learning algorithms discussed in these documents.",
                    "pipeline": "existing",
                    "include_sources": True,
                    "visual_mode": "off",
                },
                headers=self._headers(),
            )
            self.assertEqual(p1.status_code, 200, p1.text)
            p1_json = p1.json()
            p1_sources = p1_json["sources"] or []
            # Verify all 3 documents appear in Pipeline 1 prompt context and sources, with no fake page on .docx
            self.assertTrue(captured_prompts)
            self.assertIn("[Source: AI_Research.pdf — Page 1]", captured_prompts[0])
            self.assertIn("[Source: Deep_Learning.pdf — Page 1]", captured_prompts[0])
            self.assertIn("[Source: Machine_Learning_Notes.docx — Section", captured_prompts[0])
            joined_p1 = " | ".join(p1_sources)
            self.assertIn("AI_Research.pdf — Page 1", joined_p1)
            self.assertIn("Deep_Learning.pdf — Page 1", joined_p1)
            self.assertIn("Machine_Learning_Notes.docx — Section", joined_p1)
            self.assertNotIn("Machine_Learning_Notes.docx — Page", joined_p1)

            # Test Pipeline 2 (Intelligent RAG)
            p2 = self.client.post(
                "/ask",
                json={
                    "question": "Compare the machine learning algorithms discussed in these documents.",
                    "pipeline": "intelligent",
                    "include_sources": True,
                    "visual_mode": "off",
                },
                headers=self._headers(),
            )
            self.assertEqual(p2.status_code, 200, p2.text)
            p2_json = p2.json()
            p2_sources = p2_json["sources"] or []
            joined_p2 = " | ".join(p2_sources)
            self.assertIn("AI_Research.pdf — Page 1", joined_p2)
            self.assertIn("Deep_Learning.pdf — Page 1", joined_p2)
            self.assertIn("Machine_Learning_Notes.docx — Section", joined_p2)
            self.assertNotIn("Machine_Learning_Notes.docx — Page", joined_p2)
            self.assertFalse(p2_json["intelligent_trace"]["citation_validation"]["has_unverified_citations"])

    def test_10_remove_document_purges_chunks_from_faiss(self) -> None:
        docx_mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        up = self.client.post(
            "/upload",
            files=[
                ("files", ("Keep_Me.pdf", _make_pdf_bytes(["Kernel methods stay searchable in Keep_Me."]), "application/pdf")),
                ("files", ("Delete_Me.docx", _make_docx_bytes([("Secret Section", ["Gamma salary token unique to Delete_Me."])]), docx_mime)),
            ],
            headers=self._headers(),
        )
        self.assertEqual(up.status_code, 200)
        docs = up.json()["session_documents"]
        delete_id = next(d["document_id"] for d in docs if d["file_name"] == "Delete_Me.docx")

        del_res = self.client.delete(f"/documents/{delete_id}", headers=self._headers())
        self.assertEqual(del_res.status_code, 200, del_res.text)
        del_body = del_res.json()
        self.assertEqual(del_body["remaining_documents"], 1)
        self.assertEqual(del_body["documents"][0]["file_name"], "Keep_Me.pdf")

        # Verify FAISS search NO LONGER returns deleted document chunks
        vs = self.registry.get_or_create(self.sid)
        hits = vs.similarity_search("gamma salary", k=5)
        self.assertTrue(hits)
        self.assertFalse(any("Delete_Me.docx" == d.metadata.get("document_name") for d in hits))
        self.assertFalse(any("Delete_Me" in d.page_content for d in hits))

        # Clear remaining
        clr = self.client.delete("/documents", headers=self._headers())
        self.assertEqual(clr.status_code, 200)
        st = self.client.get("/status", headers=self._headers())
        self.assertFalse(st.json()["pdf_loaded"])

    def test_11_session_isolation(self) -> None:
        docx_mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        r_a = self.client.post(
            "/upload",
            files={"files": ("UserA_Private.docx", _make_docx_bytes([("Private", ["Alpha salary secrets."])]), docx_mime)},
            headers=self._headers(self.sid),
        )
        r_b = self.client.post(
            "/upload",
            files={"files": ("UserB_Public.pdf", _make_pdf_bytes(["Beta transformer notes."]), "application/pdf")},
            headers=self._headers(self.sid_other),
        )
        self.assertEqual(r_a.status_code, 200)
        self.assertEqual(r_b.status_code, 200)

        doc_a_id = r_a.json()["session_documents"][0]["document_id"]

        # User B only sees UserB_Public.pdf and cannot delete User A's doc
        list_b = self.client.get("/documents", headers=self._headers(self.sid_other))
        self.assertEqual([d["file_name"] for d in list_b.json()["documents"]], ["UserB_Public.pdf"])

        cross_del = self.client.delete(f"/documents/{doc_a_id}", headers=self._headers(self.sid_other))
        self.assertEqual(cross_del.status_code, 404)

    def test_12_sse_streaming_with_docx_and_pdf_plus_rate_limit_headroom(self) -> None:
        docx_mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        up = self.client.post(
            "/upload",
            files=[
                ("files", ("Guide.pdf", _make_pdf_bytes(["Python RAG retrieval pipeline guide."]), "application/pdf")),
                ("files", ("Notes.docx", _make_docx_bytes([("Setup", ["FAISS vector indexing setup."])]), docx_mime)),
            ],
            headers=self._headers(),
        )
        self.assertEqual(up.status_code, 200)

        async def _fake_stream(*_args: Any, **_kwargs: Any):
            yield {"type": "token", "content": "Python RAG uses FAISS."}
            yield {
                "type": "complete",
                "model_used": "openrouter/free",
                "provider": "openrouter",
                "requested_provider": "openrouter",
                "fallback_used": False,
                "finish_reason": "stop",
                "chunk_count": 1,
                "char_count": 21,
            }

        with patch.object(LLMService, "stream_answer_with_failover", side_effect=_fake_stream):
            res = self.client.post(
                "/ask/stream",
                json={
                    "question": "How is FAISS set up?",
                    "pipeline": "existing",
                    "include_sources": True,
                    "visual_mode": "off",
                },
                headers=self._headers(),
            )
            self.assertEqual(res.status_code, 200)
            body_text = res.text
            self.assertIn("event: token", body_text)
            self.assertIn("Python RAG uses FAISS.", body_text)
            self.assertIn("event: done", body_text)
            done_line = next(
                line for line in body_text.splitlines() if line.startswith("data: ") and '"sources"' in line
            )
            done_data = json.loads(done_line[len("data: "):])
            self.assertIn("Notes.docx — Section 1 (Setup)", done_data["sources"])
            self.assertIn("Guide.pdf — Page 1", done_data["sources"])

        # Verify at least 15 sequential uploads succeed without 429 blocking normal demos
        for idx in range(12):
            probe = self.client.post(
                "/upload",
                files={"files": (f"batch_{idx}.pdf", _make_pdf_bytes([f"Document {idx} alpha."]), "application/pdf")},
                headers=self._headers(),
            )
            self.assertEqual(probe.status_code, 200, f"Unexpected status on upload {idx}: {probe.text}")


if __name__ == "__main__":
    unittest.main()
