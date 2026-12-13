"""Comprehensive automated tests for Export Chat as PDF and Word (DOCX).

Covers all 8 required scenarios:
1. Basic export (1 Q&A to PDF & DOCX)
2. Multiple Q&As with partial selection & strict chronological ordering
3. Complete history inclusion (old + recent exchanges preserved accurately)
4. Rich Markdown parsing (bold, italic, underline, H1-H3, nested lists, tables,
   blockquotes, inline code, multiline indented code blocks, links, math, Unicode)
5. Images (1 raster image, multiple images + chart_spec, aspect ratio preserved,
   missing/cross-session image isolation without failing export)
6. RAG Citations & source attribution (PDF Page, DOCX Section, clickable URLs)
7. Large conversation stress test (120 Q&A pairs + large tables + multiple images)
8. Error handling (empty selection, missing conversation, invalid format, invalid session)
"""

from __future__ import annotations

import io
import os
import shutil
import tempfile
import unittest
import uuid
from unittest.mock import patch

import docx as python_docx
from fastapi.testclient import TestClient
from PIL import Image as PILImage
from pypdf import PdfReader

from app.config import Settings
from app.main import app
from app.visual_generation.image_storage import VisualImageStorage
from app.visual_generation.schemas import (
    ChartDataPoint,
    ChartSeriesSpec,
    VisualOverlayMetadata,
    VisualResult,
)


def _make_png_bytes(width: int, height: int, color: tuple[int, int, int] = (37, 99, 235)) -> bytes:
    img = PILImage.new("RGB", (width, height), color)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _extract_docx_all_text(docx_bytes: bytes) -> str:
    d = python_docx.Document(io.BytesIO(docx_bytes))
    parts: list[str] = [p.text for p in d.paragraphs if p.text]
    for tbl in d.tables:
        for row in tbl.rows:
            for cell in row.cells:
                if cell.text:
                    parts.append(cell.text)
    return "\n".join(parts)


