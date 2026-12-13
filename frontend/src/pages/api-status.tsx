/**
 * API Status — live runtime summary from ``GET /runtime-summary`` (no session header).
 */

import * as React from "react";
import { motion } from "framer-motion";
import {
  Activity,
  BookOpen,
  Boxes,
  Cpu,
  ExternalLink,
  FileJson2,
  FileText,
  KeyRound,
  MessageSquare,
  Network,
  RefreshCw,
  Settings2,
  ShieldCheck,
} from "lucide-react";
import { PageWrapper, SectionWrapper } from "@/components/layout/page-wrapper";
import { GlassCard, GlassCardContent } from "@/components/ui/glass-card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { fetchRuntimeSummary } from "@/lib/api";
import { API_BASE_URL, joinApiUrl } from "@/lib/constants";
import type { PipelineObservabilityStats, RuntimeSummary } from "@/types";
import { cn } from "@/lib/utils";

const apiStaggerRoot = {
  hidden: {},
  show: {
    transition: {
      staggerChildren: 0.09,
      delayChildren: 0.05,
    },
  },
};

const apiLineGroup = {
  hidden: {},
  show: {
    transition: {
      staggerChildren: 0.08,
      delayChildren: 0.02,
    },
  },
};

const apiButtonStrip = {
  hidden: {},
  show: {
    transition: {
      staggerChildren: 0.1,
      delayChildren: 0.04,
    },
  },
};

const apiCardRow = {
  hidden: {},
  show: {
    transition: {
      staggerChildren: 0.1,
      delayChildren: 0.04,
    },
  },
};

const apiCardInner = {
  hidden: {},
  show: {
    transition: {
      staggerChildren: 0.06,
      delayChildren: 0.02,
    },
  },
};

const apiStairItem = {
  hidden: {
    opacity: 1,
    x: 0,
    y: 6,
  },
  show: {
    opacity: 1,
    x: 0,
    y: 0,
    transition: {
      duration: 0.3,
      ease: [0.22, 1, 0.36, 1],
    },
  },
};

const apiGlassShellItem = {
  hidden: { opacity: 1, y: 10 },
  show: {
    opacity: 1,
    y: 0,
    transition: {
      duration: 0.35,
      ease: [0.22, 1, 0.36, 1],
    },
  },
};

function Sk({ className }: { className?: string }) {
  return (
    <span
      className={cn(
        "inline-block rounded-md bg-gray-200 align-middle animate-pulse",
        className,
      )}
      aria-hidden
    />
  );
}

function providerBadgeVariant(
  s: string,
): "success" | "warning" | "destructive" | "secondary" {
  if (s === "working") return "success";
  if (s === "partial") return "warning";
  if (s === "unavailable") return "destructive";
  return "secondary";
}

