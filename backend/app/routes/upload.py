"""
Upload Routes

Endpoints for PDF upload and processing.

Learning notes:
    - ``require_session_id`` validates the ``X-Chat-Session-Id`` header (UUID v4).
      Without it, the API cannot know which on-disk FAISS folder to use.
    - ``check_upload_rate_limit`` protects expensive embedding + index work.
    - ``GET /status`` shares the same session dependency so the UI can poll readiness.
"""


from typing import Annotated

from fastapi import APIRouter, Depends, File, Header, HTTPException, Query, UploadFile

from ..config import get_settings
from ..intelligent_rag.document_profile import DocumentProfileService
from ..models import (
    DeleteDocumentResponse,
    DocumentUploadItemResult,
    IndexedDocumentInfo,
    SessionDocumentsResponse,
    StatusResponse,
    UploadResponse,
)
from ..services.ip_rate_limit import check_upload_rate_limit
from ..services.llm_service import LLMService
from ..services.pdf_processor import PDFProcessor
from ..services.session_vector_registry import SessionVectorRegistry, is_valid_session_id
from ..services.usage_counters import increment_pdf_uploads
from ..services.vector_store import VectorStoreService

router = APIRouter(tags=["Upload"])

# Global services (initialized in main.py and injected)
_pdf_processor: PDFProcessor | None = None
_vector_registry: SessionVectorRegistry | None = None


def get_pdf_processor() -> PDFProcessor:
    """Dependency to get PDF processor."""
    global _pdf_processor
    if _pdf_processor is None:
        _pdf_processor = PDFProcessor()
    return _pdf_processor


def get_vector_registry() -> SessionVectorRegistry:
    global _vector_registry
    if _vector_registry is None:
        raise RuntimeError("SessionVectorRegistry not initialized")
    return _vector_registry


def require_session_id(
    x_chat_session_id: Annotated[str | None, Header()] = None,
) -> str:
    """Anonymous browser session (UUID). No auth — isolates FAISS per tab/device."""
    # Header is user-controlled input; always normalize + validate before use.
    sid = (x_chat_session_id or "").strip()
    if not sid or not is_valid_session_id(sid):
        raise HTTPException(
            status_code=400,
            detail="Missing or invalid X-Chat-Session-Id header (send a UUID v4).",
        )
    return sid


def get_vector_service(
    session_id: Annotated[str, Depends(require_session_id)],
) -> VectorStoreService:
    # Registry returns a cached VectorStoreService or constructs + loads from disk for this UUID.
    # This keeps each anonymous browser isolated without account auth.
    return get_vector_registry().get_or_create(session_id)


def set_services(pdf_processor: PDFProcessor, vector_registry: SessionVectorRegistry):
    """Set global services from main app."""
    global _pdf_processor, _vector_registry
    _pdf_processor = pdf_processor
    _vector_registry = vector_registry


def _build_session_documents_list(
    vector_service: VectorStoreService,
) -> list[IndexedDocumentInfo]:
    """Convert raw vector store manifest entries into Pydantic models."""
    return [IndexedDocumentInfo(**entry) for entry in vector_service.list_documents()]


