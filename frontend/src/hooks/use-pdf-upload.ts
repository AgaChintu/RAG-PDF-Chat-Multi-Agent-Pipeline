/**
 * usePDFUpload Hook
 * 
 * Custom hook for managing PDF upload state and operations.
 * Handles file upload, progress tracking, and error states.
 * 
 * Usage:
 * const { isUploading, isLoaded, uploadPDF, reset } = usePDFUpload();
 *
 * ``reset`` clears client state only — it does not delete server FAISS files;
 * use a new browser session id if you need a fresh server index.
 */

import * as React from "react";
import { api, ApiError } from "@/lib/api";
import type {
  DocumentUploadItemResult,
  IndexedDocumentInfo,
  UploadResponse,
} from "@/types";

interface PDFUploadState {
  isUploading: boolean;
  isLoaded: boolean;
  fileName: string | null;
  chunksCreated: number | null;
  documents: IndexedDocumentInfo[];
  totalSessionChunks: number;
  lastUploadResults: DocumentUploadItemResult[];
  isRemovingId: string | null;
  error: string | null;
}

interface UsePDFUploadReturn extends PDFUploadState {
  uploadPDF: (file: File) => Promise<void>;
  uploadDocuments: (files: File[], replace?: boolean) => Promise<UploadResponse | null>;
  loadDocuments: () => Promise<void>;
  removeDocument: (documentId: string) => Promise<void>;
  clearAllDocuments: () => Promise<void>;
  reset: () => void;
}

const initialState: PDFUploadState = {
  isUploading: false,
  isLoaded: false,
  fileName: null,
  chunksCreated: null,
  documents: [],
  totalSessionChunks: 0,
  lastUploadResults: [],
  isRemovingId: null,
  error: null,
};

function summarizeDocumentNames(docs: IndexedDocumentInfo[]): string | null {
  if (docs.length === 0) return null;
  if (docs.length === 1) return docs[0].file_name;
  return `${docs.length} documents (${docs
    .slice(0, 2)
    .map((d) => d.file_name)
    .join(", ")}${docs.length > 2 ? ", …" : ""})`;
}

/**
 * Hook for single & multi-document upload + session knowledge base management.
 */
export function usePDFUpload(): UsePDFUploadReturn {
  const [state, setState] = React.useState<PDFUploadState>(initialState);

  const loadDocuments = React.useCallback(async () => {
    try {
      const res = await api.getDocuments();
      const docs = res.documents ?? [];
      const totalChunks = res.total_chunks ?? 0;
      setState((prev) => ({
        ...prev,
        isLoaded: docs.length > 0 && totalChunks > 0,
        documents: docs,
        totalSessionChunks: totalChunks,
        fileName: summarizeDocumentNames(docs),
        chunksCreated: docs.length > 0 ? totalChunks : null,
      }));
    } catch {
      /* Ignore initial load errors when backend is starting or unreachable */
    }
  }, []);

  const uploadDocuments = React.useCallback(
    async (files: File[], replace = false): Promise<UploadResponse | null> => {
      if (files.length === 0) return null;
      setState((prev) => ({
        ...prev,
        isUploading: true,
        error: null,
      }));

      try {
        const response = await api.uploadDocuments(files, replace);
        const sessionDocs = response.session_documents ?? [];
        const totalChunks =
          response.total_session_chunks ?? response.chunks_created;

        setState({
          isUploading: false,
          isLoaded: sessionDocs.length > 0 || totalChunks > 0,
          fileName:
            summarizeDocumentNames(sessionDocs) ??
            response.file_name ??
            files[0].name,
          chunksCreated: totalChunks,
          documents: sessionDocs,
          totalSessionChunks: totalChunks,
          lastUploadResults: response.documents ?? [],
          isRemovingId: null,
          error: null,
        });
        return response;
      } catch (error) {
        const message =
          error instanceof ApiError
            ? error.detail
            : "Failed to upload documents. Please try again.";

        setState((prev) => ({
          ...prev,
          isUploading: false,
          error: message,
        }));
        return null;
      }
    },
    [],
  );

  const uploadPDF = React.useCallback(
    async (file: File) => {
      await uploadDocuments([file]);
    },
    [uploadDocuments],
  );

  const removeDocument = React.useCallback(async (documentId: string) => {
    setState((prev) => ({ ...prev, isRemovingId: documentId, error: null }));
    try {
      const res = await api.deleteDocument(documentId);
      const remaining = res.documents ?? [];
      setState((prev) => ({
        ...prev,
        isLoaded: remaining.length > 0 && res.remaining_chunks > 0,
        documents: remaining,
        totalSessionChunks: res.remaining_chunks,
        fileName: summarizeDocumentNames(remaining),
        chunksCreated: remaining.length > 0 ? res.remaining_chunks : null,
        lastUploadResults: [],
        isRemovingId: null,
        error: null,
      }));
    } catch (error) {
      const message =
        error instanceof ApiError
          ? error.detail
          : "Failed to remove document from knowledge base.";
      setState((prev) => ({ ...prev, isRemovingId: null, error: message }));
    }
  }, []);

  const clearAllDocuments = React.useCallback(async () => {
    setState((prev) => ({ ...prev, isRemovingId: "__all__", error: null }));
    try {
      await api.clearDocuments();
      setState(initialState);
    } catch (error) {
      const message =
        error instanceof ApiError
          ? error.detail
          : "Failed to clear documents from knowledge base.";
      setState((prev) => ({ ...prev, isRemovingId: null, error: message }));
    }
  }, []);

  const reset = React.useCallback(() => {
    setState(initialState);
  }, []);

  return {
    ...state,
    uploadPDF,
    uploadDocuments,
    loadDocuments,
    removeDocument,
    clearAllDocuments,
    reset,
  };
}