function ObservabilityStatsCard({
  title,
  subtitle,
  stats,
  showCache,
}: {
  title: string;
  subtitle: string;
  stats?: PipelineObservabilityStats;
  showCache?: boolean;
}) {
  const s = stats ?? {
    total_calls: 0,
    successful_calls: 0,
    failed_calls: 0,
    rate_limit_429_count: 0,
    fallback_count: 0,
    prompt_tokens: 0,
    completion_tokens: 0,
    total_tokens: 0,
    total_duration_ms: 0,
    last_provider_used: null,
    last_model_used: null,
    cache_hits: 0,
    cache_misses: 0,
    cache_hit_rate: 0,
  };
  const rows: Array<[string, string | number]> = [
    ["Total calls", s.total_calls],
    ["Success / Failed", `${s.successful_calls} / ${s.failed_calls}`],
    ["HTTP 429 errors", s.rate_limit_429_count],
    ["Fallbacks", s.fallback_count],
    ["Input / Output tokens", `${s.prompt_tokens} / ${s.completion_tokens}`],
    ["Total execution time", `${(s.total_duration_ms / 1000).toFixed(2)}s`],
    [
      "Provider / Model",
      s.last_model_used
        ? `${s.last_provider_used ?? "-"} · ${s.last_model_used}`
        : "—",
    ],
  ];
  if (showCache) {
    rows.push([
      "Cache hit rate",
      `${Math.round(s.cache_hit_rate * 100)}% (${s.cache_hits}/${s.cache_hits + s.cache_misses})`,
    ]);
  }
  return (
    <GlassCard variant="default" radius="lg" padding="default">
      <GlassCardContent className="space-y-3.5 text-base">
        <div>
          <h3 className="text-xl font-bold text-[#111827]">{title}</h3>
          <p className="text-base text-[#374151]">{subtitle}</p>
        </div>
        <div className="space-y-2 text-base text-[#374151]">
          {rows.map(([label, val]) => (
            <div
              key={label}
              className="flex justify-between gap-3 border-b border-gray-200 pb-1.5 last:border-0"
            >
              <span className="text-[#4B5563] shrink-0 font-medium">{label}</span>
              <span className="font-mono text-right font-semibold text-[#111827] break-all">
                {val}
              </span>
            </div>
          ))}
        </div>
      </GlassCardContent>
    </GlassCard>
  );
}

