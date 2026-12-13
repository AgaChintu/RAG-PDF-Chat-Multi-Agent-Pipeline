/**
 * PDFUpload Component (Multi-Document PDF + Word DOCX Uploader & Knowledge Base Manager)
 *
 * Supports:
 * - Single or simultaneous multi-file upload (.pdf and .docx)
 * - Drag-and-drop & file picker staging queue
 * - Duplicate prevention and client-side format/size validation
 * - Distinct PDF & Word (.docx) visual badges
 * - Partial failure reporting & active session document collection manager
 * - Per-document removal (triggers backend FAISS rebuild)
 */

import * as React from "react";
import { motion, AnimatePresence } from "framer-motion";
import {
  Upload,
  FileText,
  FileType2,
  CheckCircle,
  AlertCircle,
  X,
  File,
  Check,
  Loader2,
  ChevronDown,
  ChevronUp,
  Plus,
  Trash2,
  FolderOpen,
} from "lucide-react";
import {
  cn,
  getDocumentType,
  formatFileSize,
} from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { GlassCard } from "@/components/ui/glass-card";
import { Spinner } from "@/components/ui/spinner";
import { MAX_FILES_PER_UPLOAD, MAX_FILE_SIZE } from "@/lib/constants";
import type {
  DocumentUploadItemResult,
  IndexedDocumentInfo,
  UploadResponse,
} from "@/types";

const PIPELINE_STEPS = [
  {
    id: 1,
    label: "Validate files & signatures",
    detail: "Verify extension, MIME type, size, and PDF/DOCX structure",
  },
  {
    id: 2,
    label: "Extract text & structure",
    detail: "Extract PDF pages and Word (.docx) sections/tables",
  },
  {
    id: 3,
    label: "Semantic chunking",
    detail: "Split into overlapping source-tracked segments",
  },
  {
    id: 4,
    label: "Embedding pass",
    detail: "Vectorize chunks for multi-document similarity search",
  },
  {
    id: 5,
    label: "Update FAISS index",
    detail: "Persist unified session index and document manifest",
  },
  {
    id: 6,
    label: "Build document profile",
    detail: "Refresh session profile and source citation metadata",
  },
] as const;

export interface PDFUploadProps {
  /** Legacy single-file upload callback */
  onUpload: (file: File) => Promise<void>;
  /** Multi-document upload callback */
  onUploadMultiple?: (
    files: File[],
    replace?: boolean,
  ) => Promise<UploadResponse | null>;
  /** Currently uploading state */
  isUploading: boolean;
  /** Whether at least one document is currently loaded */
  isLoaded: boolean;
  /** Summary label for active loaded document(s) */
  fileName?: string;
  /** Total indexed chunks in session */
  chunksCreated?: number;
  /** List of currently indexed documents in the session */
  documents?: IndexedDocumentInfo[];
  /** Per-file results from the most recent upload batch */
  lastUploadResults?: DocumentUploadItemResult[];
  /** Currently removing document_id or "__all__" */
  isRemovingId?: string | null;
  /** Remove one document from session FAISS index */
  onRemoveDocument?: (documentId: string) => Promise<void>;
  /** Clear all documents from session FAISS index */
  onClearAllDocuments?: () => Promise<void>;
  /** Error message to display */
  error?: string | null;
  /** Reset client upload state */
  onReset?: () => void;
  /** Whether the full drag-drop area is expanded */
  isExpanded?: boolean;
  /** Toggle expand/collapse of the upload area */
  onToggleExpand?: () => void;
}

function DocumentTypeBadge({ type }: { type: "pdf" | "docx" | string }) {
  const isDocx = String(type).toLowerCase() === "docx";
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-md px-2.5 py-0.5 text-sm font-bold uppercase tracking-wide border shrink-0",
        isDocx
          ? "bg-blue-50 text-[#1D4ED8] border-blue-200"
          : "bg-rose-50 text-rose-700 border-rose-200",
      )}
    >
      {isDocx ? (
        <FileType2 className="w-4 h-4" />
      ) : (
        <FileText className="w-4 h-4" />
      )}
      {isDocx ? "DOCX" : "PDF"}
    </span>
  );
}

