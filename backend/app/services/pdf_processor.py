"""
PDF Processing Service

Preserves the ``PDFProcessor`` / ``ProcessedPDF`` API while delegating document
loading, validation, metadata tagging, and chunking to ``DocumentProcessor``.
"""

from __future__ import annotations

from dataclasses import dataclass

from langchain_core.documents import Document

from .document_processor import DocumentProcessor


@dataclass
class ProcessedPDF:
    """
    Result of PDF processing (kept for backward compatibility).

    Attributes:
        chunks: List of document chunks
        file_name: Original file name
        total_pages: Number of pages in PDF
        total_chunks: Number of chunks created
    """

    chunks: list[Document]
    file_name: str
    total_pages: int
    total_chunks: int
    document_id: str | None = None
    document_type: str = "pdf"
    file_size: int = 0
    total_sections: int = 0

    @property
    def section_count(self) -> int:
        return self.total_sections


class PDFProcessor(DocumentProcessor):
    """
    Backward-compatible processor supporting PDF and DOCX files.

    Existing callers calling ``process_uploaded_file(bytes, filename)`` or
    ``process_file(path, filename)`` continue receiving ``ProcessedPDF``-compatible
    attributes (``chunks``, ``file_name``, ``total_pages``, ``total_chunks``).
    """

    def process_file(  # type: ignore[override]
        self,
        file_path: str,
        file_name: str = "document.pdf",
        **kwargs,
    ) -> ProcessedPDF:
        res = super().process_file(file_path, file_name, **kwargs)
        return ProcessedPDF(
            chunks=res.chunks,
            file_name=res.file_name,
            total_pages=res.total_pages or res.total_sections,
            total_chunks=res.total_chunks,
            document_id=res.document_id,
            document_type=res.document_type,
            file_size=res.file_size,
            total_sections=res.total_sections,
        )

    def process_uploaded_file(  # type: ignore[override]
        self,
        file_content: bytes,
        file_name: str,
        **kwargs,
    ) -> ProcessedPDF:
        res = super().process_uploaded_file(file_content, file_name, **kwargs)
        return ProcessedPDF(
            chunks=res.chunks,
            file_name=res.file_name,
            total_pages=res.total_pages or res.total_sections,
            total_chunks=res.total_chunks,
            document_id=res.document_id,
            document_type=res.document_type,
            file_size=res.file_size,
            total_sections=res.total_sections,
        )