export function ApiStatusPage() {
  const [data, setData] = React.useState<RuntimeSummary | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [refreshing, setRefreshing] = React.useState(false);
  const [err, setErr] = React.useState<string | null>(null);

  const load = React.useCallback(async (isRefresh: boolean) => {
    // Distinguish first-load skeleton vs manual refresh spinner for smoother UX.
    if (isRefresh) setRefreshing(true);
    else setLoading(true);
    setErr(null);
    try {
      const d = await fetchRuntimeSummary();
      setData(d);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed to load");
      setData(null);
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  React.useEffect(() => {
    void load(false);
  }, [load]);

  const docsUrl = joinApiUrl("/docs");
  const healthUrl = joinApiUrl("/health");
  const summaryUrl = joinApiUrl("/runtime-summary");
  const mode = import.meta.env.MODE;

  const statusBadgeVariant =
    data?.status === "ok"
      ? "success"
      : data?.status === "degraded"
        ? "warning"
        : "destructive";

  const showSk = loading || refreshing;

  return (
    <PageWrapper
      showBackground
      showFooter
      clipHorizontal={false}
      className="w-full min-w-0"
    >
      <SectionWrapper className="w-full max-w-10xl mx-auto py-8 sm:py-12 px-4 sm:px-6 lg:px-10">
        <motion.div
          variants={apiStaggerRoot}
          initial="hidden"
          whileInView="show"
          viewport={{ once: true, amount: 0.12 }}
          className="space-y-8"
        >
          <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-4">
            <div>
              <motion.div
                variants={apiLineGroup}
                className="flex items-center gap-3 text-[#111827]"
              >
                <motion.span variants={apiStairItem} className="inline-flex">
                  <Activity className="h-9 w-9 text-[#2563EB]" />
                </motion.span>
                <motion.h1
                  variants={apiStairItem}
                  className="heading-1 text-[#111827]"
                >
                  API Status
                </motion.h1>
              </motion.div>
              <motion.p
                variants={apiLineGroup}
                className="mt-2.5 text-lg text-[#374151] max-w-2xl"
              >
                <motion.span variants={apiStairItem} className="block">
                  Live summary from{" "}
                  <code className="text-base font-mono text-[#1D4ED8] bg-blue-50 border border-blue-200 px-2 py-0.5 rounded">
                    {summaryUrl}
                  </code>
                </motion.span>
                <motion.span variants={apiStairItem} className="block mt-1.5">
                  Frontend uses{" "}
                  <code className="text-base font-mono text-[#111827] bg-gray-100 px-1.5 py-0.5 rounded">
                    VITE_API_BASE_URL
                  </code>{" "}
                  &rarr; resolved API{" "}
                  <code className="text-base font-mono text-[#111827] break-all">
                    {API_BASE_URL}
                  </code>
                </motion.span>
              </motion.p>
            </div>
            <motion.div
              variants={apiButtonStrip}
              className="flex flex-wrap items-center gap-3 shrink-0"
            >
              <motion.div variants={apiStairItem}>
                <Button variant="outline" size="default" className="gap-2" asChild>
                  <a href={docsUrl} target="_blank" rel="noopener noreferrer">
                    <BookOpen className="h-5 w-5" />
                    API Docs
                    <ExternalLink className="h-4 w-4 text-[#4B5563]" />
                  </a>
                </Button>
              </motion.div>
              <motion.div variants={apiStairItem}>
                <Button variant="outline" size="default" className="gap-2" asChild>
                  <a
                    href={summaryUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                  >
                    <FileJson2 className="h-5 w-5" />
                    Raw JSON
                  </a>
                </Button>
              </motion.div>

              <motion.div variants={apiStairItem}>
                <Button
                  variant="default"
                  size="default"
                  className="gap-2"
                  disabled={refreshing}
                  // Manual refresh is intentionally same fetch path as initial load.
                  onClick={() => void load(true)}
                >
                  <RefreshCw
                    className={cn("h-5 w-5", refreshing && "animate-spin")}
                  />
                  {refreshing ? "Refreshing…" : "Refresh"}
                </Button>
              </motion.div>
            </motion.div>
          </div>

          {err ? (
            <motion.div variants={apiGlassShellItem}>
              <GlassCard variant="outline" radius="lg" padding="default" className="border-red-300 bg-red-50">
                <GlassCardContent className="text-red-800 text-lg font-medium">
                  {err}
                </GlassCardContent>
              </GlassCard>
            </motion.div>
          ) : null}

          <motion.div
            variants={apiCardRow}
            className="grid grid-cols-1 sm:grid-cols-3 gap-5"
          >
            <motion.div variants={apiGlassShellItem}>
              <GlassCard variant="hover" radius="lg" padding="default">
                <GlassCardContent className="space-y-2.5">
                  <motion.div variants={apiCardInner} className="space-y-2.5">
                    <motion.p
                      variants={apiStairItem}
                      className="text-sm font-bold uppercase tracking-wide text-[#4B5563]"
                    >
                      Status
                    </motion.p>
                    <motion.p
                      variants={apiStairItem}
                      className="text-lg text-[#374151] flex items-center gap-2 font-medium"
                    >
                      <ShieldCheck
                        className="h-5 w-5 shrink-0 text-emerald-600"
                        aria-hidden
                      />
                      Core provider check
                    </motion.p>
                    <motion.div
                      variants={apiStairItem}
                      className="pt-1 min-h-[2.25rem] flex items-center"
                    >
                      {showSk ? (
                        <Sk className="h-8 w-24" />
                      ) : (
                        <Badge variant={statusBadgeVariant} size="lg">
                          {data?.status ?? "—"}
                        </Badge>
                      )}
                    </motion.div>
                  </motion.div>
                </GlassCardContent>
              </GlassCard>
            </motion.div>
            <motion.div variants={apiGlassShellItem}>
              <GlassCard variant="hover" radius="lg" padding="default">
                <GlassCardContent className="space-y-2.5">
                  <motion.div variants={apiCardInner} className="space-y-2.5">
                    <motion.p
                      variants={apiStairItem}
                      className="text-sm font-bold uppercase tracking-wide text-[#4B5563]"
                    >
                      Providers
                    </motion.p>
                    <motion.p
                      variants={apiStairItem}
                      className="text-lg text-[#374151] flex items-center gap-2 font-medium"
                    >
                      <Boxes
                        className="h-5 w-5 shrink-0 text-[#2563EB]"
                        aria-hidden
                      />
                      Registered engines
                    </motion.p>
                    <motion.div
                      variants={apiStairItem}
                      className="pt-1 min-h-[2.75rem] flex items-end"
                    >
                      {showSk ? (
                        <Sk className="h-10 w-14" />
                      ) : (
                        <span className="text-4xl font-bold text-[#111827] tabular-nums">
                          {data?.providers ?? "—"}
                        </span>
                      )}
                    </motion.div>
                  </motion.div>
                </GlassCardContent>
              </GlassCard>
            </motion.div>
            <motion.div variants={apiGlassShellItem}>
              <GlassCard variant="hover" radius="lg" padding="default">
                <GlassCardContent className="space-y-2.5">
                  <motion.div variants={apiCardInner} className="space-y-2.5">
                    <motion.p
                      variants={apiStairItem}
                      className="text-sm font-bold uppercase tracking-wide text-[#4B5563]"
                    >
                      Working / Partial
                    </motion.p>
                    <motion.p
                      variants={apiStairItem}
                      className="text-lg text-[#374151] flex items-center gap-2 font-medium"
                    >
                      <KeyRound
                        className="h-5 w-5 shrink-0 text-amber-600"
                        aria-hidden
                      />
                      Usable with keys or partial stack
                    </motion.p>
                    <motion.div
                      variants={apiStairItem}
                      className="pt-1 min-h-[2.75rem] flex items-end"
                    >
                      {showSk ? (
                        <Sk className="h-10 w-14" />
                      ) : (
                        <span className="text-4xl font-bold text-[#111827] tabular-nums">
                          {data?.working ?? "—"}
                        </span>
                      )}
                    </motion.div>
                  </motion.div>
                </GlassCardContent>
              </GlassCard>
            </motion.div>
          </motion.div>

          <motion.div
            variants={apiCardRow}
            className="grid grid-cols-1 sm:grid-cols-2 gap-5"
          >
            <motion.div variants={apiGlassShellItem}>
              <GlassCard variant="hover" radius="lg" padding="default">
                <GlassCardContent className="space-y-2.5">
                  <motion.div variants={apiCardInner} className="space-y-2.5">
                    <motion.p
                      variants={apiStairItem}
                      className="text-sm font-bold uppercase tracking-wide text-[#4B5563]"
                    >
                      PDFs Uploaded
                    </motion.p>
                    <motion.p
                      variants={apiStairItem}
                      className="text-lg text-[#374151] flex items-center gap-2 font-medium"
                    >
                      <FileText className="h-5 w-5 shrink-0 text-[#2563EB]" />
                      Successful uploads (all time)
                    </motion.p>
                    <motion.div
                      variants={apiStairItem}
                      className="pt-1 min-h-[2.75rem] flex items-end"
                    >
                      {showSk ? (
                        <Sk className="h-10 w-14" />
                      ) : (
                        <span className="text-4xl font-bold text-[#111827] tabular-nums">
                          {data?.total_pdf_uploads ?? "—"}
                        </span>
                      )}
                    </motion.div>
                  </motion.div>
                </GlassCardContent>
              </GlassCard>
            </motion.div>
            <motion.div variants={apiGlassShellItem}>
              <GlassCard variant="hover" radius="lg" padding="default">
                <GlassCardContent className="space-y-2.5">
                  <motion.div variants={apiCardInner} className="space-y-2.5">
                    <motion.p
                      variants={apiStairItem}
                      className="text-sm font-bold uppercase tracking-wide text-[#4B5563]"
                    >
                      Chat Completions
                    </motion.p>
                    <motion.p
                      variants={apiStairItem}
                      className="text-lg text-[#374151] flex items-center gap-2 font-medium"
                    >
                      <MessageSquare className="h-5 w-5 shrink-0 text-purple-700" />
                      Successful /ask &amp; stream (all time)
                    </motion.p>
                    <motion.div
                      variants={apiStairItem}
                      className="pt-1 min-h-[2.75rem] flex items-end"
                    >
                      {showSk ? (
                        <Sk className="h-10 w-14" />
                      ) : (
                        <span className="text-4xl font-bold text-[#111827] tabular-nums">
                          {data?.total_chat_completions ?? "—"}
                        </span>
                      )}
                    </motion.div>
                  </motion.div>
                </GlassCardContent>
              </GlassCard>
            </motion.div>
          </motion.div>

          <motion.div
            variants={apiCardRow}
            className="grid grid-cols-1 md:grid-cols-2 gap-5"
          >
            <motion.div variants={apiGlassShellItem}>
              <GlassCard variant="default" radius="lg" padding="default">
                <GlassCardContent className="space-y-3.5 text-base">
                  <motion.div variants={apiCardInner} className="space-y-3.5">
                    <motion.h2
                      variants={apiStairItem}
                      className="text-xl font-bold text-[#111827] flex items-center gap-2.5"
                    >
                      <Cpu className="h-5 w-5 text-[#2563EB]" />
                      Frontend Runtime
                    </motion.h2>
                    <motion.div
                      variants={apiCardInner}
                      className="space-y-2.5 text-[#374151]"
                    >
                      <motion.div
                        variants={apiStairItem}
                        className="flex justify-between gap-4 border-b border-gray-200 pb-2"
                      >
                        <span className="text-[#4B5563] shrink-0 font-medium">Mode</span>
                        <span className="text-right font-mono text-base font-semibold text-[#111827] break-all">
                          {mode}
                        </span>
                      </motion.div>
                      <motion.div
                        variants={apiStairItem}
                        className="flex justify-between gap-4 border-b border-gray-200 pb-2"
                      >
                        <span className="text-[#4B5563] shrink-0 font-medium">API base</span>
                        <span className="text-right font-mono text-base font-semibold text-[#111827] break-all min-w-0">
                          {showSk ? (
                            <Sk className="h-5 w-full max-w-[220px] ml-auto" />
                          ) : (
                            API_BASE_URL
                          )}
                        </span>
                      </motion.div>
                      <motion.div
                        variants={apiStairItem}
                        className="flex justify-between gap-4"
                      >
                        <span className="text-[#4B5563] shrink-0 font-medium">
                          Default model
                        </span>
                        <span className="text-right font-mono text-base min-w-0">
                          {showSk ? (
                            <Sk className="h-5 w-40 max-w-full ml-auto" />
                          ) : (
                            <span className="font-semibold text-emerald-700 break-all">
                              {data?.default_model ?? "—"}
                            </span>
                          )}
                        </span>
                      </motion.div>
                    </motion.div>
                  </motion.div>
                </GlassCardContent>
              </GlassCard>
            </motion.div>
            <motion.div variants={apiGlassShellItem}>
              <GlassCard variant="default" radius="lg" padding="default">
                <GlassCardContent className="space-y-3.5 text-base">
                  <motion.div variants={apiCardInner} className="space-y-3.5">
                    <motion.h2
                      variants={apiStairItem}
                      className="text-xl font-bold text-[#111827] flex items-center gap-2.5"
                    >
                      <Network className="h-5 w-5 text-[#2563EB]" />
                      Backend Routing
                    </motion.h2>
                    <motion.div
                      variants={apiCardInner}
                      className="space-y-2.5 text-[#374151]"
                    >
                      <motion.div
                        variants={apiStairItem}
                        className="flex justify-between gap-4 border-b border-gray-200 pb-2"
                      >
                        <span className="text-[#4B5563] shrink-0 font-medium">Health</span>
                        <span className="text-right font-mono text-sm font-medium text-[#111827] break-all min-w-0">
                          {showSk ? (
                            <Sk className="h-5 w-full max-w-[240px] ml-auto" />
                          ) : (
                            healthUrl
                          )}
                        </span>
                      </motion.div>
                      <motion.div
                        variants={apiStairItem}
                        className="flex justify-between gap-4 border-b border-gray-200 pb-2"
                      >
                        <span className="text-[#4B5563] shrink-0 font-medium">OpenAPI</span>
                        <span className="text-right font-mono text-sm font-medium text-[#111827] break-all min-w-0">
                          {showSk ? (
                            <Sk className="h-5 w-full max-w-[240px] ml-auto" />
                          ) : (
                            docsUrl
                          )}
                        </span>
                      </motion.div>
                      <motion.div
                        variants={apiStairItem}
                        className="flex justify-between gap-4 border-b border-gray-200 pb-2"
                      >
                        <span className="text-[#4B5563] shrink-0 font-medium">
                          Runtime JSON
                        </span>
                        <span className="text-right font-mono text-sm font-medium text-[#111827] break-all min-w-0">
                          {showSk ? (
                            <Sk className="h-5 w-full max-w-[240px] ml-auto" />
                          ) : (
                            summaryUrl
                          )}
                        </span>
                      </motion.div>
                      <motion.div
                        variants={apiStairItem}
                        className="flex justify-between gap-4"
                      >
                        <span className="text-[#4B5563] shrink-0 font-medium">
                          App version
                        </span>
                        <span className="text-right font-mono text-base font-semibold text-[#111827]">
                          {showSk ? (
                            <Sk className="h-5 w-24 ml-auto" />
                          ) : (
                            (data?.app_version ?? "—")
                          )}
                        </span>
                      </motion.div>
                    </motion.div>
                  </motion.div>
                </GlassCardContent>
              </GlassCard>
            </motion.div>
          </motion.div>

          <motion.div variants={apiGlassShellItem}>
            <GlassCard variant="default" radius="lg" padding="default">
              <GlassCardContent className="space-y-4 text-base">
                <motion.div variants={apiCardInner} className="space-y-4">
                  <motion.h2
                    variants={apiStairItem}
                    className="text-xl font-bold text-[#111827] flex items-center gap-2.5"
                  >
                    <Settings2 className="h-5 w-5 text-amber-600" />
                    Server Limits &amp; Pipeline
                  </motion.h2>
                  <motion.div
                    variants={apiCardRow}
                    className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-x-8 gap-y-3.5 text-[#374151]"
                  >
                    <motion.div
                      variants={apiStairItem}
                      className="flex justify-between gap-3 border-b border-gray-200 sm:border-0 pb-2 sm:pb-0"
                    >
                      <span className="text-[#4B5563] shrink-0 font-medium">
                        Pipeline agents
                      </span>
                      <span className="font-mono text-base font-bold text-[#111827] text-right min-w-[2rem]">
                        {showSk ? (
                          <Sk className="h-5 w-10 ml-auto" />
                        ) : (
                          (data?.pipeline_agents ?? "—")
                        )}
                      </span>
                    </motion.div>
                    <motion.div
                      variants={apiStairItem}
                      className="flex justify-between gap-3 border-b border-gray-200 sm:border-0 pb-2 sm:pb-0"
                    >
                      <span className="text-[#4B5563] shrink-0 font-medium">
                        Embedding chain steps
                      </span>
                      <span className="font-mono text-base font-bold text-[#111827] text-right min-w-[2rem]">
                        {showSk ? (
                          <Sk className="h-5 w-10 ml-auto" />
                        ) : (
                          (data?.embedding_chain_steps ?? "—")
                        )}
                      </span>
                    </motion.div>
                    <motion.div
                      variants={apiStairItem}
                      className="flex justify-between gap-3 border-b border-gray-200 sm:border-0 pb-2 sm:pb-0"
                    >
                      <span className="text-[#4B5563] shrink-0 font-medium">
                        LLM keys configured
                      </span>
                      <span className="font-mono text-base font-bold text-[#111827] text-right min-w-[2rem]">
                        {showSk ? (
                          <Sk className="h-5 w-10 ml-auto" />
                        ) : (
                          (data?.llm_providers_ready ?? "—")
                        )}
                      </span>
                    </motion.div>
                    <motion.div
                      variants={apiStairItem}
                      className="flex justify-between gap-3 border-b border-gray-200 sm:border-0 pb-2 sm:pb-0"
                    >
                      <span className="text-[#4B5563] shrink-0 font-medium">
                        Rate limit upload / min
                      </span>
                      <span className="font-mono text-base font-bold text-[#111827] text-right min-w-[2rem]">
                        {showSk ? (
                          <Sk className="h-5 w-10 ml-auto" />
                        ) : (
                          (data?.rate_limit_upload_per_minute ?? "—")
                        )}
                      </span>
                    </motion.div>
                    <motion.div
                      variants={apiStairItem}
                      className="flex justify-between gap-3 border-b border-gray-200 sm:border-0 pb-2 sm:pb-0"
                    >
                      <span className="text-[#4B5563] shrink-0 font-medium">
                        Rate limit ask / min
                      </span>
                      <span className="font-mono text-base font-bold text-[#111827] text-right min-w-[2rem]">
                        {showSk ? (
                          <Sk className="h-5 w-10 ml-auto" />
                        ) : (
                          (data?.rate_limit_ask_per_minute ?? "—")
                        )}
                      </span>
                    </motion.div>
                    <motion.div
                      variants={apiStairItem}
                      className="flex justify-between gap-3 border-b border-gray-200 sm:border-0 pb-2 sm:pb-0"
                    >
                      <span className="text-[#4B5563] shrink-0 font-medium">
                        Max vector sessions (LRU)
                      </span>
                      <span className="font-mono text-base font-bold text-[#111827] text-right min-w-[2rem]">
                        {showSk ? (
                          <Sk className="h-5 w-10 ml-auto" />
                        ) : (
                          (data?.max_vector_sessions ?? "—")
                        )}
                      </span>
                    </motion.div>
                    <motion.div
                      variants={apiStairItem}
                      className="flex justify-between gap-3 sm:col-span-2 lg:col-span-1"
                    >
                      <span className="text-[#4B5563] shrink-0 font-medium">
                        FAISS session max age (days)
                      </span>
                      <span className="font-mono text-base font-bold text-[#111827] text-right min-w-[2rem]">
                        {showSk ? (
                          <Sk className="h-5 w-10 ml-auto" />
                        ) : (
                          (data?.faiss_session_max_age_days ?? "—")
                        )}
                      </span>
                    </motion.div>
                  </motion.div>
                </motion.div>
              </GlassCardContent>
            </GlassCard>
          </motion.div>

          {/* LLM & Pipeline Observability (Pipeline 1 vs Pipeline 2 + Planner/Generator Breakdown) */}
          {data?.llm_observability && (
            <motion.div variants={apiLineGroup} className="space-y-5">
              <div>
                <h2 className="heading-2 text-[#111827] mb-1.5 flex items-center gap-2.5">
                  <Activity className="h-7 w-7 text-[#2563EB]" />
                  Pipeline &amp; LLM Observability
                </h2>
                <p className="text-lg text-[#374151]">
                  Live concurrency limits (global{" "}
                  {data.llm_observability.concurrency.global_in_flight ?? 0}/
                  {data.llm_observability.concurrency.global_max_concurrency ?? 3}
                  , OpenRouter max{" "}
                  {data.llm_observability.concurrency.openrouter_max_concurrency ?? 2}
                  , Groq max{" "}
                  {data.llm_observability.concurrency.groq_max_concurrency ?? 2}
                  ), per-pipeline tokens, 429 rate-limit telemetry, and stage breakdown.
                </p>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
                <ObservabilityStatsCard
                  title="Pipeline 1 · Existing RAG (Baseline)"
                  subtitle="Standard sequential multi-agent synthesis"
                  stats={data.llm_observability.pipelines.existing}
                  showCache={false}
                />
                <ObservabilityStatsCard
                  title="Pipeline 2 · Intelligent RAG"
                  subtitle="Profile + Query Planner + Multi-Query RRF + Answer Generator"
                  stats={data.llm_observability.pipelines.intelligent}
                  showCache
                />
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-5">
                {(
                  [
                    ["query_planner", "Query Planner", "Domain & query planning calls"],
                    ["answer_generator", "Answer Generator", "Evidence synthesis & streaming"],
                    ["document_profile", "Document Profile", "Session-cached profiling"],
                    ["retrieval_refiner", "Retrieval Refiner", "Targeted gap expansion"],
                  ] as const
                ).map(([roleKey, roleTitle, roleSub]) => (
                  <ObservabilityStatsCard
                    key={roleKey}
                    title={roleTitle}
                    subtitle={roleSub}
                    stats={data.llm_observability?.intelligent_roles?.[roleKey]}
                  />
                ))}
              </div>
            </motion.div>
          )}

          <motion.div variants={apiLineGroup}>
            <motion.h2
              variants={apiStairItem}
              className="heading-2 text-[#111827] mb-1.5 flex items-center gap-2.5"
            >
              <Network className="h-7 w-7 text-[#2563EB]" />
              Provider Status
            </motion.h2>
            <motion.p
              variants={apiStairItem}
              className="text-base text-[#4B5563] mb-5 font-mono break-all"
            >
              {summaryUrl}
            </motion.p>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-5">
              {showSk
                ? Array.from(
                    { length: Math.max(1, data?.providers ?? 5) },
                    (_, i) => (
                      <GlassCard
                        key={`sk-${i}`}
                        variant="hover"
                        radius="lg"
                        padding="default"
                      >
                        <GlassCardContent className="flex gap-3">
                          <span className="mt-1.5 h-3 w-3 shrink-0 rounded-full bg-gray-300" />
                          <div className="min-w-0 flex-1 space-y-2">
                            <div className="flex items-center justify-between gap-2 flex-wrap">
                              <Sk className="h-6 w-36" />
                              <div className="min-h-[1.5rem] flex items-center">
                                <Sk className="h-6 w-24" />
                              </div>
                            </div>
                            <p className="text-base text-[#374151] leading-relaxed">
                              <Sk className="h-4 w-full max-w-md" />
                            </p>
                          </div>
                        </GlassCardContent>
                      </GlassCard>
                    ),
                  )
                : (data?.providers_detail ?? []).map((row) => (
                    <GlassCard
                      key={row.id}
                      variant="hover"
                      radius="lg"
                      padding="default"
                    >
                      <GlassCardContent className="flex gap-3.5">
                        <span
                          className={cn(
                            "mt-2 h-3 w-3 shrink-0 rounded-full",
                            row.status === "working"
                              ? "bg-emerald-600"
                              : row.status === "partial"
                                ? "bg-amber-500"
                                : "bg-red-600",
                          )}
                        />
                        <div className="min-w-0 flex-1 space-y-2">
                          <div className="flex items-center justify-between gap-2 flex-wrap">
                            <span className="font-mono text-lg text-[#111827] font-bold">
                              {row.display_name}
                            </span>
                            <div className="min-h-[1.5rem] flex items-center">
                              <Badge
                                variant={providerBadgeVariant(row.status)}
                                size="sm"
                              >
                                {row.status}
                              </Badge>
                            </div>
                          </div>
                          <p className="text-base text-[#374151] leading-relaxed">
                            {/* LLM readiness and embedding readiness can differ by provider. */}
                            LLM: <span className="font-semibold text-[#111827]">{row.llm_ready ? "ready" : "no key"}</span> &bull;
                            Embeddings:{" "}
                            <span className="font-semibold text-[#111827]">{row.embedding_ready ? "ready" : "not in chain"}</span>
                          </p>
                        </div>
                      </GlassCardContent>
                    </GlassCard>
                  ))}
            </div>
          </motion.div>
        </motion.div>
      </SectionWrapper>
    </PageWrapper>
  );
}

export default ApiStatusPage;
