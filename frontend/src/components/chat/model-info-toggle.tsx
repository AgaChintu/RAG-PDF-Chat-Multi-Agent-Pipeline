/**
 * ModelInfoToggle
 *
 * Collapsible panel summarizing AI models, active selection, and backend API key hints.
 *
 * ``providerEnv`` maps UI provider slug → typical env var name (documentation only, not read from env in the browser).
 */

import * as React from "react";
import { motion, AnimatePresence } from "framer-motion";
import { ChevronDown, Cpu, Sparkles } from "lucide-react";
import { cn } from "@/lib/utils";
import { AI_MODELS } from "@/types";

const providerEnv: Record<string, string> = {
  openrouter: "OPENROUTER_API_KEY",
  groq: "GROQ_API_KEY",
  gemini: "GOOGLE_API_KEY",
  openai: "OPENAI_DIRECT_API_KEY",
  huggingface: "HF_API_KEY",
};

const providerBadge: Record<string, string> = {
  openrouter: "border-blue-200 text-[#1D4ED8] bg-blue-50",
  groq: "border-orange-200 text-orange-800 bg-orange-50",
  openai: "border-emerald-200 text-emerald-800 bg-emerald-50",
  gemini: "border-cyan-200 text-cyan-800 bg-cyan-50",
  huggingface: "border-amber-200 text-amber-800 bg-amber-50",
};

export interface ModelInfoToggleProps {
  selectedModel: string;
  /** Label from the model picker (matches live /models when you’ve chosen one). */
  activeModelName: string;
  activeProvider: string;
}

export function ModelInfoToggle({
  selectedModel,
  activeModelName,
  activeProvider,
}: ModelInfoToggleProps) {
  const [open, setOpen] = React.useState(false);

  return (
    <div className="relative overflow-hidden rounded-2xl border border-[#D1D5DB] bg-white px-5 shadow-xs">
      <div className="pointer-events-none absolute inset-y-0 left-0 w-1.5 bg-[#2563EB]" />
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        className="relative flex w-full items-center justify-between gap-4 py-4 pl-2 text-left transition-colors hover:bg-gray-50/70"
        aria-expanded={open}
      >
        <div className="flex min-w-0 flex-1 items-center gap-3.5">
          <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl border border-blue-200 bg-blue-50">
            <Sparkles className="h-5 w-5 text-[#2563EB]" />
          </div>
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2.5">
              <span className="text-xl font-bold text-[#111827]">
                Models &amp; API Setup
              </span>
              <span
                className={cn(
                  "inline-flex items-center gap-1.5 rounded-full border px-3 py-0.5 text-sm font-semibold",
                  providerBadge[activeProvider] ?? "border-[#D1D5DB] text-[#111827] bg-gray-100",
                )}
              >
                <span className="relative flex h-2 w-2">
                  <span className="relative inline-flex h-2 w-2 rounded-full bg-emerald-600" />
                </span>
                Active: {activeModelName}
              </span>
            </div>
            <p className="mt-1 text-base leading-relaxed text-[#374151]">
              <span className="font-semibold text-[#111827]">
                {activeModelName}
              </span>{" "}
              ({activeProvider}) runs each question strictly on your selected provider.
            </p>
          </div>
        </div>
        <ChevronDown
          className={cn(
            "h-6 w-6 shrink-0 text-[#4B5563] transition-transform duration-300",
            open && "rotate-180",
          )}
        />
      </button>

      <AnimatePresence initial={false}>
        {open && (
          <motion.div
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: "auto", opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            transition={{ duration: 0.25, ease: [0.22, 1, 0.36, 1] }}
            className="overflow-hidden border-t border-[#D1D5DB]"
          >
            <div className="max-h-[min(24rem,55vh)] space-y-3 overflow-y-auto py-4 pl-2">
              <p className="text-base leading-relaxed text-[#374151]">
                Answers use your selected model and provider. Configure API keys in{" "}
                <code className="rounded bg-gray-100 px-1.5 py-0.5 text-sm text-[#111827] border border-[#D1D5DB]">
                  backend/.env
                </code>
                .
              </p>
              <ul className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                {AI_MODELS.map((model) => {
                  const isActive = model.id === selectedModel;
                  const env = providerEnv[model.provider] ?? "OPENROUTER_API_KEY";
                  return (
                    <li
                      key={model.id}
                      className={cn(
                        "rounded-xl border px-4 py-3 transition-colors",
                        isActive
                          ? "border-[#2563EB] bg-blue-50/70"
                          : "border-[#D1D5DB] bg-[#F8FAFC]",
                      )}
                    >
                      <div className="flex flex-wrap items-center gap-2">
                        <Cpu className="h-4 w-4 shrink-0 text-[#2563EB]" />
                        <span className="text-base font-bold text-[#111827]">{model.name}</span>
                        <span
                          className={cn(
                            "rounded-full border px-2.5 py-0.5 text-sm font-semibold",
                            providerBadge[model.provider] ?? "border-[#D1D5DB] text-[#374151]",
                          )}
                        >
                          {model.provider}
                        </span>
                        {isActive && (
                          <span className="rounded-full border border-emerald-300 bg-emerald-50 px-2.5 py-0.5 text-sm font-semibold text-emerald-800">
                            Selected
                          </span>
                        )}
                        {model.isDefault && !isActive && (
                          <span className="rounded-full border border-[#D1D5DB] bg-white px-2.5 py-0.5 text-sm font-medium text-[#374151]">
                            Default
                          </span>
                        )}
                      </div>
                      {model.description && (
                        <p className="mt-1 text-base text-[#374151]">{model.description}</p>
                      )}
                      <p className="mt-1.5 font-mono text-sm text-[#4B5563]">
                        Key: {env}
                      </p>
                    </li>
                  );
                })}
              </ul>
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
