"""
Document Processing Service

Unified document validation, loading, metadata extraction, and chunking
for PDF (.pdf) and Microsoft Word (.docx) documents.
"""

from __future__ import annotations

import hashlib
import io
import os
import tempfile
import zipfile
from dataclasses import dataclass
from typing import Any, Literal

import docx
from docx.oxml.table import CT_Tbl
from docx.oxml.text.paragraph import CT_P
from docx.table import Table
from docx.text.paragraph import Paragraph
from langchain_community.document_loaders import PyPDFLoader
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

from ..config import get_settings

DocumentType = Literal["pdf", "docx"]

SUPPORTED_EXTENSIONS: dict[str, DocumentType] = {
    ".pdf": "pdf",
    ".docx": "docx",
}

_PDF_MIMES = {
    "application/pdf",
    "application/x-pdf",
    "",
}

_DOCX_MIMES = {
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "",
}

_GENERIC_MIMES = {
    "application/octet-stream",
    "binary/octet-stream",
    "application/zip",
    "application/x-zip-compressed",
}

_OLE_LEGACY_MAGIC = b"\xD0\xCF\x11\xE0\xA1\xB1\x1A\xE1"


def sanitize_file_name(file_name: str, default: str = "document") -> str:
    """Return a clean filename stripped of directory components."""
    base = os.path.basename((file_name or "").replace("\\", "/")).strip()
    return base or default


def compute_content_document_id(file_name: str, file_content: bytes) -> str:
    """Deterministic document ID derived from normalized filename + raw bytes."""
    h = hashlib.sha256()
    h.update(sanitize_file_name(file_name).encode("utf-8", errors="ignore"))
    h.update(b":")
    h.update(file_content)
    return h.hexdigest()[:12]


def format_chunk_citation(metadata: dict[str, Any] | None) -> str:
    """
    Build a truthful, human-readable source citation from chunk metadata.

    - PDF chunks: ``"<filename> — Page <1-based>"`` (or ``"Page <1-based>"`` if filename absent)
    - DOCX chunks: ``"<filename> — Section <N>"`` (or paragraph range); never fabricates page numbers
    """
    meta = metadata or {}
    raw_name = meta.get("document_name") or meta.get("source_file") or meta.get("source")
    doc_name = sanitize_file_name(str(raw_name), "") if raw_name else ""

    location_label = str(meta.get("location_label") or "").strip()
    doc_type = str(meta.get("document_type") or "").lower()
    if not doc_type and doc_name.lower().endswith(".docx"):
        doc_type = "docx"

    if location_label:
        return f"{doc_name} — {location_label}" if doc_name else location_label

    if doc_type == "docx":
        sec_idx = meta.get("section_index")
        sec_title = str(meta.get("section_title") or "").strip()
        p_start = meta.get("paragraph_start")
        p_end = meta.get("paragraph_end")
        if sec_idx is not None:
            loc = f"Section {sec_idx}"
            if sec_title:
                loc = f"{loc} ({sec_title[:40]})"
        elif p_start is not None:
            loc = f"Paragraph {p_start}" if p_end in (None, p_start) else f"Paragraphs {p_start}-{p_end}"
        else:
            loc = "Document body"
        return f"{doc_name} — {loc}" if doc_name else loc

    raw_page = meta.get("page")
    if raw_page is not None and str(raw_page).lstrip("-").isdigit():
        page_num = int(raw_page)
        display_page = page_num + 1 if page_num >= 0 else 1
        return f"{doc_name} — Page {display_page}" if doc_name else str(raw_page)

    return doc_name or "Document"


