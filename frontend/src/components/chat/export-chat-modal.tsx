/**
 * ExportChatModal Component
 *
 * Two-step Q&A selection & format export modal allowing users to export selected
 * conversation exchanges (complete with Markdown formatting, tables, code blocks,
 * citations, and AI-generated images/charts) into formatted A4 PDF or editable Word (DOCX).
 */

import * as React from "react";
import {
  Download,
  FileText,
  FileType2,
  X,
  CheckSquare,
  Square,
  ArrowRight,
  ArrowLeft,
  Loader2,
  AlertCircle,
  Sparkles,
  BookOpen,
  Search,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import type { ChatEntry, ExportFormat } from "@/types";

export interface ExportChatModalProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  entries: ChatEntry[];
  conversationTitle?: string | null;
  onConfirmExport: (params: {
    format: ExportFormat;
    selectedIds: string[];
    conversationTitle: string;
  }) => Promise<void>;
}

function getStableEntryId(entry: ChatEntry, index: number): string {
  return entry.id || entry.requestId || `qa-${index + 1}`;
}

export function ExportChatModal({
  open,
  onOpenChange,
  entries,
  conversationTitle,
  onConfirmExport,
}: ExportChatModalProps) {
  const [step, setStep] = React.useState<"select" | "format">("select");
  const [selectedIds, setSelectedIds] = React.useState<Set<string>>(new Set());
  const [format, setFormat] = React.useState<ExportFormat>("pdf");
  const [titleInput, setTitleInput] = React.useState("");
  const [searchQuery, setSearchQuery] = React.useState("");
  const [isExporting, setIsExporting] = React.useState(false);
  const [errorMsg, setErrorMsg] = React.useState<string | null>(null);

  const normalizedEntries = React.useMemo(
    () =>
      entries.map((entry, idx) => ({
        id: getStableEntryId(entry, idx),
        index: idx + 1,
        entry,
      })),
    [entries],
  );

  React.useEffect(() => {
    if (!open) return;
    setStep("select");
    setFormat("pdf");
    setErrorMsg(null);
    setSearchQuery("");
    setTitleInput(conversationTitle?.trim() || "");
    setSelectedIds(new Set(normalizedEntries.map((item) => item.id)));
  }, [open, conversationTitle, normalizedEntries]);

  React.useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !isExporting) {
        onOpenChange(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, isExporting, onOpenChange]);

  const filteredEntries = React.useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return normalizedEntries;
    return normalizedEntries.filter(({ entry }) => {
      const a =
        entry.comparison
          ? `${entry.comparison.existing?.answer || ""} ${entry.comparison.intelligent?.answer || ""}`
          : entry.answer;
      return (
        entry.question.toLowerCase().includes(q) ||
        a.toLowerCase().includes(q)
      );
    });
  }, [normalizedEntries, searchQuery]);

  if (!open) return null;

  const totalCount = normalizedEntries.length;
  const selectedCount = selectedIds.size;

  const toggleOne = (id: string) => {
    setErrorMsg(null);
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const handleSelectAll = () => {
    setErrorMsg(null);
    setSelectedIds(new Set(normalizedEntries.map((item) => item.id)));
  };

  const handleDeselectAll = () => {
    setErrorMsg(null);
    setSelectedIds(new Set());
  };

  const handleContinue = () => {
    if (selectedCount === 0) {
      setErrorMsg("Please select at least one Q&A pair to export.");
      return;
    }
    setErrorMsg(null);
    setStep("format");
  };

  const handleRunExport = async () => {
    if (isExporting || selectedCount === 0) return;
    setErrorMsg(null);
    setIsExporting(true);
    try {
      // Preserve strict original chronological order regardless of selection click order
      const orderedSelectedIds = normalizedEntries
        .filter((item) => selectedIds.has(item.id))
        .map((item) => item.id);
      await onConfirmExport({
        format,
        selectedIds: orderedSelectedIds,
        conversationTitle: titleInput.trim(),
      });
      onOpenChange(false);
    } catch (err) {
      setErrorMsg(
        err instanceof Error
          ? err.message
          : "Export failed. Please try again.",
      );
    } finally {
      setIsExporting(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4 backdrop-blur-[2px]"
      role="dialog"
      aria-modal="true"
      aria-labelledby="export-modal-title"
      onClick={() => {
        if (!isExporting) onOpenChange(false);
      }}
    >
      <div
        className="flex max-h-[90dvh] w-full max-w-4xl flex-col overflow-hidden rounded-2xl border border-[#D1D5DB] bg-white shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="flex items-start justify-between gap-4 border-b border-[#D1D5DB] bg-[#F8FAFC] px-6 py-4">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2.5">
              <span className="inline-flex h-9 w-9 items-center justify-center rounded-xl bg-blue-100 text-[#2563EB] border border-blue-200">
                <Download className="h-5 w-5" />
              </span>
              <h2
                id="export-modal-title"
                className="text-2xl font-bold text-[#111827]"
              >
                Export Chat
              </h2>
              <span className="rounded-full border border-[#D1D5DB] bg-white px-3 py-0.5 text-sm font-semibold text-[#374151]">
                {step === "select" ? "Step 1 of 2: Select Q&A Pairs" : "Step 2 of 2: Choose Format"}
              </span>
            </div>
            <p className="mt-1 text-base text-[#374151]">
              {step === "select"
                ? "Choose which questions and AI responses to include in your document. Original chronological order is always preserved."
                : "Select PDF or Microsoft Word (DOCX) and download your formatted conversation."}
            </p>
          </div>
          <button
            type="button"
            disabled={isExporting}
            onClick={() => onOpenChange(false)}
            aria-label="Close export modal"
            className="rounded-lg p-2 text-[#4B5563] hover:bg-gray-200/70 hover:text-[#111827] disabled:opacity-50"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {/* Body */}
        {step === "select" ? (
          <div className="flex min-h-0 flex-1 flex-col p-6">
            {/* Selection Controls & Counts */}
            <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[#D1D5DB] bg-[#F8FAFC] px-4 py-3">
              <div className="flex flex-wrap items-center gap-4 text-base font-semibold text-[#111827]">
                <span>
                  Total Q&amp;A Pairs:{" "}
                  <span className="text-[#2563EB]">{totalCount}</span>
                </span>
                <span className="text-[#9CA3AF]">&bull;</span>
                <span>
                  Selected:{" "}
                  <span
                    className={cn(
                      selectedCount > 0 ? "text-emerald-700" : "text-red-600",
                    )}
                  >
                    {selectedCount}
                  </span>{" "}
                  of {totalCount}
                </span>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={handleSelectAll}
                  disabled={selectedCount === totalCount}
                >
                  <CheckSquare className="mr-1.5 h-4 w-4 text-[#2563EB]" />
                  Select All
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={handleDeselectAll}
                  disabled={selectedCount === 0}
                >
                  <Square className="mr-1.5 h-4 w-4 text-[#4B5563]" />
                  Deselect All
                </Button>
              </div>
            </div>

            {/* Optional quick filter for large conversations */}
            {totalCount > 5 && (
              <div className="relative mb-3">
                <Search className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-[#6B7280]" />
                <input
                  type="text"
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  placeholder="Filter Q&A exchanges by keyword..."
                  className="w-full rounded-xl border border-[#D1D5DB] bg-white py-2.5 pl-10 pr-4 text-base text-[#111827] placeholder-[#6B7280] focus:border-[#2563EB] focus:outline-none"
                />
              </div>
            )}

            {/* Scrollable Q&A Selection List */}
            <div className="min-h-0 flex-1 space-y-2.5 overflow-y-auto pr-1">
              {filteredEntries.length === 0 ? (
                <div className="rounded-xl border border-[#D1D5DB] bg-[#F8FAFC] p-8 text-center text-lg text-[#4B5563]">
                  No Q&amp;A exchanges match your filter.
                </div>
              ) : (
                filteredEntries.map(({ id, index, entry }) => {
                  const checked = selectedIds.has(id);
                  const hasVisual = Boolean(
                    (entry.visual &&
                      entry.visual.visual_status === "completed") ||
                      entry.visual?.image_url ||
                      entry.visual?.chart_url ||
                      entry.comparison?.existing?.visual?.visual_status ===
                        "completed" ||
                      entry.comparison?.intelligent?.visual?.visual_status ===
                        "completed",
                  );
                  const sourcesCount = entry.comparison
                    ? (entry.comparison.existing.sources?.length || 0) +
                      (entry.comparison.intelligent.sources?.length || 0)
                    : entry.sources?.length || 0;
                  const answerPreview = entry.comparison
                    ? `[Comparison] Existing: ${entry.comparison.existing.answer.slice(0, 110)}... | Intelligent: ${entry.comparison.intelligent.answer.slice(0, 110)}...`
                    : entry.answer;

                  return (
                    <label
                      key={id}
                      className={cn(
                        "flex cursor-pointer items-start gap-3.5 rounded-xl border p-4 transition-colors",
                        checked
                          ? "border-[#2563EB] bg-blue-50/40"
                          : "border-[#D1D5DB] bg-white hover:bg-[#F8FAFC]",
                      )}
                    >
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() => toggleOne(id)}
                        className="mt-1 h-5 w-5 shrink-0 cursor-pointer rounded border-[#9CA3AF] accent-[#2563EB]"
                        aria-label={`Select Q&A ${index}`}
                      />
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="text-base font-bold text-[#2563EB]">
                            Q&amp;A {index}
                          </span>
                          <div className="flex flex-wrap items-center gap-1.5 text-sm">
                            {entry.comparison && (
                              <span className="rounded-full border border-purple-200 bg-purple-50 px-2.5 py-0.5 font-semibold text-purple-800">
                                Comparison Mode
                              </span>
                            )}
                            {sourcesCount > 0 && (
                              <span className="inline-flex items-center gap-1 rounded-full border border-[#D1D5DB] bg-white px-2.5 py-0.5 font-medium text-[#374151]">
                                <BookOpen className="h-3.5 w-3.5 text-[#2563EB]" />
                                {sourcesCount} source{sourcesCount !== 1 ? "s" : ""}
                              </span>
                            )}
                            {hasVisual && (
                              <span className="inline-flex items-center gap-1 rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-0.5 font-medium text-emerald-800">
                                <Sparkles className="h-3.5 w-3.5" />
                                Image / Chart
                              </span>
                            )}
                            {entry.timestamp && (
                              <span className="text-[#4B5563]">
                                {new Date(entry.timestamp).toLocaleString(
                                  undefined,
                                  {
                                    dateStyle: "short",
                                    timeStyle: "short",
                                  },
                                )}
                              </span>
                            )}
                          </div>
                        </div>

                        <p className="mt-1.5 text-lg font-semibold text-[#111827] line-clamp-2">
                          User Question: {entry.question}
                        </p>
                        <p className="mt-1 text-base text-[#374151] line-clamp-2">
                          AI Answer: {answerPreview || "(No answer text)"}
                        </p>
                      </div>
                    </label>
                  );
                })
              )}
            </div>

            {errorMsg && (
              <div className="mt-3 flex items-center gap-2 rounded-xl border border-red-200 bg-red-50 px-4 py-2.5 text-base font-medium text-red-700">
                <AlertCircle className="h-5 w-5 shrink-0" />
                {errorMsg}
              </div>
            )}
          </div>
        ) : (
          /* Step 2: Choose Format */
          <div className="flex min-h-0 flex-1 flex-col gap-5 overflow-y-auto p-6">
            <div>
              <label
                htmlFor="export-doc-title"
                className="mb-1.5 block text-base font-bold text-[#111827]"
              >
                Conversation Title (Optional)
              </label>
              <input
                id="export-doc-title"
                type="text"
                value={titleInput}
                disabled={isExporting}
                onChange={(e) => setTitleInput(e.target.value)}
                placeholder="e.g. Multi-Document Machine Learning Review"
                className="w-full rounded-xl border border-[#D1D5DB] bg-white px-4 py-2.5 text-lg text-[#111827] placeholder-[#6B7280] focus:border-[#2563EB] focus:outline-none disabled:bg-gray-50"
              />
            </div>

            <div>
              <p className="mb-2.5 text-base font-bold text-[#111827]">
                Select Export Format
              </p>
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <button
                  type="button"
                  disabled={isExporting}
                  onClick={() => {
                    setFormat("pdf");
                    setErrorMsg(null);
                  }}
                  className={cn(
                    "flex flex-col items-start rounded-2xl border-2 p-5 text-left transition-colors",
                    format === "pdf"
                      ? "border-[#2563EB] bg-blue-50/50"
                      : "border-[#D1D5DB] bg-white hover:border-blue-300",
                  )}
                >
                  <div className="mb-3 flex w-full items-center justify-between">
                    <span className="inline-flex items-center gap-2 rounded-lg bg-rose-50 px-3 py-1 text-base font-bold text-rose-700 border border-rose-200">
                      <FileText className="h-5 w-5" />
                      PDF (.pdf)
                    </span>
                    <input
                      type="radio"
                      name="export-format"
                      checked={format === "pdf"}
                      onChange={() => setFormat("pdf")}
                      className="h-5 w-5 accent-[#2563EB]"
                      aria-label="Export as PDF"
                    />
                  </div>
                  <h3 className="text-xl font-bold text-[#111827]">
                    Export as PDF
                  </h3>
                  <p className="mt-1.5 text-base text-[#374151]">
                    Print-ready A4 technical document with page footers, styled Q&amp;A blocks, tables, code blocks, citations, and embedded images.
                  </p>
                </button>

                <button
                  type="button"
                  disabled={isExporting}
                  onClick={() => {
                    setFormat("docx");
                    setErrorMsg(null);
                  }}
                  className={cn(
                    "flex flex-col items-start rounded-2xl border-2 p-5 text-left transition-colors",
                    format === "docx"
                      ? "border-[#2563EB] bg-blue-50/50"
                      : "border-[#D1D5DB] bg-white hover:border-blue-300",
                  )}
                >
                  <div className="mb-3 flex w-full items-center justify-between">
                    <span className="inline-flex items-center gap-2 rounded-lg bg-blue-50 px-3 py-1 text-base font-bold text-[#1D4ED8] border border-blue-200">
                      <FileType2 className="h-5 w-5" />
                      Word (.docx)
                    </span>
                    <input
                      type="radio"
                      name="export-format"
                      checked={format === "docx"}
                      onChange={() => setFormat("docx")}
                      className="h-5 w-5 accent-[#2563EB]"
                      aria-label="Export as Microsoft Word DOCX"
                    />
                  </div>
                  <h3 className="text-xl font-bold text-[#111827]">
                    Export as Word (DOCX)
                  </h3>
                  <p className="mt-1.5 text-base text-[#374151]">
                    Fully editable Microsoft Word file using native headings, real tables, lists, monospaced code blocks, clickable links, and embedded images.
                  </p>
                </button>
              </div>
            </div>

            <div className="rounded-xl border border-[#D1D5DB] bg-[#F8FAFC] px-4 py-3 text-base text-[#374151]">
              Ready to export{" "}
              <strong className="text-[#111827]">{selectedCount}</strong>{" "}
              selected Q&amp;A pair{selectedCount !== 1 ? "s" : ""} in
              chronological order with stored AI answers, Markdown formatting,
              source citations, and generated images.
            </div>

            {isExporting && (
              <div className="flex items-center gap-3 rounded-xl border border-blue-200 bg-blue-50 px-4 py-3 text-base font-semibold text-[#1D4ED8]">
                <Loader2 className="h-5 w-5 animate-spin shrink-0" />
                Generating your {format.toUpperCase()} document and embedding visuals…
              </div>
            )}

            {errorMsg && (
              <div className="flex items-center gap-2 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-base font-medium text-red-700">
                <AlertCircle className="h-5 w-5 shrink-0" />
                <span>{errorMsg}</span>
              </div>
            )}
          </div>
        )}

        {/* Footer */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[#D1D5DB] bg-[#F8FAFC] px-6 py-4">
          <div>
            {step === "format" && (
              <Button
                type="button"
                variant="outline"
                size="default"
                disabled={isExporting}
                onClick={() => {
                  setStep("select");
                  setErrorMsg(null);
                }}
              >
                <ArrowLeft className="mr-1.5 h-4 w-4" />
                Back to Q&amp;A Selection
              </Button>
            )}
          </div>

          <div className="flex items-center gap-3">
            <Button
              type="button"
              variant="outline"
              size="default"
              disabled={isExporting}
              onClick={() => onOpenChange(false)}
            >
              Cancel
            </Button>

            {step === "select" ? (
              <Button
                type="button"
                variant="default"
                size="default"
                disabled={selectedCount === 0}
                onClick={handleContinue}
              >
                Continue ({selectedCount})
                <ArrowRight className="ml-1.5 h-4 w-4" />
              </Button>
            ) : (
              <Button
                type="button"
                variant="default"
                size="default"
                disabled={isExporting || selectedCount === 0}
                onClick={() => void handleRunExport()}
              >
                {isExporting ? (
                  <>
                    <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                    Exporting {format.toUpperCase()}…
                  </>
                ) : (
                  <>
                    <Download className="mr-2 h-4 w-4" />
                    Export as {format === "pdf" ? "PDF" : "Word (.DOCX)"}
                  </>
                )}
              </Button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
