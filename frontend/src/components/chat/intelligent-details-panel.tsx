/**
 * IntelligentDetailsPanel Component
 *
 * Displays structured, transparent Intelligent RAG metadata (without internal
 * chain-of-thought): Document Profile, Query Planner objective & domain framework,
 * generated search queries, retrieved evidence chunks, citation check, and timings.
 */

import * as React from "react";
import {
  ChevronDown,
  ChevronRight,
  Search,
  Layers,
  FileSearch,
  CheckCircle2,
  AlertTriangle,
  Clock,
} from "lucide-react";
import type { IntelligentPipelineTrace } from "@/types";

export interface IntelligentDetailsPanelProps {
  trace: IntelligentPipelineTrace;
  defaultOpen?: boolean;
}

export function IntelligentDetailsPanel({
  trace,
  defaultOpen = false,
}: IntelligentDetailsPanelProps) {
  const [open, setOpen] = React.useState(defaultOpen);
  const { query_plan, retrieved_chunks, retrieval_quality, citation_validation, document_profile } =
    trace;

  return (
    <div className="mt-2 rounded-xl border border-purple-400/20 bg-slate-950/50 text-xs text-slate-200">
      <button
        type="button"
        onClick={() => setOpen((p) => !p)}
        className="flex w-full items-center justify-between gap-2 px-3 py-2 text-left hover:bg-white/5 rounded-xl transition-colors"
      >
        <span className="inline-flex items-center gap-1.5 font-medium text-purple-200">
          {open ? (
            <ChevronDown className="h-3.5 w-3.5" />
          ) : (
            <ChevronRight className="h-3.5 w-3.5" />
          )}
          Intelligent Pipeline Details
          <span className="rounded-md bg-purple-500/20 px-1.5 py-0.5 text-[10px] text-purple-200">
            {query_plan.search_queries.length} queries · {retrieved_chunks.length} chunks
          </span>
        </span>
        <span className="inline-flex items-center gap-1 text-[11px] text-slate-400">
          <Clock className="h-3 w-3" />
          {trace.stage_timings_ms.total_ms
            ? `${(trace.stage_timings_ms.total_ms / 1000).toFixed(2)}s`
            : "—"}
        </span>
      </button>

      {open && (
        <div className="space-y-3 border-t border-white/10 p-3">
          {/* Objective & Domain */}
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            <div className="rounded-lg border border-white/10 bg-white/[0.03] p-2.5">
              <p className="text-[10px] font-semibold uppercase tracking-wide text-purple-300">
                Analyzed Objective &amp; Domain
              </p>
              <p className="mt-1 text-white">{query_plan.user_objective}</p>
              <p className="mt-1 text-[11px] text-slate-300">
                Type: <span className="text-white">{query_plan.document_type}</span> · Domain:{" "}
                <span className="text-white">{query_plan.domain}</span> ({query_plan.industry})
              </p>
              {query_plan.used_fallback && (
                <p className="mt-1 text-[11px] text-amber-300">
                  Fallback planner used: {query_plan.fallback_reason}
                </p>
              )}
            </div>

            {document_profile && (
              <div className="rounded-lg border border-white/10 bg-white/[0.03] p-2.5">
                <p className="text-[10px] font-semibold uppercase tracking-wide text-sky-300">
                  Document Profile ({document_profile.generated_by})
                </p>
                <p className="mt-1 text-white truncate">{document_profile.title}</p>
                <p className="mt-1 text-[11px] text-slate-300">
                  {document_profile.total_pages} page(s) · {document_profile.total_chunks} chunks
                </p>
                {document_profile.detected_sections.length > 0 && (
                  <p className="mt-1 text-[11px] text-slate-300 line-clamp-2">
                    Sections: {document_profile.detected_sections.slice(0, 6).join(", ")}
                  </p>
                )}
              </div>
            )}
          </div>

          {/* Evaluation Framework */}
          {query_plan.evaluation_framework.length > 0 && (
            <div>
              <p className="mb-1.5 inline-flex items-center gap-1 text-[11px] font-semibold text-white">
                <Layers className="h-3.5 w-3.5 text-purple-300" />
                Evaluation Framework ({retrieval_quality.dimensions_covered.length}/
                {retrieval_quality.dimensions_total} covered)
              </p>
              <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
                {query_plan.evaluation_framework.map((dim, idx) => {
                  const isMissing = retrieval_quality.missing_dimensions.includes(dim.dimension);
                  return (
                    <div
                      key={`${dim.dimension}-${idx}`}
                      className="rounded-lg border border-white/10 bg-white/[0.02] p-2"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-medium text-white">{dim.dimension}</span>
                        <span
                          className={`rounded px-1.5 py-0.5 text-[10px] ${
                            isMissing
                              ? "bg-amber-500/20 text-amber-200"
                              : "bg-emerald-500/20 text-emerald-200"
                          }`}
                        >
                          {dim.importance} · {isMissing ? "unverified" : "evidenced"}
                        </span>
                      </div>
                      {dim.required_competencies.length > 0 && (
                        <p className="mt-1 text-[11px] text-slate-300">
                          {dim.required_competencies.slice(0, 6).join(", ")}
                        </p>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {/* Generated Search Queries */}
          <div>
            <p className="mb-1.5 inline-flex items-center gap-1 text-[11px] font-semibold text-white">
              <Search className="h-3.5 w-3.5 text-sky-300" />
              Generated Search Queries ({query_plan.search_queries.length})
            </p>
            <div className="space-y-1">
              {query_plan.search_queries.map((q, i) => (
                <div
                  key={`${q.query}-${i}`}
                  className="flex flex-wrap items-baseline justify-between gap-2 rounded-lg border border-white/10 bg-white/[0.02] px-2.5 py-1.5"
                >
                  <span className="text-white/95">{q.query}</span>
                  <span className="text-[10px] text-slate-400">
                    {q.dimension} · {q.priority}
                  </span>
                </div>
              ))}
            </div>
          </div>

          {/* Retrieved Chunks */}
          <div>
            <p className="mb-1.5 inline-flex items-center gap-1 text-[11px] font-semibold text-white">
              <FileSearch className="h-3.5 w-3.5 text-emerald-300" />
              Retrieved Evidence ({retrieved_chunks.length} ranked chunks)
            </p>
            <div className="max-h-48 space-y-1.5 overflow-y-auto pr-1">
              {retrieved_chunks.map((c) => (
                <div
                  key={c.chunk_id}
                  className="rounded-lg border border-white/10 bg-white/[0.02] p-2"
                >
                  <div className="flex flex-wrap items-center justify-between gap-1 text-[10px] text-slate-300">
                    <span className="font-semibold text-emerald-300">
                      Page {c.display_page} · Chunk #{c.chunk_index >= 0 ? c.chunk_index : 0}
                    </span>
                    <span>
                      hits: {c.query_hit_count} · rrf: {c.rrf_score.toFixed(4)} · rerank:{" "}
                      {c.rerank_score.toFixed(3)}
                    </span>
                  </div>
                  <p className="mt-1 text-[11px] text-slate-200 line-clamp-3">{c.text}</p>
                </div>
              ))}
            </div>
          </div>

          {/* Citation Validation & Telemetry */}
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-white/10 bg-white/[0.03] px-2.5 py-2 text-[11px]">
            <span className="inline-flex items-center gap-1.5">
              {citation_validation.has_unverified_citations ? (
                <AlertTriangle className="h-3.5 w-3.5 text-amber-300" />
              ) : (
                <CheckCircle2 className="h-3.5 w-3.5 text-emerald-300" />
              )}
              <span className="text-slate-200">{citation_validation.validation_note}</span>
            </span>
            <span className="text-slate-400">
              LLM calls: {trace.llm_calls}
              {trace.token_usage.total_tokens != null
                ? ` · Tokens: ${trace.token_usage.total_tokens}`
                : ""}
            </span>
          </div>
        </div>
      )}
    </div>
  );
}