def validate_document_bytes(
    *,
    file_name: str,
    file_content: bytes,
    content_type: str | None = None,
    max_file_size: int | None = None,
) -> DocumentType:
    """
    Validate extension, size, MIME type, and file signature for PDF / DOCX uploads.

    Never relies solely on filename or browser MIME header.
    """
    settings = get_settings()
    limit = max_file_size if max_file_size is not None else settings.max_file_size
    clean_name = sanitize_file_name(file_name)
    lower = clean_name.lower()

    if lower.endswith(".doc") or file_content.startswith(_OLE_LEGACY_MAGIC):
        raise ValueError(
            "Legacy .doc format is not supported. Please convert the file to .docx or .pdf."
        )

    ext = os.path.splitext(lower)[1]
    doc_type = SUPPORTED_EXTENSIONS.get(ext)
    if doc_type is None:
        raise ValueError(
            f"Unsupported file format '{ext or 'unknown'}'. Only PDF (.pdf) and Word (.docx) files are supported."
        )

    if not file_content:
        raise ValueError("Uploaded file is empty (0 bytes).")

    if len(file_content) > limit:
        raise ValueError(
            f"File size exceeds {limit // (1024 * 1024)}MB limit."
        )

    mime = (content_type or "").split(";")[0].strip().lower()

    if doc_type == "pdf":
        if mime and mime not in (_PDF_MIMES | _GENERIC_MIMES):
            raise ValueError(f"Invalid MIME type '{mime}' for PDF document.")
        if b"%PDF-" not in file_content[:1024]:
            raise ValueError("File does not appear to be a valid PDF document (missing %PDF signature).")
        return "pdf"

    # DOCX validation
    if mime and mime not in (_DOCX_MIMES | _GENERIC_MIMES):
        raise ValueError(f"Invalid MIME type '{mime}' for Word (.docx) document.")
    if not file_content.startswith(b"PK"):
        raise ValueError("File is not a valid Word (.docx) archive.")
    try:
        with zipfile.ZipFile(io.BytesIO(file_content), "r") as zf:
            names = set(zf.namelist())
            if "word/document.xml" not in names:
                raise ValueError("Invalid Word (.docx) file: missing 'word/document.xml'.")
    except zipfile.BadZipFile as exc:
        raise ValueError("Corrupted or invalid Word (.docx) archive.") from exc

    return "docx"


@dataclass
class ProcessedDocument:
    """Unified ingestion result for PDF and DOCX uploads."""

    chunks: list[Document]
    document_id: str
    file_name: str
    document_type: DocumentType
    file_size: int
    total_chunks: int
    total_pages: int = 0
    total_sections: int = 0


def _is_heading_style(paragraph: Paragraph) -> bool:
    style_name = getattr(getattr(paragraph, "style", None), "name", "") or ""
    low = style_name.strip().lower()
    return low.startswith("heading") or low in {"title", "subtitle"}


def _iter_docx_blocks(document: docx.document.Document):
    """Yield Paragraph and Table objects in true document body reading order."""
    body = document.element.body
    for child in body.iterchildren():
        if isinstance(child, CT_P):
            yield Paragraph(child, document)
        elif isinstance(child, CT_Tbl):
            yield Table(child, document)


def _format_table_text(table: Table) -> str:
    rows_out: list[str] = []
    for row in table.rows:
        cells = [" ".join(c.text.split()) for c in row.cells]
        if any(cells):
            rows_out.append(" | ".join(cells))
    return "\n".join(rows_out)


