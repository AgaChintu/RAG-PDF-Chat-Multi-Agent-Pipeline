/**
 * ModelSelector Component
 *
 * Dropdown for selecting which AI model to use for chat.
 * Fetches live models from backend on mount, falls back to static list.
 *
 * If ``/models`` fails (offline backend), the static ``AI_MODELS`` list still lets devs click around.
 */

import * as React from "react";
import { motion, AnimatePresence } from "framer-motion";
import { ChevronDown, Cpu, Check } from "lucide-react";
import { cn } from "@/lib/utils";
import {
  AI_MODELS,
  type AIModel,
  type LlmProviderId,
  type ProviderSummaryInfo,
} from "@/types";
import { API_ENDPOINTS, joinApiUrl } from "@/lib/constants";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";

export interface ModelCatalogPayload {
  models: AIModel[];
  defaultProvider?: string;
  defaultModel?: string;
  providers?: ProviderSummaryInfo[];
}

export interface ModelSelectorProps {
  value: string;
  selectedProvider?: LlmProviderId;
  onChange: (model: AIModel) => void;
  onCatalogLoaded?: (catalog: ModelCatalogPayload) => void;
  disabled?: boolean;
}

const providerColor: Record<string, string> = {
  openrouter: "text-[#1D4ED8] bg-blue-50 border border-blue-200",
  groq: "text-orange-800 bg-orange-50 border border-orange-200",
  openai: "text-emerald-800 bg-emerald-50 border border-emerald-200",
  gemini: "text-cyan-800 bg-cyan-50 border border-cyan-200",
  huggingface: "text-amber-800 bg-amber-50 border border-amber-200",
};

