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
    activeClass: "bg-blue-500/20 border-blue-400/50 text-blue-200 shadow-sm shadow-blue-500/20",
  },
  {
    id: "groq",
    label: "Groq",
    activeClass: "bg-orange-500/20 border-orange-400/50 text-orange-200 shadow-sm shadow-orange-500/20",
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
            "inline-flex items-center gap-1 rounded-xl border border-white/10 bg-white/5 p-0.5",
            disabled && "opacity-50 pointer-events-none",
          )}
          role="group"
          aria-label="LLM Provider Selector"
        >
          <Server className="ml-2 mr-0.5 h-3.5 w-3.5 text-slate-300 hidden sm:inline" aria-hidden />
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
                  "inline-flex items-center gap-1.5 rounded-lg border border-transparent px-2.5 py-1 text-xs font-medium transition-all",
                  isSelected
                    ? opt.activeClass
                    : "text-slate-300 hover:bg-white/10 hover:text-white",
                )}
              >
                <span
                  className={cn(
                    "h-1.5 w-1.5 rounded-full shrink-0",
                    isConfigured ? "bg-emerald-400" : "bg-amber-400",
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
      <TooltipContent side="bottom" align="end" className="max-w-[20rem]">
        <p className="font-medium text-white">LLM Provider Isolation</p>
        <p className="mt-1 text-[11px] text-white/80 leading-snug">
          Routes every LLM operation across Existing RAG and Intelligent RAG
          (profiling, planning, refinement, answer generation) strictly through{" "}
          <span className="font-semibold text-white">
            {value === "groq" ? "Groq" : "OpenRouter"}
          </span>
          .
          {activeInfo && !activeInfo.configured && (
            <span className="mt-1 block text-amber-300">
              Note: {activeInfo.label} API key is currently missing in backend .env.
            </span>
          )}
        </p>
      </TooltipContent>
    </Tooltip>
  );
}