class DocumentProcessor:
    """
    Reusable document loader, validator, metadata tagger, and text chunker
    for both PDF (.pdf) and Word (.docx) files.
    """

    def __init__(
        self,
        chunk_size: int | None = None,
        chunk_overlap: int | None = None,
    ) -> None:
        settings = get_settings()
        self.chunk_size = chunk_size or settings.chunk_size
        self.chunk_overlap = chunk_overlap or settings.chunk_overlap

        self.text_splitter = RecursiveCharacterTextSplitter(
            chunk_size=self.chunk_size,
            chunk_overlap=self.chunk_overlap,
            length_function=len,
            separators=["\n\n", "\n", ". ", " ", ""],
        )

    def _load_pdf(self, file_path: str) -> tuple[list[Document], int, int]:
        loader = PyPDFLoader(file_path)
        documents = loader.load()
        non_empty = [d for d in documents if d.page_content and d.page_content.strip()]
        if not non_empty:
            raise ValueError("PDF appears to be empty or contains no extractable text.")

        for doc in non_empty:
            raw_page = doc.metadata.get("page", 0)
            page_num = int(raw_page) if str(raw_page).lstrip("-").isdigit() else 0
            doc.metadata["page"] = page_num
            doc.metadata["display_page"] = page_num + 1 if page_num >= 0 else 1
            doc.metadata["location_label"] = f"Page {doc.metadata['display_page']}"

        return non_empty, len(documents), 0

    def _load_docx(self, file_path: str) -> tuple[list[Document], int, int]:
        try:
            word_doc = docx.Document(file_path)
        except Exception as exc:
            raise ValueError(f"Could not parse Word (.docx) document: {exc}") from exc

        section_docs: list[Document] = []
        current_section_index = 1
        current_section_title = ""
        current_lines: list[str] = []
        para_idx = 0
        block_p_start: int | None = None
        block_p_end: int | None = None

        def _flush_section() -> None:
            nonlocal current_lines, block_p_start, block_p_end
            joined = "\n\n".join(ln for ln in current_lines if ln.strip()).strip()
            if not joined:
                current_lines = []
                block_p_start = None
                block_p_end = None
                return
            loc = f"Section {current_section_index}"
            if current_section_title:
                loc = f"{loc} ({current_section_title[:40]})"
            meta: dict[str, Any] = {
                "section_index": current_section_index,
                "section_title": current_section_title or None,
                "paragraph_start": block_p_start or 1,
                "paragraph_end": block_p_end or (block_p_start or 1),
                "location_label": loc,
            }
            section_docs.append(Document(page_content=joined, metadata=meta))
            current_lines = []
            block_p_start = None
            block_p_end = None

        for block in _iter_docx_blocks(word_doc):
            if isinstance(block, Paragraph):
                text = block.text.strip()
                if not text:
                    continue
                para_idx += 1
                if _is_heading_style(block):
                    if current_lines:
                        _flush_section()
                        current_section_index += 1
                    elif current_section_title:
                        current_section_index += 1
                    current_section_title = text[:120]
                    current_lines.append(text)
                    block_p_start = block_p_start or para_idx
                    block_p_end = para_idx
                else:
                    current_lines.append(text)
                    if block_p_start is None:
                        block_p_start = para_idx
                    block_p_end = para_idx
            else:
                tbl_text = _format_table_text(block)
                if tbl_text:
                    para_idx += 1
                    current_lines.append(tbl_text)
                    if block_p_start is None:
                        block_p_start = para_idx
                    block_p_end = para_idx

        _flush_section()

        if not section_docs:
            raise ValueError("Word document (.docx) appears to be empty or contains no extractable text.")

        return section_docs, 0, len(section_docs)

    def process_file(
        self,
        file_path: str,
        file_name: str = "document.pdf",
        *,
        doc_type: DocumentType | None = None,
        document_id: str | None = None,
        file_size: int | None = None,
    ) -> ProcessedDocument:
        """Load, split, and attach complete multi-document metadata to chunks."""
        clean_name = sanitize_file_name(file_name)
        inferred_type: DocumentType = doc_type or (
            "docx" if clean_name.lower().endswith(".docx") else "pdf"
        )
        size = file_size if file_size is not None else (os.path.getsize(file_path) if os.path.exists(file_path) else 0)

        if document_id is None:
            with open(file_path, "rb") as fh:
                document_id = compute_content_document_id(clean_name, fh.read())

        if inferred_type == "docx":
            raw_docs, total_pages, total_sections = self._load_docx(file_path)
        else:
            raw_docs, total_pages, total_sections = self._load_pdf(file_path)

        chunks = [
            c
            for c in self.text_splitter.split_documents(raw_docs)
            if c.page_content and c.page_content.strip()
        ]
        if not chunks:
            raise ValueError(f"Document '{clean_name}' produced no non-empty text chunks.")

        total_chunks = len(chunks)
        for idx, chunk in enumerate(chunks):
            chunk.metadata["document_id"] = document_id
            chunk.metadata["document_name"] = clean_name
            chunk.metadata["source_file"] = clean_name
            chunk.metadata["source"] = clean_name
            chunk.metadata["document_type"] = inferred_type
            chunk.metadata["file_size"] = size
            chunk.metadata["chunk_index"] = idx
            chunk.metadata["total_chunks"] = total_chunks
            chunk.metadata["citation_label"] = format_chunk_citation(chunk.metadata)

        return ProcessedDocument(
            chunks=chunks,
            document_id=document_id,
            file_name=clean_name,
            document_type=inferred_type,
            file_size=size,
            total_chunks=total_chunks,
            total_pages=total_pages,
            total_sections=total_sections,
        )

    def process_uploaded_file(
        self,
        file_content: bytes,
        file_name: str,
        *,
        content_type: str | None = None,
        max_file_size: int | None = None,
        document_id: str | None = None,
    ) -> ProcessedDocument:
        """Validate bytes, write safely to a temporary file, process, and always clean up."""
        clean_name = sanitize_file_name(file_name)
        doc_type = validate_document_bytes(
            file_name=clean_name,
            file_content=file_content,
            content_type=content_type,
            max_file_size=max_file_size,
        )
        doc_id = document_id or compute_content_document_id(clean_name, file_content)

        with tempfile.NamedTemporaryFile(delete=False, suffix=f".{doc_type}") as tmp_file:
            tmp_file.write(file_content)
            tmp_path = tmp_file.name

        try:
            return self.process_file(
                tmp_path,
                clean_name,
                doc_type=doc_type,
                document_id=doc_id,
                file_size=len(file_content),
            )
        finally:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)