export function ModelSelector({
  value,
  selectedProvider,
  onChange,
  onCatalogLoaded,
  disabled = false,
}: ModelSelectorProps) {
  const [isOpen, setIsOpen] = React.useState(false);
  const [models, setModels] = React.useState<AIModel[]>(AI_MODELS);
  const [menuTop, setMenuTop] = React.useState<number | null>(null);
  const [isMobileViewport, setIsMobileViewport] = React.useState(false);
  const ref = React.useRef<HTMLDivElement>(null);
  const triggerRef = React.useRef<HTMLButtonElement>(null);
  const onCatalogLoadedRef = React.useRef(onCatalogLoaded);
  onCatalogLoadedRef.current = onCatalogLoaded;

  // Fetch available models & provider statuses from backend once
  React.useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const res = await fetch(joinApiUrl(API_ENDPOINTS.MODELS));
        if (!res.ok) return;
        const data = await res.json();
        if (
          !cancelled &&
          Array.isArray(data.models) &&
          data.models.length > 0
        ) {
          // Normalize backend schema to frontend AIModel shape.
          const live: AIModel[] = data.models.map(
            (m: {
              id: string;
              name: string;
              provider: string;
              is_default: boolean;
            }) => ({
              id: m.id,
              name: m.name,
              provider: m.provider,
              isDefault: m.is_default,
            }),
          );
          setModels(live);
          onCatalogLoadedRef.current?.({
            models: live,
            defaultProvider:
              typeof data.default_provider === "string"
                ? data.default_provider
                : undefined,
            defaultModel:
              typeof data.default_model === "string"
                ? data.default_model
                : undefined,
            providers: Array.isArray(data.providers)
              ? (data.providers as ProviderSummaryInfo[])
              : undefined,
          });
        }
      } catch {
        /* keep static fallback */
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  React.useEffect(() => {
    const updateViewport = () => setIsMobileViewport(window.innerWidth < 640);
    updateViewport();
    window.addEventListener("resize", updateViewport);
    return () => window.removeEventListener("resize", updateViewport);
  }, []);

  const visibleModels = React.useMemo(() => {
    if (!selectedProvider) return models;
    const filtered = models.filter((m) => m.provider === selectedProvider);
    return filtered.length > 0 ? filtered : models;
  }, [models, selectedProvider]);

  const selected =
    visibleModels.find((m) => m.id === value) ?? visibleModels[0];
  // Fallback ensures UI stays stable if persisted value belongs to another provider.

  React.useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) {
        setIsOpen(false);
      }
    };
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  React.useEffect(() => {
    if (!isOpen) return;

    const syncPosition = () => {
      const rect = triggerRef.current?.getBoundingClientRect();
      if (!rect) return;
      setMenuTop(rect.bottom + 8);
    };

    syncPosition();
    window.addEventListener("resize", syncPosition);
    window.addEventListener("scroll", syncPosition, true);
    return () => {
      window.removeEventListener("resize", syncPosition);
      window.removeEventListener("scroll", syncPosition, true);
    };
  }, [isOpen]);

  return (
    <div ref={ref} className="relative">
      <Tooltip>
        {/* Span trigger: disabled <button> does not receive pointer events in
            some browsers; the wrapper still gets hover so the tooltip works. */}
        <TooltipTrigger asChild>
          <span
            className={cn(
              "inline-flex rounded-xl align-middle",
              disabled && "cursor-not-allowed",
            )}
          >
            <button
              ref={triggerRef}
              type="button"
              disabled={disabled}
              onClick={() => setIsOpen((prev) => !prev)}
              className={cn(
                "flex items-center gap-2 px-3.5 py-2 rounded-xl text-base font-semibold",
                "bg-white border border-[#D1D5DB] text-[#111827] shadow-xs",
                "hover:bg-gray-50 hover:border-[#9CA3AF] transition-colors",
                "disabled:pointer-events-none disabled:opacity-50 disabled:cursor-not-allowed",
              )}
              aria-label={`Chat model: ${selected?.name ?? "Select model"}. Open menu to change.`}
            >
              <Cpu className="w-4 h-4 text-[#2563EB]" aria-hidden />
              <span className="hidden sm:inline sm:max-w-[260px] lg:max-w-[300px] truncate">
                {selected?.name ?? "Select model"}
              </span>
              <ChevronDown
                className={cn(
                  "w-4 h-4 text-[#4B5563] transition-transform shrink-0",
                  isOpen && "rotate-180",
                )}
                aria-hidden
              />
            </button>
          </span>
        </TooltipTrigger>
        <TooltipContent side="bottom" align="end" className="max-w-[20rem]">
          <p className="font-bold text-[#111827] text-base">Chat model</p>
          <p className="mt-1 text-sm text-[#374151] leading-snug">
            Choose which LLM generates answers for this thread. Active:{" "}
            <span className="font-semibold text-[#111827]">
              {selected?.name ?? "—"}
            </span>
            .
          </p>
        </TooltipContent>
      </Tooltip>

      <AnimatePresence>
        {isOpen && (
          <motion.div
            initial={{ opacity: 0, y: -8, scale: 0.95 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: -8, scale: 0.95 }}
            transition={{ duration: 0.15 }}
            className="fixed inset-x-2 z-50 sm:absolute sm:inset-x-auto sm:right-0 sm:top-full sm:mt-2 w-auto sm:w-96 rounded-xl bg-white border border-[#D1D5DB] shadow-2xl overflow-hidden max-h-[min(24rem,62vh)] overflow-y-auto"
            style={{ top: isMobileViewport ? (menuTop ?? undefined) : undefined }}
          >
            <div className="p-2">
              {visibleModels.map((model) => (
                <button
                  key={model.id}
                  type="button"
                  onClick={() => {
                    setIsOpen(false);
                    if (model.id !== value) onChange(model);
                  }}
                  className={cn(
                    "w-full flex items-start gap-3 px-3.5 py-3 rounded-lg text-left",
                    "hover:bg-gray-100 transition-colors",
                    model.id === value && "bg-blue-50 border border-blue-200",
                  )}
                >
                  <div className="flex-1 min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-base font-bold text-[#111827] truncate">
                        {model.name}
                      </span>
                      <span
                        className={cn(
                          "text-sm px-2.5 py-0.5 rounded-full font-semibold",
                          providerColor[model.provider] ?? "text-[#374151] bg-gray-100",
                        )}
                      >
                        {model.provider}
                      </span>
                      {model.isDefault && (
                        <span className="text-sm px-2.5 py-0.5 rounded-full bg-blue-100 text-[#1D4ED8] font-semibold">
                          Default
                        </span>
                      )}
                    </div>
                    {model.description && (
                      <p className="text-sm text-[#374151] mt-1 line-clamp-2">
                        {model.description}
                      </p>
                    )}
                  </div>
                  {model.id === value && (
                    <Check className="w-5 h-5 text-[#2563EB] shrink-0 mt-0.5" />
                  )}
                </button>
              ))}
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