@router.post("/upload", response_model=UploadResponse)
async def upload_documents(
    files: list[UploadFile] | None = File(default=None),
    file: UploadFile | None = File(default=None),
    replace: bool = Query(
        default=False,
        description="When true, replaces existing session documents before indexing.",
    ),
    _: None = Depends(check_upload_rate_limit),
    pdf_processor: PDFProcessor = Depends(get_pdf_processor),
    vector_service: VectorStoreService = Depends(get_vector_service),
):
    """
    Upload and process one or more PDF / DOCX files.

    Each file is validated individually (extension, MIME header, size, magic bytes),
    extracted into text chunks with document-level metadata, and added to the
    session's FAISS index without overwriting earlier documents unless ``replace=true``.
    """
    settings = get_settings()
    uploaded_files: list[UploadFile] = []
    if files:
        uploaded_files.extend(files)
    if file is not None:
        uploaded_files.append(file)

    if not uploaded_files:
        raise HTTPException(
            status_code=400,
            detail="No files provided. Upload one or more .pdf or .docx documents.",
        )

    if len(uploaded_files) > settings.max_files_per_upload:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Too many files submitted ({len(uploaded_files)}). "
                f"Maximum allowed per request is {settings.max_files_per_upload}."
            ),
        )

    if replace:
        vector_service.clear_all_documents()

    results: list[DocumentUploadItemResult] = []
    succeeded: list[DocumentUploadItemResult] = []

    for upload in uploaded_files:
        fname = (upload.filename or "").strip() or "document"
        file_size = 0
        try:
            contents = await upload.read()
            file_size = len(contents)
            processed = pdf_processor.process_uploaded_file(
                contents,
                fname,
                content_type=upload.content_type,
                max_file_size=settings.max_file_size,
            )
            doc_meta = {
                "document_id": processed.document_id,
                "file_name": processed.file_name,
                "document_type": processed.document_type,
                "file_size": processed.file_size,
                "total_pages": processed.total_pages if processed.document_type == "pdf" else None,
                "section_count": processed.section_count if processed.document_type == "docx" else None,
            }
            chunks_added, entry = vector_service.add_documents(
                processed.chunks,
                document_meta=doc_meta,
            )
            item = DocumentUploadItemResult(
                file_name=str(entry.get("file_name") or processed.file_name),
                document_id=str(entry.get("document_id") or processed.document_id),
                document_type=str(entry.get("document_type") or processed.document_type),
                file_size=file_size,
                chunks_created=chunks_added,
                total_pages=entry.get("total_pages"),
                section_count=entry.get("section_count"),
                status="success",
            )
            results.append(item)
            succeeded.append(item)
        except ValueError as exc:
            results.append(
                DocumentUploadItemResult(
                    file_name=fname,
                    file_size=file_size,
                    chunks_created=0,
                    status="failed",
                    error=str(exc),
                )
            )
        except Exception as exc:
            results.append(
                DocumentUploadItemResult(
                    file_name=fname,
                    file_size=file_size,
                    chunks_created=0,
                    status="failed",
                    error=f"Processing failed: {exc}",
                )
            )

    if not succeeded:
        if len(results) == 1:
            raise HTTPException(
                status_code=400,
                detail=results[0].error or "Failed to process uploaded document.",
            )
        reasons = "; ".join(f"{r.file_name}: {r.error}" for r in results)
        raise HTTPException(
            status_code=400,
            detail=f"All uploaded files failed validation or extraction ({reasons}).",
        )

    doc_profile = None
    try:
        doc_profile, _ = DocumentProfileService(LLMService()).get_or_build_profile(
            vector_service=vector_service,
            allow_llm=True,
        )
    except Exception:
        doc_profile = None

    increment_pdf_uploads()

    session_docs = _build_session_documents_list(vector_service)
    total_chunks_added = sum(item.chunks_created for item in succeeded)
    failed_count = len(results) - len(succeeded)
    total_session_chunks = vector_service.total_chunk_count()

    if len(succeeded) == 1 and failed_count == 0:
        summary_message = f"Successfully processed '{succeeded[0].file_name}'"
        summary_file_name = succeeded[0].file_name
    else:
        summary_message = (
            f"Processed {len(succeeded)} of {len(results)} document(s) "
            f"({total_chunks_added} chunks added"
            + (f", {failed_count} failed" if failed_count else "")
            + ")."
        )
        summary_file_name = ", ".join(item.file_name for item in succeeded)

    return UploadResponse(
        message=summary_message,
        chunks_created=total_chunks_added,
        file_name=summary_file_name,
        document_profile=doc_profile,
        total_files_submitted=len(results),
        successful_files=len(succeeded),
        failed_files=failed_count,
        total_session_chunks=total_session_chunks,
        documents=results,
        session_documents=session_docs,
    )


@router.get("/documents", response_model=SessionDocumentsResponse)
async def list_session_documents(
    vector_service: VectorStoreService = Depends(get_vector_service),
):
    """List all indexed PDF/DOCX documents for the current browser session."""
    docs = _build_session_documents_list(vector_service)
    return SessionDocumentsResponse(
        documents=docs,
        total_documents=len(docs),
        total_chunks=vector_service.total_chunk_count(),
    )


@router.delete("/documents/{document_id}", response_model=DeleteDocumentResponse)
async def remove_session_document(
    document_id: str,
    vector_service: VectorStoreService = Depends(get_vector_service),
):
    """Remove a single document from this session and rebuild the FAISS index cleanly."""
    removed = vector_service.remove_document(document_id)
    if removed is None:
        raise HTTPException(
            status_code=404,
            detail=f"Document '{document_id}' was not found in this session.",
        )
    remaining = _build_session_documents_list(vector_service)
    return DeleteDocumentResponse(
        message=f"Removed '{removed['file_name']}' and rebuilt knowledge base.",
        document_id=str(removed["document_id"]),
        file_name=str(removed["file_name"]),
        removed_chunks=int(removed["removed_chunks"]),
        remaining_documents=int(removed["remaining_documents"]),
        remaining_chunks=int(removed["remaining_chunks"]),
        documents=remaining,
    )


@router.delete("/documents", response_model=SessionDocumentsResponse)
async def clear_session_documents(
    vector_service: VectorStoreService = Depends(get_vector_service),
):
    """Clear all documents from the active session's knowledge base."""
    vector_service.clear_all_documents()
    return SessionDocumentsResponse(documents=[], total_documents=0, total_chunks=0)


@router.get("/status", response_model=StatusResponse)
async def get_status(
    vector_service: VectorStoreService = Depends(get_vector_service),
):
    """
    Get current system status for this browser session.

    Checks if one or more documents are loaded and ready for queries.
    """
    settings = get_settings()
    is_ready = vector_service.is_ready
    docs = vector_service.list_documents() if is_ready else []
    total_chunks = vector_service.total_chunk_count() if is_ready else 0
    doc_count = len(docs) if docs else (1 if is_ready else 0)

    return StatusResponse(
        status="ready" if is_ready else "waiting",
        message=(
            f"{doc_count} document(s) loaded ({total_chunks} chunks) and ready for questions"
            if is_ready
            else "No documents loaded. Please upload a PDF or Word (.docx) document first."
        ),
        pdf_loaded=is_ready,
        documents_loaded=doc_count,
        total_chunks=total_chunks,
        model=settings.default_model,
    )
