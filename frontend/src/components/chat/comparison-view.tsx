/**
 * ComparisonView Component
 *
 * Side-by-side Teacher Demonstration view comparing Pipeline 1 (Existing RAG)
 * and Pipeline 2 (Intelligent RAG) executed independently on identical input.
 */

import * as React from "react";
import { Zap, BrainCircuit, Clock, Cpu, FileText, ChevronDown, ChevronRight } from "lucide-react";
import type { CompareResponse, RagPipelineId } from "@/types";
import { IntelligentDetailsPanel } from "./intelligent-details-panel";
import { VisualRepresentation } from "./visual-representation";

export interface ComparisonViewProps {
  comparison: CompareResponse;
  onRetryVisual?: (params: {
    requestId: string;
    pipeline: RagPipelineId;
    finalAnswer: string;
    citations?: string[];
  }) => void;
  retryingVisualIds?: Record<string, boolean>;
}

export function ComparisonView({
  comparison,
  onRetryVisual,
  retryingVisualIds,
}: ComparisonViewProps) {
  const [showBaselineChunks, setShowBaselineChunks] = React.useState(false);
  const { existing, intelligent, summary } = comparison;

  return (
    <div className="space-y-4 rounded-2xl border border-[#D1D5DB] bg-[#F8FAFC] p-4 sm:p-6">
      {/* Objective Comparison Summary */}
      <div className="rounded-xl border border-[#D1D5DB] bg-white p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="text-base font-bold uppercase tracking-wider text-[#2563EB]">
            Side-by-Side Pipeline Comparison
          </span>
          <span className="text-base font-medium text-[#374151]">
            Existing: {summary.existing_time_s.toFixed(2)}s ({summary.existing_chunk_count} chunks) &bull;{" "}
            Intelligent: {summary.intelligent_time_s.toFixed(2)}s ({summary.intelligent_chunk_count}{" "}
            chunks, {summary.generated_query_count} queries)
          </span>
        </div>

        <ul className="mt-2.5 space-y-1.5 text-base text-[#374151]">
          {summary.notes.map((note, idx) => (
            <li key={idx} className="flex items-start gap-2">
              <span className="text-[#2563EB] font-bold">&bull;</span>
              <span>{note}</span>
            </li>
          ))}
        </ul>
      </div>

      {/* Two Independent Panels */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {/* Left: EXISTING RAG */}
        <div className="flex flex-col rounded-xl border border-emerald-300 bg-white p-5 shadow-xs">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2 border-b border-[#D1D5DB] pb-3">
            <span className="inline-flex items-center gap-2 text-lg font-bold text-emerald-800">
              <Zap className="h-5 w-5 text-emerald-600" />
              EXISTING RAG (Baseline)
            </span>
            <div className="flex items-center gap-2 text-sm font-medium text-[#374151]">
              <span className="inline-flex items-center gap-1">
                <Clock className="h-4 w-4" />
                {existing.processing_time.toFixed(2)}s
              </span>
              {existing.model_used && (
                <span className="inline-flex items-center gap-1 rounded-full bg-gray-100 border border-[#D1D5DB] px-2.5 py-0.5 text-sm">
                  <Cpu className="h-3.5 w-3.5 text-[#2563EB]" />
                  {existing.provider_used ? `${existing.provider_used}: ` : ""}
                  {existing.model_used.split("/").pop()}
                </span>
              )}
              {existing.fallback_used && (
                <span
                  className="inline-flex items-center rounded-full bg-amber-50 border border-amber-300 px-2.5 py-0.5 text-sm font-semibold text-amber-800"
                  title={existing.fallback_reason || "Fallback model used"}
                >
                  Fallback
                </span>
              )}
            </div>
          </div>

          <div className="flex-1 text-xl text-[#111827] whitespace-pre-wrap break-words leading-relaxed">
            {existing.answer}
          </div>

          {existing.visual && (
            <VisualRepresentation
              visual={existing.visual}
              compact
              retrying={Boolean(
                existing.request_id && retryingVisualIds?.[existing.request_id],
              )}
              onRetry={
                existing.request_id && onRetryVisual
                  ? () =>
                      onRetryVisual({
                        requestId: existing.request_id!,
                        pipeline: "existing",
                        finalAnswer: existing.answer,
                        citations: existing.sources,
                      })
                  : undefined
              }
            />
          )}

          {/* Baseline retrieved chunks expandable */}
          <div className="mt-4 rounded-xl border border-[#D1D5DB] bg-[#F8FAFC] text-base">
            <button
              type="button"
              onClick={() => setShowBaselineChunks((p) => !p)}
              className="flex w-full items-center justify-between px-4 py-2.5 text-left text-emerald-800 hover:bg-gray-100 rounded-xl font-semibold"
            >
              <span className="inline-flex items-center gap-2">
                {showBaselineChunks ? (
                  <ChevronDown className="h-5 w-5" />
                ) : (
                  <ChevronRight className="h-5 w-5" />
                )}
                Baseline Retrieval &amp; Citations ({existing.retrieved_chunks.length} chunks &bull; pages{" "}
                {summary.existing_unique_pages.join(", ") || "N/A"})
              </span>
            </button>
            {showBaselineChunks && (
              <div className="space-y-2 border-t border-[#D1D5DB] p-3 max-h-56 overflow-y-auto">
                {existing.retrieved_chunks.map((c, idx) => (
                  <div
                    key={idx}
                    className="rounded-lg border border-[#D1D5DB] bg-white p-3 text-base"
                  >
                    <p className="font-bold text-emerald-700 text-sm">
                      <FileText className="mr-1.5 inline h-4 w-4" />
                      Page {c.display_page}
                    </p>
                    <p className="mt-1 text-[#374151] line-clamp-3">{c.text}</p>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>

        {/* Right: INTELLIGENT RAG */}
        <div className="flex flex-col rounded-xl border border-purple-300 bg-white p-5 shadow-xs">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2 border-b border-[#D1D5DB] pb-3">
            <span className="inline-flex items-center gap-2 text-lg font-bold text-purple-800">
              <BrainCircuit className="h-5 w-5 text-purple-700" />
              INTELLIGENT RAG (New)
            </span>
            <div className="flex items-center gap-2 text-sm font-medium text-[#374151]">
              <span className="inline-flex items-center gap-1">
                <Clock className="h-4 w-4" />
                {intelligent.processing_time.toFixed(2)}s
              </span>
              {intelligent.model_used && (
                <span className="inline-flex items-center gap-1 rounded-full bg-gray-100 border border-[#D1D5DB] px-2.5 py-0.5 text-sm">
                  <Cpu className="h-3.5 w-3.5 text-[#2563EB]" />
                  {intelligent.provider_used ? `${intelligent.provider_used}: ` : ""}
                  {intelligent.model_used.split("/").pop()}
                </span>
              )}
              {intelligent.fallback_used && (
                <span
                  className="inline-flex items-center rounded-full bg-amber-50 border border-amber-300 px-2.5 py-0.5 text-sm font-semibold text-amber-800"
                  title={intelligent.fallback_reason || "Fallback model used"}
                >
                  Fallback
                </span>
              )}
            </div>
          </div>

          <div className="flex-1 text-xl text-[#111827] whitespace-pre-wrap break-words leading-relaxed">
            {intelligent.answer}
          </div>

          {intelligent.visual && (
            <VisualRepresentation
              visual={intelligent.visual}
              compact
              retrying={Boolean(
                intelligent.request_id &&
                  retryingVisualIds?.[intelligent.request_id],
              )}
              onRetry={
                intelligent.request_id && onRetryVisual
                  ? () =>
                      onRetryVisual({
                        requestId: intelligent.request_id!,
                        pipeline: "intelligent",
                        finalAnswer: intelligent.answer,
                        citations: intelligent.sources,
                      })
                  : undefined
              }
            />
          )}

          <IntelligentDetailsPanel trace={intelligent.trace} />
        </div>
      </div>
    </div>
  );
}
