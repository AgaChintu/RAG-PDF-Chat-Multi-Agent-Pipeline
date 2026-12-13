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
    <div className="mb-5 rounded-2xl border border-[#D1D5DB] bg-white p-4 sm:p-5 shadow-xs">
      <div className="mb-3.5 flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="text-base font-bold uppercase tracking-wider text-[#111827]">
            RAG Execution Pipeline
          </p>
          <p className="text-lg text-[#374151]">
            Choose a pipeline for your question or enable Comparison Mode to run both side-by-side.
          </p>
        </div>

        <button
          type="button"
          disabled={disabled}
          onClick={onToggleCompareMode}
          className={cn(
            "inline-flex items-center gap-2 rounded-xl border px-4 py-2.5 text-base font-semibold transition-colors",
            compareMode
              ? "border-[#2563EB] bg-[#2563EB] text-white shadow-xs"
              : "border-[#D1D5DB] bg-[#F8FAFC] text-[#111827] hover:bg-gray-100 hover:border-[#9CA3AF]",
            disabled && "cursor-not-allowed opacity-50",
          )}
          aria-pressed={compareMode}
        >
          <GitCompare className="h-5 w-5" />
          {compareMode ? "Comparison Mode: ON" : "Compare Both Pipelines"}
        </button>
      </div>

      <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2">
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
                "flex items-start gap-3.5 rounded-xl border p-4 text-left transition-all",
                isSelected
                  ? opt.id === "intelligent"
                    ? "border-purple-600 bg-purple-50/70 ring-2 ring-purple-600/20"
                    : "border-[#2563EB] bg-blue-50/70 ring-2 ring-[#2563EB]/20"
                  : "border-[#D1D5DB] bg-white hover:border-[#9CA3AF] hover:bg-[#F8FAFC]",
                disabled && "cursor-not-allowed opacity-60",
              )}
              aria-pressed={isSelected}
            >
              <div
                className={cn(
                  "mt-0.5 flex h-11 w-11 shrink-0 items-center justify-center rounded-xl border",
                  opt.id === "intelligent"
                    ? "border-purple-200 bg-purple-100 text-purple-700"
                    : "border-blue-200 bg-blue-100 text-[#2563EB]",
                )}
              >
                <Icon className="h-6 w-6" />
              </div>

              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-xl font-bold text-[#111827]">
                    {opt.title}
                  </span>
                  <span
                    className={cn(
                      "rounded-full px-2.5 py-0.5 text-sm font-semibold border",
                      opt.id === "intelligent"
                        ? "bg-purple-50 text-purple-800 border-purple-200"
                        : "bg-blue-50 text-[#1D4ED8] border-blue-200",
                    )}
                  >
                    {opt.badge}
                  </span>
                  {isSelected && (
                    <span className="ml-auto text-sm font-bold uppercase tracking-wide text-[#2563EB]">
                      Active
                    </span>
                  )}
                </div>
                <p className="mt-1.5 text-base leading-relaxed text-[#374151]">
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
