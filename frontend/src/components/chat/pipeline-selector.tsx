/**
 * PipelineSelector Component
 *
 * Lets users switch between:
 * - Existing RAG (baseline 7-agent pipeline)
 * - Intelligent RAG (LLM query planning, multi-query FAISS retrieval, fusion, reranking)
 */

import { BrainCircuit, Zap, GitCompare } from "lucide-react";
import type { RagPipelineId } from "@/types";
import { cn } from "@/lib/utils";

export interface PipelineSelectorProps {
  value: RagPipelineId;
  onChange: (pipeline: RagPipelineId) => void;
  compareMode: boolean;
  onToggleCompareMode: () => void;
  disabled?: boolean;
}

const PIPELINE_OPTIONS: {
  id: RagPipelineId;
  title: string;
  subtitle: string;
  badge: string;
}[] = [
  {
    id: "existing",
    title: "Existing RAG",
    subtitle: "Standard retrieval using the baseline 7-agent RAG architecture.",
    badge: "Baseline",
  },
  {
    id: "intelligent",
    title: "Intelligent RAG",
    subtitle:
      "LLM objective understanding, domain-aware query planning, multi-query FAISS retrieval, reranking & citation check.",
    badge: "Planner + Multi-Query",
  },
];

export function PipelineSelector({
  value,
  onChange,
  compareMode,
  onToggleCompareMode,
  disabled = false,
}: PipelineSelectorProps) {
  return (
    <div className="mb-4 rounded-2xl border border-white/10 bg-white/[0.04] p-3 backdrop-blur-sm">
      <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wider text-white/80">
            RAG Execution Pipeline
          </p>
          <p className="text-[11px] text-slate-300">
            Choose a pipeline for your question or enable Comparison Mode to run both side-by-side.
          </p>
        </div>

        <button
          type="button"
          disabled={disabled}
          onClick={onToggleCompareMode}
          className={cn(
            "inline-flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-medium transition-all",
            compareMode
              ? "border-sky-400/50 bg-sky-500/20 text-sky-200 shadow-sm shadow-sky-500/20"
              : "border-white/15 bg-white/5 text-white/85 hover:bg-white/10",
            disabled && "cursor-not-allowed opacity-50",
          )}
          aria-pressed={compareMode}
        >
          <GitCompare className="h-3.5 w-3.5" />
          {compareMode ? "Comparison Mode: ON" : "Compare Both Pipelines"}
        </button>
      </div>

      <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
        {PIPELINE_OPTIONS.map((opt) => {
          const isSelected = !compareMode && value === opt.id;
          const Icon = opt.id === "existing" ? Zap : BrainCircuit;
          return (
            <button
              key={opt.id}
              type="button"
              disabled={disabled}
              onClick={() => {
                if (compareMode) onToggleCompareMode();
                onChange(opt.id);
              }}
              className={cn(
                "flex items-start gap-3 rounded-xl border p-3 text-left transition-all",
                isSelected
                  ? opt.id === "intelligent"
                    ? "border-purple-400/50 bg-purple-500/15 shadow-[0_0_24px_-8px_rgba(168,85,247,0.45)]"
                    : "border-emerald-400/50 bg-emerald-500/15 shadow-[0_0_24px_-8px_rgba(16,185,129,0.4)]"
                  : "border-white/10 bg-white/[0.03] hover:border-white/20 hover:bg-white/[0.06]",
                disabled && "cursor-not-allowed opacity-60",
              )}
              aria-pressed={isSelected}
            >
              <div
                className={cn(
                  "mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border",
                  opt.id === "intelligent"
                    ? "border-purple-400/30 bg-purple-500/15 text-purple-300"
                    : "border-emerald-400/30 bg-emerald-500/15 text-emerald-300",
                )}
              >
                <Icon className="h-4 w-4" />
              </div>

              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-sm font-semibold text-white">
                    {opt.title}
                  </span>
                  <span
                    className={cn(
                      "rounded-full px-2 py-0.5 text-[10px] font-medium",
                      opt.id === "intelligent"
                        ? "bg-purple-500/20 text-purple-200"
                        : "bg-emerald-500/20 text-emerald-200",
                    )}
                  >
                    {opt.badge}
                  </span>
                  {isSelected && (
                    <span className="ml-auto text-[10px] font-semibold uppercase tracking-wide text-sky-300">
                      Active
                    </span>
                  )}
                </div>
                <p className="mt-1 text-xs leading-relaxed text-slate-300">
                  {opt.subtitle}
                </p>
              </div>
            </button>
          );
        })}
      </div>
    </div>
  );
}
