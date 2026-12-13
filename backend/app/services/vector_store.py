"""
Vector Store Service

Manages FAISS vector store for document embeddings and retrieval.
Supports saving and loading the index from disk for persistence.
"""

import json
import logging
import os
from datetime import datetime, timezone
from typing import Any, cast

from langchain_community.embeddings import HuggingFaceEmbeddings
from langchain_community.vectorstores import FAISS
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_openai import OpenAIEmbeddings

from ..config import AIProvider, get_embedding_fallback_chain, get_settings
from .embedding_clients import GeminiEmbeddings, GroqEmbeddings

logger = logging.getLogger(__name__)


class VectorStoreService:
    """
    Service for managing vector store operations.

    Handles:
    - Creating embeddings from documents
    - Building and querying FAISS index
    - Similarity search for retrieval
    - Saving / loading FAISS index to / from disk

    Each ``session_id`` (UUID from ``X-Chat-Session-Id``) uses a separate
    directory under ``faiss_index/sessions/<id>/`` so demo users do not
    overwrite each other's indexes.

    ``create_from_documents`` tries cloud embedding providers in order, then
    falls back to local MiniLM — useful when learning how resilient RAG ingestion
    should behave when keys are missing or rate-limited.
    """

    def __init__(self, session_id: str) -> None:
        self.settings = get_settings()
        self._session_id = session_id.strip()
        self.vectorstore: FAISS | None = None
        self.embeddings: Embeddings | None = None

        # Attempt to load a previously persisted index for this session
        self._try_load_from_disk()

    @staticmethod
    def sessions_directory() -> str:
        """``<backend>/<faiss_persist_dir>/sessions`` (each UUID is a subfolder)."""
        settings = get_settings()
        return os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
            settings.faiss_persist_dir,
            "sessions",
        )

    @staticmethod
    def disk_path_for_session(session_id: str) -> str:
        """Absolute path to the on-disk FAISS directory for a browser session."""
        return os.path.join(
            VectorStoreService.sessions_directory(),
            session_id.strip(),
        )

    def _resolve_api_key(self, provider: AIProvider) -> str | None:
        if provider.name == "openrouter":
            return provider.api_key or self.settings.openrouter_api_key
        if provider.name == "openai":
            return provider.api_key or self.settings.openai_direct_api_key
        if provider.name == "groq":
            return provider.api_key or self.settings.groq_api_key
        if provider.name == "gemini":
            return provider.api_key or self.settings.google_api_key
        if provider.name == "huggingface":
            return provider.api_key or self.settings.hf_api_key
        return provider.api_key

    def _make_local_cpu_embeddings(self, model: str) -> Embeddings:
        """Runs MiniLM (etc.) on CPU via sentence-transformers — no cloud API."""
        mk: dict[str, Any] = {"device": "cpu"}
        return HuggingFaceEmbeddings(model_name=model, model_kwargs=mk)

    def _make_embeddings(self, provider: AIProvider, model: str) -> Embeddings:
        if provider.name == "huggingface":
            key = self._resolve_api_key(provider)
            mk: dict[str, Any] = {"device": "cpu"}
            if key:
                mk["token"] = key
            return HuggingFaceEmbeddings(model_name=model, model_kwargs=mk)
        if provider.name == "groq":
            key = self._resolve_api_key(provider)
            if not key:
                raise ValueError("GROQ_API_KEY missing")
            return GroqEmbeddings(
                api_key=key,
                model=model,
                base_url=provider.base_url.rstrip("/"),
            )
        if provider.name == "gemini":
            key = self._resolve_api_key(provider)
            if not key:
                raise ValueError("GOOGLE_API_KEY missing")
            return GeminiEmbeddings(api_key=key, model=model)
        key = self._resolve_api_key(provider)
        base_url = (
            self.settings.openrouter_api_base
            if provider.name == "openrouter"
            else provider.base_url
        )
        return OpenAIEmbeddings(  # type: ignore[call-arg]
            base_url=base_url,
            model=model,
            api_key=cast(Any, key),
        )

    def _embedding_candidates(self) -> list[tuple[AIProvider, str]]:
        return get_embedding_fallback_chain()

    # ------------------------------------------------------------------
    # FAISS persistence helpers
    # ------------------------------------------------------------------

    def _persist_path(self) -> str:
        return self.disk_path_for_session(self._session_id)

    def _try_load_from_disk(self) -> None:
        """Load a persisted FAISS index if one exists (try each embedding backend)."""
        path = self._persist_path()
        index_file = os.path.join(path, "index.faiss")
        if not os.path.exists(index_file):
            return

        last_error: Exception | None = None
        for provider, model in self._embedding_candidates():
            try:
                emb = self._make_embeddings(provider, model)
                self.vectorstore = FAISS.load_local(
                    path,
                    emb,
                    allow_dangerous_deserialization=True,
                )
                self.embeddings = emb
                logger.info(
                    "Loaded persisted FAISS index from %s (embeddings: %s / %s)",
                    path,
                    provider.name,
                    model,
                )
                return
            except Exception as exc:
                last_error = exc
                logger.debug(
                    "FAISS load with %s / %s failed: %s",
                    provider.name,
                    model,
                    exc,
                )

        try:
            emb = self._make_local_cpu_embeddings(
                "sentence-transformers/all-MiniLM-L6-v2"
            )
            self.vectorstore = FAISS.load_local(
                path,
                emb,
                allow_dangerous_deserialization=True,
            )
            self.embeddings = emb
            logger.info("Loaded persisted FAISS index using local CPU embeddings")
            return
        except Exception as exc:
            logger.debug("Local embedding load failed: %s", exc)

        logger.warning(
            "Could not load persisted FAISS index from %s (last error: %s)",
            path,
            last_error,
        )

    def save_to_disk(self) -> None:
        """Persist the current FAISS index to disk."""
        if self.vectorstore is None:
            return
        path = self._persist_path()
        os.makedirs(path, exist_ok=True)
        self.vectorstore.save_local(path)
        logger.info("Saved FAISS index to %s", path)

    def manifest_path(self) -> str:
        """Per-session JSON manifest path listing all indexed documents."""
        return os.path.join(self._persist_path(), "documents.json")

    def _invalidate_cached_profile(self) -> None:
        """Clear cached Intelligent RAG DocumentProfile whenever the index changes."""
        try:
            from ..intelligent_rag.document_profile import invalidate_session_profile

            invalidate_session_profile(self._session_id, self.profile_path())
        except Exception as exc:
            logger.debug("Profile invalidation skipped: %s", exc)

    def _reconstruct_manifest_from_docstore(self) -> list[dict[str, Any]]:
        """Build document manifest entries from existing FAISS docstore chunks."""
        all_docs = self.get_all_documents()
        if not all_docs:
            return []
        grouped: dict[str, dict[str, Any]] = {}
        for chunk in all_docs:
            meta = chunk.metadata or {}
            doc_name = str(
                meta.get("document_name")
                or meta.get("source_file")
                or os.path.basename(str(meta.get("source") or "document.pdf"))
            ).strip() or "document.pdf"
            doc_id = str(meta.get("document_id") or f"legacy-{doc_name}").strip()
            entry = grouped.get(doc_id)
            if entry is None:
                doc_type = str(
                    meta.get("document_type")
                    or ("docx" if doc_name.lower().endswith(".docx") else "pdf")
                )
                entry = {
                    "document_id": doc_id,
                    "file_name": doc_name,
                    "document_type": doc_type,
                    "file_size": int(meta.get("file_size") or 0),
                    "chunks_created": 0,
                    "total_pages": int(meta.get("total_pages") or 0) or None,
                    "section_count": int(meta.get("section_count") or 0) or None,
                    "status": "indexed",
                    "uploaded_at": datetime.now(timezone.utc).isoformat(),
                }
                grouped[doc_id] = entry
            entry["chunks_created"] += 1
        return list(grouped.values())

    def _load_manifest(self) -> list[dict[str, Any]]:
        path = self.manifest_path()
        if os.path.isfile(path):
            try:
                with open(path, encoding="utf-8") as fh:
                    data = json.load(fh)
                if isinstance(data, list):
                    return [item for item in data if isinstance(item, dict)]
            except Exception as exc:
                logger.warning("Could not read documents manifest at %s: %s", path, exc)
        if self.vectorstore is not None:
            return self._reconstruct_manifest_from_docstore()
        return []

    def _save_manifest(self, entries: list[dict[str, Any]]) -> None:
        path = self.manifest_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = f"{path}.tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(entries, fh, indent=2)
        os.replace(tmp, path)

    def list_documents(self) -> list[dict[str, Any]]:
        """Return metadata for all documents currently indexed in this session."""
        manifest = self._load_manifest()
        if not manifest:
            return []
        chunk_counts: dict[str, int] = {}
        for chunk in self.get_all_documents():
            meta = chunk.metadata or {}
            doc_id = str(meta.get("document_id") or "").strip()
            doc_name = str(meta.get("document_name") or meta.get("source_file") or "").strip()
            key = doc_id or (f"legacy-{doc_name}" if doc_name else "")
            if key:
                chunk_counts[key] = chunk_counts.get(key, 0) + 1
        out: list[dict[str, Any]] = []
        for entry in manifest:
            item = dict(entry)
            did = str(item.get("document_id") or "")
            if did and did in chunk_counts:
                item["chunks_created"] = chunk_counts[did]
            out.append(item)
        return out

    def total_chunk_count(self) -> int:
        """Total number of indexed chunks currently stored for this session."""
        return len(self.get_all_documents())

    # ------------------------------------------------------------------
    # Core operations
    # ------------------------------------------------------------------

    def _build_faiss_with_fallback(
        self, documents: list[Document]
    ) -> tuple[FAISS, Embeddings]:
        """Try configured cloud embedding providers then local MiniLM fallback."""
        candidates = self._embedding_candidates()
        if not candidates:
            raise ValueError(
                "No embedding provider configured. Set at least one of: "
                "OPENROUTER_API_KEY, GOOGLE_API_KEY, HF_API_KEY, "
                "or OPENAI_DIRECT_API_KEY (with EMBEDDING_OPENAI_DIRECT=true)."
            )

        last_error: Exception | None = None
        for provider, model in candidates:
            try:
                emb = self._make_embeddings(provider, model)
                store = FAISS.from_documents(documents, emb)
                logger.info(
                    "Vector index built with embeddings: %s / %s",
                    provider.name,
                    model,
                )
                return store, emb
            except Exception as exc:
                last_error = exc
                logger.warning(
                    "Embedding attempt failed (%s / %s): %s",
                    provider.name,
                    model,
                    exc,
                    exc_info=logger.isEnabledFor(logging.DEBUG),
                )

        try:
            emb = self._make_local_cpu_embeddings(
                "sentence-transformers/all-MiniLM-L6-v2"
            )
            store = FAISS.from_documents(documents, emb)
            logger.info("Vector index built with local CPU embeddings (MiniLM)")
            return store, emb
        except Exception as exc:
            last_error = exc
            logger.warning("Local CPU embedding fallback failed: %s", exc)

        err = last_error
        detail = f"{type(err).__name__}: {err!r}" if err else "unknown"
        raise RuntimeError(
            f"All embedding providers failed. Last error: {detail}"
        ) from err

    def create_from_documents(self, documents: list[Document]) -> int:
        """Create (replace) vector store from document chunks and persist to disk."""
        if not documents:
            raise ValueError("Cannot create vector store from an empty document list.")
        store, emb = self._build_faiss_with_fallback(documents)
        self.vectorstore = store
        self.embeddings = emb
        self.save_to_disk()
        self._save_manifest(self._reconstruct_manifest_from_docstore())
        self._invalidate_cached_profile()
        return len(documents)

    def add_documents(
        self,
        documents: list[Document],
        document_meta: dict[str, Any] | None = None,
    ) -> tuple[int, dict[str, Any]]:
        """Append chunks for a document to the session's FAISS index without overwriting existing docs."""
        if not documents:
            raise ValueError("Cannot index a document with zero extracted chunks.")

        first_meta = documents[0].metadata or {}
        doc_name = str(
            (document_meta or {}).get("file_name")
            or first_meta.get("document_name")
            or first_meta.get("source_file")
            or "document"
        ).strip()
        doc_id = str(
            (document_meta or {}).get("document_id")
            or first_meta.get("document_id")
            or f"doc-{doc_name}"
        ).strip()
        doc_type = str(
            (document_meta or {}).get("document_type")
            or first_meta.get("document_type")
            or ("docx" if doc_name.lower().endswith(".docx") else "pdf")
        ).strip()

        for chunk in documents:
            if chunk.metadata is None:
                chunk.metadata = {}
            chunk.metadata.setdefault("document_id", doc_id)
            chunk.metadata.setdefault("document_name", doc_name)
            chunk.metadata.setdefault("document_type", doc_type)

        if self.vectorstore is None or self.embeddings is None:
            store, emb = self._build_faiss_with_fallback(documents)
            self.vectorstore = store
            self.embeddings = emb
        else:
            existing_docs = self.get_all_documents()
            remaining_other = [
                d for d in existing_docs if str(d.metadata.get("document_id") or "") != doc_id
            ]
            if len(remaining_other) != len(existing_docs):
                rebuilt_docs = remaining_other + documents
                try:
                    self.vectorstore = FAISS.from_documents(rebuilt_docs, self.embeddings)
                except Exception:
                    self.vectorstore, self.embeddings = self._build_faiss_with_fallback(rebuilt_docs)
            else:
                try:
                    self.vectorstore.add_documents(documents)
                except Exception as exc:
                    logger.warning(
                        "Incremental FAISS add failed (%s); rebuilding index across %d existing + %d new chunks",
                        exc,
                        len(existing_docs),
                        len(documents),
                    )
                    rebuilt_docs = existing_docs + documents
                    self.vectorstore, self.embeddings = self._build_faiss_with_fallback(rebuilt_docs)

        entry: dict[str, Any] = {
            "document_id": doc_id,
            "file_name": doc_name,
            "document_type": doc_type,
            "file_size": int((document_meta or {}).get("file_size") or first_meta.get("file_size") or 0),
            "chunks_created": len(documents),
            "total_pages": (document_meta or {}).get("total_pages"),
            "section_count": (document_meta or {}).get("section_count"),
            "status": "indexed",
            "uploaded_at": datetime.now(timezone.utc).isoformat(),
        }

        manifest = [m for m in self._load_manifest() if str(m.get("document_id") or "") != doc_id]
        manifest.append(entry)
        self.save_to_disk()
        self._save_manifest(manifest)
        self._invalidate_cached_profile()
        return len(documents), entry

    def remove_document(self, document_id: str) -> dict[str, Any] | None:
        """Remove a document and rebuild the FAISS index from the remaining documents."""
        target_id = document_id.strip()
        if not target_id:
            return None

        manifest = self._load_manifest()
        removed_entry = next(
            (m for m in manifest if str(m.get("document_id") or "") == target_id),
            None,
        )
        all_docs = self.get_all_documents()
        remaining_docs: list[Document] = []
        removed_chunks = 0
        for doc in all_docs:
            meta = doc.metadata or {}
            chunk_doc_id = str(meta.get("document_id") or "").strip()
            fallback_id = f"legacy-{str(meta.get('document_name') or meta.get('source_file') or '').strip()}"
            if chunk_doc_id == target_id or (not chunk_doc_id and fallback_id == target_id):
                removed_chunks += 1
            else:
                remaining_docs.append(doc)

        if removed_entry is None and removed_chunks == 0:
            return None

        new_manifest = [m for m in manifest if str(m.get("document_id") or "") != target_id]

        if not remaining_docs:
            self.clear_all_documents()
            return {
                "document_id": target_id,
                "file_name": (removed_entry or {}).get("file_name") or target_id,
                "removed_chunks": removed_chunks,
                "remaining_documents": 0,
                "remaining_chunks": 0,
            }

        if self.embeddings is not None:
            try:
                self.vectorstore = FAISS.from_documents(remaining_docs, self.embeddings)
            except Exception:
                self.vectorstore, self.embeddings = self._build_faiss_with_fallback(remaining_docs)
        else:
            self.vectorstore, self.embeddings = self._build_faiss_with_fallback(remaining_docs)

        self.save_to_disk()
        self._save_manifest(new_manifest)
        self._invalidate_cached_profile()
        return {
            "document_id": target_id,
            "file_name": (removed_entry or {}).get("file_name") or target_id,
            "removed_chunks": removed_chunks,
            "remaining_documents": len(new_manifest),
            "remaining_chunks": len(remaining_docs),
        }

    def clear_all_documents(self) -> None:
        """Delete all indexed documents, FAISS artifacts, and cached profiles for this session."""
        self.vectorstore = None
        self.embeddings = None
        persist_dir = self._persist_path()
        for fname in ("index.faiss", "index.pkl", "documents.json", "document_profile.json"):
            fpath = os.path.join(persist_dir, fname)
            if os.path.isfile(fpath):
                try:
                    os.remove(fpath)
                except OSError as exc:
                    logger.debug("Could not remove %s: %s", fpath, exc)
        self._invalidate_cached_profile()

    def similarity_search(self, query: str, k: int | None = None) -> list[Document]:
        """Search for similar documents across the session knowledge base."""
        if self.vectorstore is None:
            raise ValueError("Vector store not initialized. Upload a document first.")
        k = k or self.settings.retrieval_k
        return self.vectorstore.similarity_search(query, k=k)

    def similarity_search_diverse(self, query: str, k: int | None = None) -> list[Document]:
        """Multi-document aware search ensuring all uploaded documents can contribute evidence."""
        if self.vectorstore is None:
            raise ValueError("Vector store not initialized. Upload a document first.")
        target_k = k or self.settings.retrieval_k
        doc_entries = self.list_documents()
        if len(doc_entries) <= 1:
            return self.similarity_search(query, k=target_k)

        pool_k = max(target_k * 4, len(doc_entries) * 4, 16)
        pool = self.vectorstore.similarity_search(query, k=pool_k)
        if len(pool) <= target_k:
            return pool

        selected: list[Document] = []
        selected_indices: set[int] = set()
        seen_doc_keys: set[str] = set()

        for idx, doc in enumerate(pool):
            doc_key = str(
                doc.metadata.get("document_id")
                or doc.metadata.get("document_name")
                or doc.metadata.get("source_file")
                or ""
            )
            if doc_key and doc_key not in seen_doc_keys:
                seen_doc_keys.add(doc_key)
                selected.append(doc)
                selected_indices.add(idx)
                if len(selected) >= target_k:
                    return selected

        for idx, doc in enumerate(pool):
            if idx in selected_indices:
                continue
            selected.append(doc)
            if len(selected) >= target_k:
                break
        return selected

    def similarity_search_with_score(
        self, query: str, k: int | None = None
    ) -> list[tuple[Document, float]]:
        """Search for similar documents returning ``(Document, raw_faiss_score)``."""
        if self.vectorstore is None:
            raise ValueError("Vector store not initialized. Upload a document first.")
        k = k or self.settings.retrieval_k
        return self.vectorstore.similarity_search_with_score(query, k=k)

    def get_all_documents(self) -> list[Document]:
        """Return all indexed chunks in deterministic document order without re-embedding."""
        if self.vectorstore is None:
            return []
        docstore_dict = getattr(self.vectorstore.docstore, "_dict", None)
        if not isinstance(docstore_dict, dict):
            return []
        docs = [d for d in docstore_dict.values() if isinstance(d, Document)]
        docs.sort(
            key=lambda d: (
                str(d.metadata.get("document_name") or d.metadata.get("source_file") or ""),
                int(d.metadata.get("page", 0))
                if str(d.metadata.get("page", "")).isdigit()
                else 0,
                int(d.metadata.get("section_index", 0))
                if str(d.metadata.get("section_index", "")).isdigit()
                else 0,
                int(d.metadata.get("chunk_index", 0))
                if str(d.metadata.get("chunk_index", "")).isdigit()
                else 0,
            )
        )
        return docs

    def embed_query(self, text: str) -> list[float] | None:
        """Compute an embedding vector using the active index's embedding model."""
        if self.embeddings is None:
            return None
        try:
            return self.embeddings.embed_query(text)
        except Exception as exc:
            logger.debug("embed_query failed: %s", exc)
            return None

    def embed_documents(self, texts: list[str]) -> list[list[float]] | None:
        """Compute embedding vectors for candidate texts using the active embedding model."""
        if self.embeddings is None or not texts:
            return None
        try:
            return self.embeddings.embed_documents(texts)
        except Exception as exc:
            logger.debug("embed_documents failed: %s", exc)
            return None

    def profile_path(self) -> str:
        """Per-session JSON file path for cached Intelligent RAG document profile."""
        return os.path.join(self._persist_path(), "document_profile.json")

    @property
    def session_id(self) -> str:
        return self._session_id

    def get_retriever(self, k: int | None = None):
        """Get a retriever for use in chains."""
        if self.vectorstore is None:
            raise ValueError("Vector store not initialized. Upload a PDF first.")
        k = k or self.settings.retrieval_k
        return self.vectorstore.as_retriever(search_kwargs={"k": k})

    @property
    def is_ready(self) -> bool:
        """Check if the vector store is ready for queries."""
        return self.vectorstore is not None

    def clear(self) -> None:
        """Clear the current vector store."""
        self.vectorstore = None
        self.embeddings = None
