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
    <div className="space-y-3 rounded-2xl border border-sky-400/25 bg-slate-950/60 p-3 sm:p-4">
      {/* Objective Comparison Summary */}
      <div className="rounded-xl border border-white/10 bg-white/[0.04] p-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="text-xs font-semibold uppercase tracking-wider text-sky-300">
            Side-by-Side Pipeline Comparison
          </span>
          <span className="text-[11px] text-slate-300">
            Existing: {summary.existing_time_s.toFixed(2)}s ({summary.existing_chunk_count} chunks) ·
            Intelligent: {summary.intelligent_time_s.toFixed(2)}s ({summary.intelligent_chunk_count}{" "}
            chunks, {summary.generated_query_count} queries)
          </span>
        </div>

        <ul className="mt-2 space-y-1 text-xs text-slate-200">
          {summary.notes.map((note, idx) => (
            <li key={idx} className="flex items-start gap-1.5">
              <span className="text-sky-400">•</span>
              <span>{note}</span>
            </li>
          ))}
        </ul>
      </div>

      {/* Two Independent Panels */}
      <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
        {/* Left: EXISTING RAG */}
        <div className="flex flex-col rounded-xl border border-emerald-400/25 bg-white/[0.03] p-3">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2 border-b border-white/10 pb-2">
            <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-emerald-300">
              <Zap className="h-3.5 w-3.5" />
              EXISTING RAG (Baseline)
            </span>
            <div className="flex items-center gap-2 text-[11px] text-slate-300">
              <span className="inline-flex items-center gap-1">
                <Clock className="h-3 w-3" />
                {existing.processing_time.toFixed(2)}s
              </span>
              {existing.model_used && (
                <span className="inline-flex items-center gap-1 rounded-full bg-white/10 px-2 py-0.5 text-[10px]">
                  <Cpu className="h-2.5 w-2.5" />
                  {existing.provider_used ? `${existing.provider_used}: ` : ""}
                  {existing.model_used.split("/").pop()}
                </span>
              )}
              {existing.fallback_used && (
                <span
                  className="inline-flex items-center rounded-full bg-amber-500/15 border border-amber-400/30 px-2 py-0.5 text-[10px] text-amber-200"
                  title={existing.fallback_reason || "Fallback model used"}
                >
                  Fallback
                </span>
              )}
            </div>
          </div>

          <div className="flex-1 text-sm text-white/95 whitespace-pre-wrap break-words leading-relaxed">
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
          <div className="mt-3 rounded-lg border border-white/10 bg-slate-950/40 text-xs">
            <button
              type="button"
              onClick={() => setShowBaselineChunks((p) => !p)}
              className="flex w-full items-center justify-between px-2.5 py-2 text-left text-emerald-200 hover:bg-white/5 rounded-lg"
            >
              <span className="inline-flex items-center gap-1.5 font-medium">
                {showBaselineChunks ? (
                  <ChevronDown className="h-3.5 w-3.5" />
                ) : (
                  <ChevronRight className="h-3.5 w-3.5" />
                )}
                Baseline Retrieval &amp; Citations ({existing.retrieved_chunks.length} chunks · pages{" "}
                {summary.existing_unique_pages.join(", ") || "N/A"})
              </span>
            </button>
            {showBaselineChunks && (
              <div className="space-y-1.5 border-t border-white/10 p-2.5 max-h-48 overflow-y-auto">
                {existing.retrieved_chunks.map((c, idx) => (
                  <div
                    key={idx}
                    className="rounded border border-white/10 bg-white/[0.02] p-2 text-[11px]"
                  >
                    <p className="font-semibold text-emerald-300">
                      <FileText className="mr-1 inline h-3 w-3" />
                      Page {c.display_page}
                    </p>
                    <p className="mt-1 text-slate-200 line-clamp-3">{c.text}</p>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>

        {/* Right: INTELLIGENT RAG */}
        <div className="flex flex-col rounded-xl border border-purple-400/30 bg-white/[0.03] p-3">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2 border-b border-white/10 pb-2">
            <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-purple-300">
              <BrainCircuit className="h-3.5 w-3.5" />
              INTELLIGENT RAG (New)
            </span>
            <div className="flex items-center gap-2 text-[11px] text-slate-300">
              <span className="inline-flex items-center gap-1">
                <Clock className="h-3 w-3" />
                {intelligent.processing_time.toFixed(2)}s
              </span>
              {intelligent.model_used && (
                <span className="inline-flex items-center gap-1 rounded-full bg-white/10 px-2 py-0.5 text-[10px]">
                  <Cpu className="h-2.5 w-2.5" />
                  {intelligent.provider_used ? `${intelligent.provider_used}: ` : ""}
                  {intelligent.model_used.split("/").pop()}
                </span>
              )}
              {intelligent.fallback_used && (
                <span
                  className="inline-flex items-center rounded-full bg-amber-500/15 border border-amber-400/30 px-2 py-0.5 text-[10px] text-amber-200"
                  title={intelligent.fallback_reason || "Fallback model used"}
                >
                  Fallback
                </span>
              )}
            </div>
          </div>

          <div className="flex-1 text-sm text-white/95 whitespace-pre-wrap break-words leading-relaxed">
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