export function PDFUpload({
  onUpload,
  onUploadMultiple,
  isUploading,
  isLoaded,
  fileName,
  chunksCreated,
  documents = [],
  lastUploadResults = [],
  isRemovingId = null,
  onRemoveDocument,
  onClearAllDocuments,
  error,
  onReset,
  isExpanded = true,
  onToggleExpand,
}: PDFUploadProps) {
  const [isDragOver, setIsDragOver] = React.useState(false);
  const [validationError, setValidationError] = React.useState<string | null>(
    null,
  );
  const [stagedFiles, setStagedFiles] = React.useState<File[]>([]);
  const [showAddMoreZone, setShowAddMoreZone] = React.useState(false);
  const [completedSteps, setCompletedSteps] = React.useState(0);
  const fileInputRef = React.useRef<HTMLInputElement>(null);

  React.useEffect(() => {
    if (!isUploading) {
      setCompletedSteps(0);
      return;
    }
    setCompletedSteps(0);
    const interval = window.setInterval(() => {
      setCompletedSteps((c) => (c >= PIPELINE_STEPS.length ? c : c + 1));
    }, 380);
    return () => window.clearInterval(interval);
  }, [isUploading]);

  const stageIncomingFiles = React.useCallback(
    (incoming: FileList | File[]) => {
      const list = Array.from(incoming);
      if (list.length === 0) return;

      const errors: string[] = [];
      const nextValid: File[] = [];
      const existingKeys = new Set(
        stagedFiles.map((f) => `${f.name.toLowerCase()}::${f.size}`),
      );
      const indexedNames = new Set(
        documents.map((d) => d.file_name.toLowerCase()),
      );

      for (const f of list) {
        const docType = getDocumentType(f);
        if (!docType) {
          const isLegacyDoc = f.name.toLowerCase().endsWith(".doc");
          errors.push(
            isLegacyDoc
              ? `'${f.name}': Legacy .doc format is not supported (please save as .docx or .pdf).`
              : `'${f.name}': Unsupported format. Only .pdf and .docx files are allowed.`,
          );
          continue;
        }
        if (f.size === 0) {
          errors.push(`'${f.name}': File is empty (0 bytes).`);
          continue;
        }
        if (f.size > MAX_FILE_SIZE) {
          errors.push(
            `'${f.name}': Exceeds ${formatFileSize(MAX_FILE_SIZE)} limit.`,
          );
          continue;
        }
        const key = `${f.name.toLowerCase()}::${f.size}`;
        if (existingKeys.has(key)) {
          errors.push(`'${f.name}' is already in the upload queue.`);
          continue;
        }
        if (stagedFiles.length + nextValid.length >= MAX_FILES_PER_UPLOAD) {
          errors.push(
            `Maximum ${MAX_FILES_PER_UPLOAD} files per upload batch reached.`,
          );
          break;
        }
        if (indexedNames.has(f.name.toLowerCase())) {
          // Allow queuing if intentional update, just avoid duplicate queue entries
          existingKeys.add(key);
        } else {
          existingKeys.add(key);
        }
        nextValid.push(f);
      }

      if (errors.length > 0) {
        setValidationError(errors.join(" "));
      } else {
        setValidationError(null);
      }

      if (nextValid.length > 0) {
        setStagedFiles((prev) => [...prev, ...nextValid]);
      }
    },
    [stagedFiles, documents],
  );

  const handleUploadStaged = React.useCallback(async () => {
    if (stagedFiles.length === 0 || isUploading) return;
    setValidationError(null);
    const toUpload = stagedFiles;
    if (onUploadMultiple) {
      const res = await onUploadMultiple(toUpload, false);
      if (res) {
        setStagedFiles([]);
        setShowAddMoreZone(false);
      }
    } else {
      await onUpload(toUpload[0]);
      setStagedFiles([]);
      setShowAddMoreZone(false);
    }
  }, [stagedFiles, isUploading, onUploadMultiple, onUpload]);

  const handleRemoveStagedFile = (idx: number) => {
    setStagedFiles((prev) => prev.filter((_, i) => i !== idx));
    setValidationError(null);
  };

  const handleClearStaged = () => {
    setStagedFiles([]);
    setValidationError(null);
  };

  const handleInputChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files.length > 0) {
      stageIncomingFiles(e.target.files);
    }
    e.target.value = "";
  };

  const handleDragOver = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDragOver(true);
  };

  const handleDragLeave = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDragOver(false);
  };

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDragOver(false);
    if (e.dataTransfer.files && e.dataTransfer.files.length > 0) {
      stageIncomingFiles(e.dataTransfer.files);
    }
  };

  const handleClick = () => {
    fileInputRef.current?.click();
  };

  const displayError = error || validationError;
  const failedBatchItems = lastUploadResults.filter(
    (item) => item.status === "failed",
  );
  const effectiveChunks =
    chunksCreated ??
    documents.reduce((sum, doc) => sum + (doc.chunks_created || 0), 0);

  const renderStagedQueue = () => {
    if (stagedFiles.length === 0) return null;
    return (
      <div className="mt-4 rounded-xl border border-blue-200 bg-blue-50/40 p-4">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div>
            <p className="text-lg font-bold text-[#111827]">
              Selected Documents ({stagedFiles.length})
            </p>
            <p className="text-base text-[#374151]">
              Review files below, remove any unwanted items, or add more before indexing.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={handleClick}
              disabled={isUploading}
            >
              <Plus className="mr-1.5 h-4 w-4" />
              Add Files
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={handleClearStaged}
              disabled={isUploading}
            >
              Clear All
            </Button>
          </div>
        </div>

        <ul className="space-y-2 max-h-60 overflow-y-auto pr-1">
          {stagedFiles.map((f, idx) => {
            const dtype = getDocumentType(f) ?? "pdf";
            return (
              <li
                key={`${f.name}-${f.size}-${idx}`}
                className="flex items-center justify-between gap-3 rounded-xl border border-[#D1D5DB] bg-white px-4 py-2.5"
              >
                <div className="flex items-center gap-3 min-w-0">
                  <DocumentTypeBadge type={dtype} />
                  <span className="truncate text-lg font-semibold text-[#111827]">
                    {f.name}
                  </span>
                  <span className="shrink-0 text-base text-[#4B5563]">
                    {formatFileSize(f.size)}
                  </span>
                </div>
                <button
                  type="button"
                  onClick={() => handleRemoveStagedFile(idx)}
                  aria-label={`Remove ${f.name}`}
                  className="rounded-lg p-1.5 text-[#4B5563] hover:bg-red-50 hover:text-red-700 transition-colors shrink-0"
                >
                  <X className="h-5 w-5" />
                </button>
              </li>
            );
          })}
        </ul>

        <div className="mt-4 flex flex-wrap items-center justify-end gap-3">
          <Button
            type="button"
            variant="default"
            size="lg"
            onClick={() => void handleUploadStaged()}
            disabled={isUploading}
          >
            <Upload className="mr-2 h-5 w-5" />
            Upload &amp; Index {stagedFiles.length} Document
            {stagedFiles.length !== 1 ? "s" : ""}
          </Button>
        </div>
      </div>
    );
  };

  const renderDropzone = (compactTitle?: string) => (
    <div
      role="button"
      tabIndex={0}
      onKeyDown={(e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          handleClick();
        }
      }}
      onClick={handleClick}
      onDragOver={handleDragOver}
      onDragLeave={handleDragLeave}
      onDrop={handleDrop}
      className={cn(
        "mt-3 mx-auto flex w-full cursor-pointer flex-col items-center rounded-2xl border-2 border-dashed p-7 sm:p-8 text-center transition-colors",
        isDragOver
          ? "border-[#2563EB] bg-blue-50"
          : "border-[#9CA3AF] bg-[#F8FAFC] hover:border-[#2563EB] hover:bg-blue-50/40",
      )}
    >
      <div
        className={cn(
          "mb-4 rounded-2xl p-4 transition-colors",
          isDragOver
            ? "bg-blue-100 border border-blue-300"
            : "bg-white border border-[#D1D5DB] shadow-xs",
        )}
      >
        {isDragOver ? (
          <File className="h-12 w-12 text-[#2563EB]" />
        ) : (
          <Upload className="h-12 w-12 text-[#2563EB]" />
        )}
      </div>
      <h3 className="mb-2 text-2xl font-bold text-[#111827]">
        {isDragOver
          ? "Drop your PDF or Word (.docx) files here"
          : compactTitle ?? "Upload PDF & Word (.docx) Documents"}
      </h3>
      <p className="mb-5 text-xl text-[#374151]">
        Drag and drop one or multiple documents here, or click below to select files
      </p>
      <Button
        type="button"
        variant="default"
        size="lg"
        onClick={(e) => {
          e.stopPropagation();
          handleClick();
        }}
      >
        <FileText className="mr-2 h-6 w-6" />
        Choose PDF / DOCX Files
      </Button>
      <div className="mt-5 flex flex-wrap items-center justify-center gap-2 rounded-full border border-[#D1D5DB] bg-white px-4 py-1.5 text-base font-medium text-[#374151]">
        <span>Formats: .PDF &amp; .DOCX</span>
        <span>&bull;</span>
        <span>Up to {MAX_FILES_PER_UPLOAD} files per upload</span>
        <span>&bull;</span>
        <span>Max {formatFileSize(MAX_FILE_SIZE)} / file</span>
      </div>
    </div>
  );

  return (
    <div className="w-full">
      {/* Hidden multi-file input */}
      <input
        ref={fileInputRef}
        type="file"
        multiple
        accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        onChange={handleInputChange}
        className="hidden"
        aria-label="Upload PDF or Word (.docx) documents"
      />

      <AnimatePresence mode="wait">
        {/* Loaded State — Active Multi-Document Knowledge Base */}
        {isLoaded && !isUploading ? (
          <motion.div
            key="loaded"
            initial={false}
            animate={{ opacity: 1, scale: 1 }}
            exit={{ opacity: 0, scale: 0.98 }}
          >
            <GlassCard
              variant="default"
              padding="default"
              className="border-emerald-300 bg-white"
            >
              {/* Summary Header */}
              <div className="flex flex-wrap items-center justify-between gap-4">
                <div className="flex items-center gap-4 min-w-0">
                  <div className="p-3 rounded-xl bg-emerald-100 border border-emerald-300 shrink-0">
                    <CheckCircle className="w-7 h-7 text-emerald-700" />
                  </div>
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2.5 min-w-0">
                      <FolderOpen className="w-5 h-5 text-[#2563EB] shrink-0" />
                      <span className="text-xl font-bold text-[#111827] truncate">
                        {documents.length > 0
                          ? `Knowledge Base: ${documents.length} Document${documents.length !== 1 ? "s" : ""} Ready`
                          : fileName || "Knowledge Base Ready"}
                      </span>
                      <span className="inline-flex items-center rounded-full bg-emerald-100 px-3 py-0.5 text-sm font-semibold text-emerald-800 border border-emerald-200 shrink-0">
                        {effectiveChunks} Chunks Indexed
                      </span>
                    </div>
                    <p className="text-lg text-[#374151] mt-1">
                      Questions search across all indexed documents in this session with source attribution.
                    </p>
                  </div>
                </div>

                <div className="flex flex-wrap items-center gap-2.5 shrink-0">
                  <Button
                    type="button"
                    variant="default"
                    size="sm"
                    onClick={() => setShowAddMoreZone((v) => !v)}
                  >
                    <Plus className="w-5 h-5 mr-1.5" />
                    {showAddMoreZone ? "Hide Upload Box" : "Add Documents"}
                  </Button>
                  {(onClearAllDocuments || onReset) && (
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      disabled={isRemovingId === "__all__"}
                      onClick={() => {
                        if (onClearAllDocuments) {
                          void onClearAllDocuments();
                        } else if (onReset) {
                          onReset();
                        }
                      }}
                      aria-label="Clear all uploaded documents"
                    >
                      {isRemovingId === "__all__" ? (
                        <Loader2 className="w-5 h-5 mr-1 animate-spin" />
                      ) : (
                        <Trash2 className="w-5 h-5 mr-1" />
                      )}
                      Clear All
                    </Button>
                  )}
                </div>
              </div>

              {/* Partial-failure notice if any files in last batch failed */}
              {failedBatchItems.length > 0 && (
                <div className="mt-4 rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 text-base text-amber-950">
                  <p className="font-bold flex items-center gap-2">
                    <AlertCircle className="w-5 h-5 text-amber-700 shrink-0" />
                    {failedBatchItems.length} file
                    {failedBatchItems.length !== 1 ? "s" : ""} failed validation or extraction (other valid documents were indexed):
                  </p>
                  <ul className="mt-1.5 list-disc pl-6 space-y-1">
                    {failedBatchItems.map((item, idx) => (
                      <li key={`${item.file_name}-${idx}`}>
                        <span className="font-semibold">{item.file_name}</span>:{" "}
                        {item.error || "Processing error"}
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {/* Indexed Documents List */}
              {documents.length > 0 && (
                <ul className="mt-4 grid grid-cols-1 lg:grid-cols-2 gap-3">
                  {documents.map((doc) => {
                    const isRemoving = isRemovingId === doc.document_id;
                    const locationSummary =
                      doc.document_type === "docx"
                        ? doc.section_count
                          ? `${doc.section_count} section${doc.section_count !== 1 ? "s" : ""}`
                          : "Word body"
                        : doc.total_pages
                          ? `${doc.total_pages} page${doc.total_pages !== 1 ? "s" : ""}`
                          : "PDF";
                    return (
                      <li
                        key={doc.document_id}
                        className="flex items-center justify-between gap-3 rounded-xl border border-[#D1D5DB] bg-[#F8FAFC] px-4 py-3"
                      >
                        <div className="flex items-center gap-3 min-w-0">
                          <DocumentTypeBadge type={doc.document_type} />
                          <div className="min-w-0">
                            <p className="truncate text-lg font-bold text-[#111827]">
                              {doc.file_name}
                            </p>
                            <p className="text-base text-[#374151] truncate">
                              {doc.file_size > 0
                                ? `${formatFileSize(doc.file_size)} • `
                                : ""}
                              {locationSummary} &bull; {doc.chunks_created} chunks
                            </p>
                          </div>
                        </div>
                        <div className="flex items-center gap-2 shrink-0">
                          <span className="hidden sm:inline-flex items-center rounded-full bg-emerald-100 border border-emerald-200 px-2.5 py-0.5 text-sm font-semibold text-emerald-800">
                            Indexed
                          </span>
                          {onRemoveDocument && (
                            <Button
                              type="button"
                              variant="outline"
                              size="sm"
                              disabled={Boolean(isRemovingId)}
                              onClick={() => void onRemoveDocument(doc.document_id)}
                              aria-label={`Remove ${doc.file_name} from session`}
                              className="border-[#D1D5DB] hover:border-red-300 hover:bg-red-50 hover:text-red-700"
                            >
                              {isRemoving ? (
                                <Loader2 className="w-4 h-4 animate-spin" />
                              ) : (
                                <Trash2 className="w-4 h-4" />
                              )}
                            </Button>
                          )}
                        </div>
                      </li>
                    );
                  })}
                </ul>
              )}

              {/* Optional Add More Documents Dropzone + Pending Queue */}
              {(showAddMoreZone || stagedFiles.length > 0) && (
                <div className="mt-4 border-t border-[#D1D5DB] pt-4">
                  {renderDropzone("Add More PDF or Word (.docx) Documents")}
                  {renderStagedQueue()}
                </div>
              )}

              {displayError && (
                <div className="mt-4 flex items-center justify-center gap-2.5 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-center text-lg font-medium text-red-700">
                  <AlertCircle className="h-6 w-6 shrink-0" />
                  {displayError}
                </div>
              )}
            </GlassCard>
          </motion.div>
        ) : (
          /* Upload / Processing Area */
          <motion.div
            key="upload"
            initial={false}
            animate={{ opacity: 1, scale: 1 }}
            exit={{ opacity: 0, scale: 0.98 }}
          >
            <GlassCard
              variant="default"
              padding="default"
              className={cn(
                "transition-[border-color] duration-200",
                isDragOver && "border-[#2563EB] bg-blue-50/40",
                displayError && "border-red-500",
              )}
            >
              <div className="flex flex-col items-stretch">
                {isUploading ? (
                  <div className="space-y-4 px-1">
                    <div className="flex items-center gap-3.5">
                      <Spinner size="lg" color="blue" />
                      <div>
                        <p className="truncate text-xl font-bold text-[#111827]">
                          Processing &amp; indexing documents…
                        </p>
                        <p className="text-lg text-[#374151]">
                          Extracting text, chunking, and building FAISS vector index
                        </p>
                      </div>
                    </div>
                    <div className="rounded-xl border border-[#D1D5DB] bg-[#F8FAFC] p-4 font-mono text-base leading-relaxed">
                      <div className="mb-3 flex items-center gap-2 border-b border-[#D1D5DB] pb-2 text-sm font-semibold uppercase tracking-wide text-[#374151]">
                        <span className="h-2.5 w-2.5 rounded-full bg-[#2563EB] animate-pulse" />
                        Multi-Document Ingestion Progress
                      </div>
                      <ul className="space-y-2">
                        {PIPELINE_STEPS.map((s, i) => {
                          const done = i < completedSteps;
                          const active =
                            i === completedSteps &&
                            completedSteps < PIPELINE_STEPS.length;
                          return (
                            <li
                              key={s.id}
                              className={cn(
                                "flex items-center gap-3 rounded-lg px-3 py-2 transition-colors",
                                active && "bg-blue-50 border border-blue-200",
                                done && "bg-emerald-50/60",
                              )}
                            >
                              <span className="shrink-0">
                                {done ? (
                                  <span className="flex h-6 w-6 items-center justify-center rounded-md border border-emerald-300 bg-emerald-100">
                                    <Check className="h-4 w-4 text-emerald-700" />
                                  </span>
                                ) : active ? (
                                  <span className="flex h-6 w-6 items-center justify-center">
                                    <Loader2 className="h-5 w-5 animate-spin text-[#2563EB]" />
                                  </span>
                                ) : (
                                  <span className="flex h-6 w-6 items-center justify-center rounded-md border border-[#D1D5DB] bg-white">
                                    <span className="h-2 w-2 rounded-full bg-gray-300" />
                                  </span>
                                )}
                              </span>
                              <div className="min-w-0 flex-1">
                                <p className="text-base font-semibold text-[#111827]">
                                  <span className="text-[#4B5563]">
                                    [{String(s.id).padStart(2, "0")}]
                                  </span>{" "}
                                  {s.label}
                                </p>
                                <p className="text-sm text-[#4B5563]">
                                  {s.detail}
                                </p>
                              </div>
                            </li>
                          );
                        })}
                      </ul>
                    </div>
                  </div>
                ) : (
                  <div className="flex flex-col gap-0">
                    {/* Compact bar — always visible on mobile or when collapsed */}
                    <div className="flex items-center justify-between gap-4">
                      {!isExpanded && (
                        <div className="flex w-full min-w-0 items-start gap-4 sm:w-auto sm:items-center">
                          <div className="shrink-0 rounded-xl bg-blue-50 p-3 border border-blue-200">
                            <Upload className="h-6 w-6 text-[#2563EB]" />
                          </div>
                          <div className="min-w-0 flex-1 sm:flex sm:items-center sm:gap-4">
                            <div className="min-w-0">
                              <p className="text-xl font-bold text-[#111827]">
                                Upload PDF or Word (.docx) documents
                              </p>
                              <p className="text-base text-[#374151]">
                                Multi-file upload supported (.pdf &amp; .docx up to{" "}
                                {formatFileSize(MAX_FILE_SIZE)})
                              </p>
                            </div>
                            <Button
                              className="mt-2 w-fit shrink-0 sm:mt-0"
                              type="button"
                              variant="default"
                              size="default"
                              onClick={(e) => {
                                e.stopPropagation();
                                handleClick();
                              }}
                            >
                              <FileText className="mr-2 h-5 w-5" />
                              Select Files
                            </Button>
                          </div>
                        </div>
                      )}

                      {onToggleExpand && (
                        <div className="hidden ml-auto shrink-0 flex-col items-end sm:flex">
                          {!isExpanded && (
                            <p className="text-base font-medium text-[#374151]">
                              Multi-file drag &amp; drop supported
                            </p>
                          )}
                          <button
                            type="button"
                            onClick={onToggleExpand}
                            className="mt-0.5 flex items-center gap-1.5 text-base font-semibold text-[#2563EB] transition-colors hover:text-[#1D4ED8]"
                          >
                            {isExpanded ? (
                              <>
                                Collapse Upload Area <ChevronUp className="h-5 w-5" />
                              </>
                            ) : (
                              <>
                                Expand Upload Area <ChevronDown className="h-5 w-5" />
                              </>
                            )}
                          </button>
                        </div>
                      )}
                    </div>

                    {/* Expanded drag-drop area */}
                    <AnimatePresence initial={false}>
                      {isExpanded && (
                        <motion.div
                          key="expanded"
                          initial={{ opacity: 0, height: 0 }}
                          animate={{ opacity: 1, height: "auto" }}
                          exit={{ opacity: 0, height: 0 }}
                          className="overflow-hidden"
                        >
                          {renderDropzone()}
                        </motion.div>
                      )}
                    </AnimatePresence>

                    {/* Staged Multi-File Queue */}
                    {renderStagedQueue()}
                  </div>
                )}

                {displayError && !isUploading && (
                  <motion.div
                    initial={{ opacity: 0, y: 10 }}
                    animate={{ opacity: 1, y: 0 }}
                    className="mt-4 flex items-center justify-center gap-2.5 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-center text-lg font-medium text-red-700"
                  >
                    <AlertCircle className="h-6 w-6 shrink-0" />
                    {displayError}
                  </motion.div>
                )}
              </div>
            </GlassCard>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
