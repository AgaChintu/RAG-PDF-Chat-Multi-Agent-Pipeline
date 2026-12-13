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
    <div className="mt-3 rounded-xl border border-[#D1D5DB] bg-white text-base text-[#111827] shadow-xs">
      <button
        type="button"
        onClick={() => setOpen((p) => !p)}
        className="flex w-full items-center justify-between gap-2 px-4 py-3 text-left hover:bg-gray-50 rounded-xl transition-colors"
      >
        <span className="inline-flex flex-wrap items-center gap-2 font-bold text-[#111827]">
          {open ? (
            <ChevronDown className="h-5 w-5 text-[#2563EB]" />
          ) : (
            <ChevronRight className="h-5 w-5 text-[#2563EB]" />
          )}
          Intelligent Pipeline Details
          <span className="rounded-full border border-purple-200 bg-purple-50 px-2.5 py-0.5 text-sm font-semibold text-purple-800">
            {query_plan.search_queries.length} queries &bull; {retrieved_chunks.length} chunks
          </span>
        </span>
        <span className="inline-flex items-center gap-1.5 text-sm font-medium text-[#4B5563]">
          <Clock className="h-4 w-4" />
          {trace.stage_timings_ms.total_ms
            ? `${(trace.stage_timings_ms.total_ms / 1000).toFixed(2)}s`
            : "—"}
        </span>
      </button>

      {open && (
        <div className="space-y-4 border-t border-[#D1D5DB] p-4 bg-[#F8FAFC]">
          {/* Objective & Domain */}
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="rounded-xl border border-[#D1D5DB] bg-white p-3.5">
              <p className="text-sm font-bold uppercase tracking-wide text-purple-700">
                Analyzed Objective &amp; Domain
              </p>
              <p className="mt-1.5 text-base font-medium text-[#111827]">{query_plan.user_objective}</p>
              <p className="mt-1.5 text-sm text-[#374151]">
                Type: <span className="font-semibold text-[#111827]">{query_plan.document_type}</span> &bull; Domain:{" "}
                <span className="font-semibold text-[#111827]">{query_plan.domain}</span> ({query_plan.industry})
              </p>
              {query_plan.used_fallback && (
                <p className="mt-1.5 text-sm font-medium text-amber-700">
                  Fallback planner used: {query_plan.fallback_reason}
                </p>
              )}
            </div>

            {document_profile && (
              <div className="rounded-xl border border-[#D1D5DB] bg-white p-3.5">
                <p className="text-sm font-bold uppercase tracking-wide text-[#2563EB]">
                  Document Profile ({document_profile.generated_by})
                </p>
                <p className="mt-1.5 text-base font-medium text-[#111827] truncate">{document_profile.title}</p>
                <p className="mt-1.5 text-sm text-[#374151]">
                  {document_profile.total_pages} page(s) &bull; {document_profile.total_chunks} chunks
                </p>
                {document_profile.detected_sections.length > 0 && (
                  <p className="mt-1.5 text-sm text-[#4B5563] line-clamp-2">
                    Sections: {document_profile.detected_sections.slice(0, 6).join(", ")}
                  </p>
                )}
              </div>
            )}
          </div>

          {/* Evaluation Framework */}
          {query_plan.evaluation_framework.length > 0 && (
            <div>
              <p className="mb-2 inline-flex items-center gap-1.5 text-base font-bold text-[#111827]">
                <Layers className="h-4 w-4 text-purple-700" />
                Evaluation Framework ({retrieval_quality.dimensions_covered.length}/
                {retrieval_quality.dimensions_total} covered)
              </p>
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                {query_plan.evaluation_framework.map((dim, idx) => {
                  const isMissing = retrieval_quality.missing_dimensions.includes(dim.dimension);
                  return (
                    <div
                      key={`${dim.dimension}-${idx}`}
                      className="rounded-xl border border-[#D1D5DB] bg-white p-3"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold text-base text-[#111827]">{dim.dimension}</span>
                        <span
                          className={`rounded-full px-2.5 py-0.5 text-sm font-semibold border ${
                            isMissing
                              ? "bg-amber-50 text-amber-800 border-amber-200"
                              : "bg-emerald-50 text-emerald-800 border-emerald-200"
                          }`}
                        >
                          {dim.importance} &bull; {isMissing ? "unverified" : "evidenced"}
                        </span>
                      </div>
                      {dim.required_competencies.length > 0 && (
                        <p className="mt-1.5 text-sm text-[#374151]">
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
            <p className="mb-2 inline-flex items-center gap-1.5 text-base font-bold text-[#111827]">
              <Search className="h-4 w-4 text-[#2563EB]" />
              Generated Search Queries ({query_plan.search_queries.length})
            </p>
            <div className="space-y-1.5">
              {query_plan.search_queries.map((q, i) => (
                <div
                  key={`${q.query}-${i}`}
                  className="flex flex-wrap items-baseline justify-between gap-2 rounded-xl border border-[#D1D5DB] bg-white px-3.5 py-2"
                >
                  <span className="text-base text-[#111827]">{q.query}</span>
                  <span className="text-sm font-medium text-[#4B5563]">
                    {q.dimension} &bull; {q.priority}
                  </span>
                </div>
              ))}
            </div>
          </div>

          {/* Retrieved Chunks */}
          <div>
            <p className="mb-2 inline-flex items-center gap-1.5 text-base font-bold text-[#111827]">
              <FileSearch className="h-4 w-4 text-emerald-700" />
              Retrieved Evidence ({retrieved_chunks.length} ranked chunks)
            </p>
            <div className="max-h-56 space-y-2 overflow-y-auto pr-1">
              {retrieved_chunks.map((c) => (
                <div
                  key={c.chunk_id}
                  className="rounded-xl border border-[#D1D5DB] bg-white p-3"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2 text-sm text-[#374151]">
                    <span className="font-bold text-emerald-700">
                      {c.file_name} &bull;{" "}
                      {c.document_type === "docx" || c.location_label
                        ? (c.location_label ?? "Document body")
                        : `Page ${c.display_page}`}{" "}
                      &bull; Chunk #{c.chunk_index >= 0 ? c.chunk_index : 0}
                    </span>
                    <span className="font-mono text-sm text-[#4B5563]">
                      hits: {c.query_hit_count} &bull; rrf: {c.rrf_score.toFixed(4)} &bull; rerank:{" "}
                      {c.rerank_score.toFixed(3)}
                    </span>
                  </div>
                  <p className="mt-1.5 text-base text-[#374151] line-clamp-3">{c.text}</p>
                </div>
              ))}
            </div>
          </div>

          {/* Citation Validation & Telemetry */}
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#D1D5DB] bg-white px-4 py-2.5 text-base">
            <span className="inline-flex items-center gap-2">
              {citation_validation.has_unverified_citations ? (
                <AlertTriangle className="h-5 w-5 text-amber-600" />
              ) : (
                <CheckCircle2 className="h-5 w-5 text-emerald-600" />
              )}
              <span className="font-medium text-[#111827]">{citation_validation.validation_note}</span>
            </span>
            <span className="text-sm font-medium text-[#4B5563]">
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