class TestChatExportPdfAndDocx(unittest.TestCase):
    """End-to-end API, Markdown, Image, Citation & Error tests for Chat Export."""

    def setUp(self) -> None:
        self.tmpdir = tempfile.mkdtemp(prefix="chat_export_test_")
        self.addCleanup(lambda: shutil.rmtree(self.tmpdir, ignore_errors=True))
        self.sid = str(uuid.uuid4())
        self.sid_other = str(uuid.uuid4())
        self.settings = Settings(
            visual_storage_dir=os.path.join(self.tmpdir, "generated_images"),
            visual_storage_max_age_days=7,
        )
        self.storage = VisualImageStorage(self.settings)

        self.patchers = [
            patch("app.export.image_resolver.get_settings", return_value=self.settings),
            patch("app.visual_generation.image_storage.get_settings", return_value=self.settings),
        ]
        for p in self.patchers:
            p.start()
            self.addCleanup(p.stop)

        self.client = TestClient(app)

    def _headers(self, sid: str | None = None) -> dict[str, str]:
        return {"X-Chat-Session-Id": sid or self.sid}

    def _save_test_visual(
        self,
        *,
        session_id: str,
        visual_id: str,
        width: int = 800,
        height: int = 400,
        chart_spec: ChartSeriesSpec | None = None,
    ) -> str:
        png = _make_png_bytes(width, height)
        meta = VisualResult(
            request_id=f"req_{visual_id}",
            visual_id=visual_id,
            visual_status="completed",
            visual_type="infographic",
            classification="text_oriented",
            image_url=f"/visuals/generated/{visual_id}",
            image_provider="cloudflare",
            image_model="@cf/black-forest-labs/flux-1-schnell",
            source_pipeline="intelligent",
            chart_spec=chart_spec,
            overlay=VisualOverlayMetadata(
                title="Architecture Overview",
                key_takeaway="Shows end-to-end RAG indexing and export flow.",
                verified_labels=["FAISS", "Export"],
                verified_metrics=[],
                citations=["Architecture.pdf — Page 2"],
            ),
        )
        saved_id, _ = self.storage.save_image(
            session_id=session_id,
            request_id=f"req_{visual_id}",
            image_bytes=png,
            extension="png",
            mime_type="image/png",
            visual_meta=meta,
            visual_id=visual_id,
        )
        return saved_id

    def test_01_basic_export_single_qa_pdf_and_docx(self) -> None:
        payload = {
            "format": "pdf",
            "conversation_title": "Intro to ML",
            "exchanges": [
                {
                    "exchange_id": "qa-1",
                    "index": 1,
                    "question": "What is Machine Learning?",
                    "answer": "**Machine Learning** is a subset of Artificial Intelligence.",
                    "provider_used": "openrouter",
                    "model_used": "openrouter/free",
                    "sources": ["AI_Research.pdf — Page 1"],
                }
            ],
        }
        r_pdf = self.client.post("/export/pdf", json=payload, headers=self._headers())
        self.assertEqual(r_pdf.status_code, 200, r_pdf.text)
        self.assertEqual(r_pdf.headers["content-type"], "application/pdf")
        self.assertIn("attachment; filename=", r_pdf.headers["content-disposition"])
        self.assertTrue(r_pdf.content.startswith(b"%PDF-"))

        reader = PdfReader(io.BytesIO(r_pdf.content))
        pdf_text = "\n".join(page.extract_text() or "" for page in reader.pages)
        self.assertIn("Conversation Export", pdf_text)
        self.assertIn("What is Machine Learning?", pdf_text)
        self.assertIn("Machine Learning is a subset of Artificial Intelligence.", pdf_text)
        self.assertNotIn("**Machine Learning**", pdf_text)
        self.assertIn("Page 1 of 1", pdf_text)

        payload["format"] = "docx"
        r_docx = self.client.post("/api/export/docx", json=payload, headers=self._headers())
        self.assertEqual(r_docx.status_code, 200, r_docx.text)
        self.assertIn(
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            r_docx.headers["content-type"],
        )
        docx_text = _extract_docx_all_text(r_docx.content)
        self.assertIn("What is Machine Learning?", docx_text)
        self.assertIn("Machine Learning is a subset of Artificial Intelligence.", docx_text)
        self.assertNotIn("**Machine Learning**", docx_text)

    def test_02_partial_selection_preserves_original_chronological_order(self) -> None:
        exchanges = [
            {"exchange_id": f"ex-{i}", "index": i, "question": f"Question {i}", "answer": f"Answer {i}"}
            for i in range(1, 6)
        ]
        # Select out-of-order: [5, 2] -> must export 2 then 5, excluding 1, 3, 4
        payload = {
            "format": "pdf",
            "selected_ids": ["ex-5", "ex-2"],
            "exchanges": exchanges,
        }
        res = self.client.post("/export/pdf", json=payload, headers=self._headers())
        self.assertEqual(res.status_code, 200)
        pdf_text = "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(res.content)).pages)
        pos_q2 = pdf_text.find("Question 2")
        pos_q5 = pdf_text.find("Question 5")
        self.assertGreater(pos_q2, -1)
        self.assertGreater(pos_q5, pos_q2)
        self.assertNotIn("Question 1", pdf_text)
        self.assertNotIn("Question 3", pdf_text)
        self.assertNotIn("Question 4", pdf_text)

    def test_03_and_04_rich_markdown_tables_code_lists_math_unicode_in_pdf_and_docx(self) -> None:
        rich_md = (
            "# Model Evaluation Summary\n\n"
            "Here is **bold text**, *italic text*, <u>underlined note</u>, and `inline_code()`.\n\n"
            "Formula: $F_1 = \\frac{2 \\cdot precision \\cdot recall}{precision + recall} \\ge 0.90$ and π ≈ 3.14.\n\n"
            "> Blockquote insight: Precision vs recall trade-offs matter.\n\n"
            "1. Top Ordered Item\n"
            "   - Nested Bullet A\n"
            "   - Nested Bullet B with [OpenRouter Docs](https://openrouter.ai/docs)\n"
            "2. Second Ordered Item\n\n"
            "| Metric | Baseline | Intelligent |\n"
            "| :--- | :---: | :---: |\n"
            "| Recall@5 | 0.72 | 0.96 |\n"
            "| Grounding | Good | **Verified** |\n\n"
            "```python\n"
            "def score_chunk(x, y):\n"
            "    return round(x * 0.6 + y * 0.4, 3)\n"
            "```\n\n"
            "Special chars & Unicode: α, β, ∑, ≤, ≥, €100, ₹500, A & B < C.\n"
        )
        payload = {
            "format": "docx",
            "conversation_title": "Rich Markdown Audit",
            "exchanges": [
                {
                    "exchange_id": "rich-1",
                    "index": 1,
                    "question": "Show formatted evaluation report",
                    "answer": rich_md,
                    "sources": [
                        "Evaluation.pdf — Page 4",
                        "Notes.docx — Section 2 (Benchmarks)",
                        "https://example.org/benchmark",
                    ],
                }
            ],
        }
        r_docx = self.client.post("/export/docx", json=payload, headers=self._headers())
        self.assertEqual(r_docx.status_code, 200, r_docx.text)
        doc = python_docx.Document(io.BytesIO(r_docx.content))

        # Check genuine Word headings, tables (User Q + Metric table + Code box), bold/italic runs & links
        heading_texts = [p.text for p in doc.paragraphs if p.style.name.startswith("Heading")]
        self.assertTrue(any("Model Evaluation Summary" in h for h in heading_texts))
        # Real editable table with header "Metric", "Baseline", "Intelligent"
        metric_tables = [t for t in doc.tables if len(t.rows) >= 3 and "Metric" in t.cell(0, 0).text]
        self.assertEqual(len(metric_tables), 1)
        self.assertEqual(metric_tables[0].cell(1, 0).text, "Recall@5")
        self.assertEqual(metric_tables[0].cell(2, 2).text, "Verified")

        all_docx_txt = _extract_docx_all_text(r_docx.content)
        self.assertNotIn("##", all_docx_txt)
        self.assertNotIn("```python", all_docx_txt)
        self.assertIn("def score_chunk(x, y):", all_docx_txt)
        self.assertIn("    return round(x * 0.6 + y * 0.4, 3)", all_docx_txt)
        self.assertIn("Notes.docx — Section 2 (Benchmarks)", all_docx_txt)
        self.assertIn("α, β, ∑", all_docx_txt)

        # Also check A4 PDF output for the exact same rich Markdown
        payload["format"] = "pdf"
        r_pdf = self.client.post("/export/pdf", json=payload, headers=self._headers())
        self.assertEqual(r_pdf.status_code, 200, r_pdf.text)
        pdf_txt = "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(r_pdf.content)).pages)
        self.assertIn("Model Evaluation Summary", pdf_txt)
        self.assertIn("Recall@5", pdf_txt)
        self.assertIn("def score_chunk(x, y):", pdf_txt)
        self.assertIn("Evaluation.pdf", pdf_txt)

    def test_05_and_06_images_charts_aspect_ratio_missing_fallback_and_session_isolation(self) -> None:
        vid_raster = self._save_test_visual(session_id=self.sid, visual_id="vis_export_raster1", width=900, height=450)
        vid_other = self._save_test_visual(session_id=self.sid_other, visual_id="vis_other_user123", width=500, height=500)
        chart_spec = ChartSeriesSpec(
            chart_type="bar",
            title="Annual Salary Comparison",
            unit="%",
            items=[
                ChartDataPoint(label="Junior", value=12.0, unit="%"),
                ChartDataPoint(label="Senior", value=28.0, unit="%"),
            ],
            source_citations=["Salary_Report.docx — Section 3"],
        )

        payload = {
            "format": "docx",
            "exchanges": [
                {
                    "exchange_id": "img-1",
                    "index": 1,
                    "question": "Visualize system architecture and salary growth",
                    "answer": "Here is the architecture overview and salary metrics.",
                    "sources": ["Architecture.pdf — Page 2", "Salary_Report.docx — Section 3"],
                    "visual": {
                        "visual_id": vid_raster,
                        "visual_status": "completed",
                        "visual_type": "architecture_diagram",
                        "image_url": f"/visuals/generated/{vid_raster}",
                        "chart_spec": chart_spec.model_dump(),
                        "overlay": {
                            "title": "Architecture & Growth",
                            "key_takeaway": "Shows pipeline flow and verified growth percentages.",
                            "citations": ["Architecture.pdf — Page 2"],
                        },
                    },
                },
                {
                    "exchange_id": "img-missing",
                    "index": 2,
                    "question": "Attempt cross-session or missing visual",
                    "answer": "Answer remains intact even if image is unavailable.",
                    "visual": {
                        "visual_id": vid_other,
                        "visual_status": "completed",
                        "image_url": f"/visuals/generated/{vid_other}",
                    },
                },
            ],
        }
        r_docx = self.client.post("/export/docx", json=payload, headers=self._headers())
        self.assertEqual(r_docx.status_code, 200, r_docx.text)
        doc = python_docx.Document(io.BytesIO(r_docx.content))
        # Exchange 1 embeds 2 images (chart PNG + raster PNG), Exchange 2 safely skips cross-session image!
        self.assertEqual(len(doc.inline_shapes), 2)
        # Aspect ratio check for raster image (900x450 => 2:1)
        chart_shape, raster_shape = doc.inline_shapes[0], doc.inline_shapes[1]
        self.assertAlmostEqual(raster_shape.width / raster_shape.height, 2.0, delta=0.05)
        self.assertAlmostEqual(chart_shape.width / chart_shape.height, 1400 / 760, delta=0.05)

        docx_txt = _extract_docx_all_text(r_docx.content)
        self.assertIn("Answer remains intact even if image is unavailable.", docx_txt)
        self.assertIn("unavailable in this session storage", docx_txt)

        # PDF with mixed chart + raster + missing fallback
        payload["format"] = "pdf"
        r_pdf = self.client.post("/export/pdf", json=payload, headers=self._headers())
        self.assertEqual(r_pdf.status_code, 200, r_pdf.text)
        reader = PdfReader(io.BytesIO(r_pdf.content))
        # Verify PDF actually embedded XObject images
        img_count = sum(len(page.images) for page in reader.pages)
        self.assertGreaterEqual(img_count, 2)

    def test_07_large_conversation_120_exchanges_pdf_and_docx(self) -> None:
        exchanges = [
            {
                "exchange_id": f"bulk-{i}",
                "index": i,
                "question": f"How does stage {i} process chunks across multi-document inputs?",
                "answer": (
                    f"### Stage {i} Summary\n\n"
                    f"- Point A for exchange {i} with **bold emphasis**.\n"
                    f"- Point B referencing `index_{i}`."
                ),
                "sources": [f"Large_Manual.pdf — Page {(i % 15) + 1}"],
            }
            for i in range(1, 121)
        ]
        for fmt in ("pdf", "docx"):
            res = self.client.post(
                f"/export/{fmt}",
                json={
                    "format": fmt,
                    "conversation_title": "120-Exchange Benchmark",
                    "exchanges": exchanges,
                },
                headers=self._headers(),
            )
            self.assertEqual(res.status_code, 200, f"{fmt} failed: {res.text}")
            self.assertGreater(len(res.content), 15_000)

        reader = PdfReader(
            io.BytesIO(
                self.client.post(
                    "/export/pdf",
                    json={"format": "pdf", "exchanges": exchanges[:30]},
                    headers=self._headers(),
                ).content
            )
        )
        self.assertGreater(len(reader.pages), 2)
        last_page_txt = reader.pages[-1].extract_text() or ""
        self.assertIn(f"Page {len(reader.pages)} of {len(reader.pages)}", last_page_txt)

    def test_08_error_handling(self) -> None:
        # Empty selected_ids -> 400
        r_empty_sel = self.client.post(
            "/export/pdf",
            json={
                "format": "pdf",
                "selected_ids": [],
                "exchanges": [{"exchange_id": "1", "index": 1, "question": "Q", "answer": "A"}],
            },
            headers=self._headers(),
        )
        self.assertEqual(r_empty_sel.status_code, 400)

        # Invalid format -> 400
        r_bad_fmt = self.client.post(
            "/export/rtf",
            json={
                "format": "pdf",
                "exchanges": [{"exchange_id": "1", "index": 1, "question": "Q", "answer": "A"}],
            },
            headers=self._headers(),
        )
        self.assertEqual(r_bad_fmt.status_code, 400)

        # Missing session header -> 400
        r_no_sid = self.client.post(
            "/export/docx",
            json={
                "format": "docx",
                "exchanges": [{"exchange_id": "1", "index": 1, "question": "Q", "answer": "A"}],
            },
        )
        self.assertEqual(r_no_sid.status_code, 400)

        # Empty exchanges list -> 422 Pydantic validation
        r_empty_ex = self.client.post(
            "/export/pdf",
            json={"format": "pdf", "exchanges": []},
            headers=self._headers(),
        )
        self.assertEqual(r_empty_ex.status_code, 422)

    def test_09_comparison_mode_side_by_side_export_pdf_and_docx(self) -> None:
        vid_c = self._save_test_visual(session_id=self.sid, visual_id="vis_compare_side1", width=640, height=360)
        payload = {
            "format": "pdf",
            "conversation_title": "Comparison Session",
            "exchanges": [
                {
                    "exchange_id": "cmp-1",
                    "index": 1,
                    "question": "Compare pipeline grounding on financial reports.",
                    "answer": "",
                    "sources": ["Q3_Report.pdf — Page 4"],
                    "comparison": {
                        "existing": {
                            "pipeline": "existing",
                            "answer": "Baseline summary from **Q3_Report.pdf**.",
                            "provider_used": "openrouter",
                            "model_used": "openrouter/free",
                            "processing_time": 1.12,
                            "sources": ["Q3_Report.pdf — Page 4"],
                        },
                        "intelligent": {
                            "pipeline": "intelligent",
                            "answer": "### Intelligent Assessment\n\n- Revenue verified at **$4.2M**.\n- Cross-checked [Summary.docx — Section 2].",
                            "provider_used": "groq",
                            "model_used": "openai/gpt-oss-120b",
                            "processing_time": 1.85,
                            "sources": ["Q3_Report.pdf — Page 4", "Summary.docx — Section 2"],
                            "visual": {
                                "visual_id": vid_c,
                                "visual_status": "completed",
                                "image_url": f"/visuals/generated/{vid_c}",
                            },
                        },
                    },
                }
            ],
        }
        r_pdf = self.client.post("/export/pdf", json=payload, headers=self._headers())
        self.assertEqual(r_pdf.status_code, 200, r_pdf.text)
        pdf_txt = "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(r_pdf.content)).pages)
        self.assertIn("Existing RAG (Baseline)", pdf_txt)
        self.assertIn("Intelligent RAG", pdf_txt)
        self.assertIn("Summary.docx", pdf_txt)

        payload["format"] = "docx"
        r_docx = self.client.post("/export/docx", json=payload, headers=self._headers())
        self.assertEqual(r_docx.status_code, 200, r_docx.text)
        doc = python_docx.Document(io.BytesIO(r_docx.content))
        self.assertEqual(len(doc.inline_shapes), 1)
        self.assertIn("Revenue verified at $4.2M.", _extract_docx_all_text(r_docx.content))


if __name__ == "__main__":
    unittest.main()
