/**
 * ProviderSelector Component
 *
 * Lets the user switch the entire RAG execution backend (Pipeline 1 & Pipeline 2,
 * including query planning, document profiling, refinement, and answer generation)
 * strictly between OpenRouter and Groq.
 */

import * as React from "react";
import { Server } from "lucide-react";
import { cn } from "@/lib/utils";
import type { LlmProviderId, ProviderSummaryInfo } from "@/types";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";

export interface ProviderSelectorProps {
  value: LlmProviderId;
  providers?: ProviderSummaryInfo[];
  onChange: (provider: LlmProviderId) => void;
  disabled?: boolean;
}

const PROVIDER_OPTIONS: {
  id: LlmProviderId;
  label: string;
  activeClass: string;
}[] = [
  {
    id: "openrouter",
    label: "OpenRouter",
    activeClass: "bg-[#2563EB] border-[#2563EB] text-white shadow-xs",
  },
  {
    id: "groq",
    label: "Groq",
    activeClass: "bg-orange-600 border-orange-600 text-white shadow-xs",
  },
];

export function ProviderSelector({
  value,
  providers,
  onChange,
  disabled = false,
}: ProviderSelectorProps) {
  const statusById = React.useMemo(() => {
    const map = new Map<string, ProviderSummaryInfo>();
    for (const p of providers ?? []) {
      map.set(p.id, p);
    }
    return map;
  }, [providers]);

  const activeInfo = statusById.get(value);

  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <div
          className={cn(
            "inline-flex items-center gap-1 rounded-xl border border-[#D1D5DB] bg-white p-1 shadow-xs",
            disabled && "opacity-50 pointer-events-none",
          )}
          role="group"
          aria-label="LLM Provider Selector"
        >
          <Server className="ml-2 mr-1 h-4 w-4 text-[#4B5563] hidden sm:inline" aria-hidden />
          {PROVIDER_OPTIONS.map((opt) => {
            const info = statusById.get(opt.id);
            const isSelected = value === opt.id;
            const isConfigured = info ? info.configured : true;

            return (
              <button
                key={opt.id}
                type="button"
                disabled={disabled}
                onClick={() => {
                  if (opt.id !== value) onChange(opt.id);
                }}
                aria-pressed={isSelected}
                className={cn(
                  "inline-flex items-center gap-1.5 rounded-lg border border-transparent px-3 py-1.5 text-base font-semibold transition-colors",
                  isSelected
                    ? opt.activeClass
                    : "text-[#374151] hover:bg-gray-100 hover:text-[#111827]",
                )}
              >
                <span
                  className={cn(
                    "h-2 w-2 rounded-full shrink-0",
                    isConfigured
                      ? isSelected ? "bg-emerald-200" : "bg-emerald-600"
                      : "bg-amber-400",
                  )}
                  title={
                    isConfigured
                      ? `${opt.label} API key configured`
                      : `${opt.label} API key not configured`
                  }
                />
                <span>{opt.label}</span>
              </button>
            );
          })}
        </div>
      </TooltipTrigger>
      <TooltipContent side="bottom" align="end" className="max-w-[22rem]">
        <p className="font-bold text-[#111827] text-base">LLM Provider Isolation</p>
        <p className="mt-1 text-sm text-[#374151] leading-snug">
          Routes every LLM operation across Existing RAG and Intelligent RAG
          (profiling, planning, refinement, answer generation) strictly through{" "}
          <span className="font-bold text-[#111827]">
            {value === "groq" ? "Groq" : "OpenRouter"}
          </span>
          .
          {activeInfo && !activeInfo.configured && (
            <span className="mt-1.5 block font-medium text-amber-700">
              Note: {activeInfo.label} API key is currently missing in backend .env.
            </span>
          )}
        </p>
      </TooltipContent>
    </Tooltip>
  );
}
