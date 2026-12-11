/**
 * VisualRepresentation Component
 *
 * Displays the AI Visual Representation automatically derived from the actual
 * final RAG answer underneath the chat message or comparison panel.
 * Supports:
 * - Loading / async polling state (`pending` / `processing`)
 * - Accurate SVG charts (`bar`, `line`, `pie`, `comparison`) for numeric answers
 * - Cloudflare Workers AI FLUX.1 Schnell artwork + verified factual overlay
 * - Responsive preview lightbox (`View Image`) and `Download PNG`
 * - Graceful failure isolation + manual `[Retry Visual]`
 */

import * as React from "react";
import {
  Sparkles,
  Download,
  Maximize2,
  X,
  RefreshCw,
  AlertTriangle,
  BarChart3,
  Loader2,
  ShieldCheck,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { joinApiUrl } from "@/lib/env";
import { getChatApiSessionId } from "@/lib/chat-session";
import type { VisualResult } from "@/types";

export interface VisualRepresentationProps {
  visual: VisualResult;
  onRetry?: () => void;
  retrying?: boolean;
  compact?: boolean;
}

function buildAuthenticatedVisualUrl(pathOrUrl: string): string {
  const full = pathOrUrl.startsWith("http") ? pathOrUrl : joinApiUrl(pathOrUrl);
  const sid = getChatApiSessionId();
  if (!sid) return full;
  const sep = full.includes("?") ? "&" : "?";
  return `${full}${sep}session_id=${encodeURIComponent(sid)}`;
}

async function downloadUrlAsPng(url: string, filenameBase: string): Promise<void> {
  const sid = getChatApiSessionId();
  const resp = await fetch(url, {
    headers: sid ? { "X-Chat-Session-Id": sid } : undefined,
  });
  if (!resp.ok) {
    throw new Error(`HTTP ${resp.status}`);
  }
  const blob = await resp.blob();

  // Convert SVG (or non-PNG raster) into a real PNG file via offscreen canvas so [Download PNG] works everywhere.
  const objUrl = URL.createObjectURL(blob);
  try {
    const img = new Image();
    img.crossOrigin = "anonymous";
    await new Promise<void>((resolve, reject) => {
      img.onload = () => resolve();
      img.onerror = () => reject(new Error("Image load failed"));
      img.src = objUrl;
    });
    const canvas = document.createElement("canvas");
    canvas.width = img.naturalWidth || 1024;
    canvas.height = img.naturalHeight || 576;
    const ctx = canvas.getContext("2d");
    if (!ctx) {
      const a = document.createElement("a");
      a.href = objUrl;
      a.download = `${filenameBase}.png`;
      a.click();
      return;
    }
    ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
    const pngBlob = await new Promise<Blob | null>((resolve) =>
      canvas.toBlob((b) => resolve(b), "image/png"),
    );
    if (!pngBlob) return;
    const pngUrl = URL.createObjectURL(pngBlob);
    const link = document.createElement("a");
    link.href = pngUrl;
    link.download = `${filenameBase}.png`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(pngUrl);
  } finally {
    URL.revokeObjectURL(objUrl);
  }
}

export function VisualRepresentation({
  visual,
  onRetry,
  retrying = false,
  compact = false,
}: VisualRepresentationProps) {
  const [previewUrl, setPreviewUrl] = React.useState<string | null>(null);
  const [downloading, setDownloading] = React.useState(false);

  if (visual.visual_status === "skipped") {
    return null;
  }

  const isLoadingState =
    retrying ||
    visual.visual_status === "pending" ||
    visual.visual_status === "processing";

  const visualTypeLabel = visual.visual_type
    .replace(/_/g, " ")
    .replace(/\b\w/g, (c) => c.toUpperCase());

  const primaryArtUrl =
    visual.image_url && visual.image_url !== visual.chart_url
      ? buildAuthenticatedVisualUrl(visual.image_url)
      : null;

  const chartImageUrl = visual.chart_url
    ? buildAuthenticatedVisualUrl(visual.chart_url)
    : null;

  const activeDownloadUrl = primaryArtUrl || chartImageUrl;
  const providerDisplay =
    visual.image_provider === "chart-svg"
      ? "Deterministic Chart Renderer"
      : "Cloudflare Workers AI";
  const modelDisplay =
    visual.image_model === "@cf/black-forest-labs/flux-1-schnell"
      ? "FLUX.1 Schnell"
      : visual.image_model;

  const handleDownload = async () => {
    if (!activeDownloadUrl || downloading) return;
    setDownloading(true);
    try {
      await downloadUrlAsPng(
        activeDownloadUrl,
        `rag-visual-${visual.source_pipeline}-${visual.visual_type}`,
      );
    } catch (err) {
      console.error("Failed downloading visual:", err);
    } finally {
      setDownloading(false);
    }
  };

  return (
    <div
      className={cn(
        "mt-2.5 rounded-2xl border border-cyan-400/25 bg-slate-950/65 text-slate-100 overflow-hidden",
        compact ? "p-2.5" : "p-3.5",
      )}
    >
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-white/10 pb-2">
        <div className="flex items-center gap-2">
          {visual.chart_spec ? (
            <BarChart3 className="h-3.5 w-3.5 text-cyan-300" aria-hidden />
          ) : (
            <Sparkles className="h-3.5 w-3.5 text-cyan-300" aria-hidden />
          )}
          <span className="text-[11px] font-semibold uppercase tracking-wider text-cyan-200">
            AI Visual Representation
          </span>
        </div>

        <div className="flex items-center gap-1.5">
          {visual.visual_type !== "none" && (
            <span className="rounded-full border border-cyan-400/30 bg-cyan-500/15 px-2 py-0.5 text-[10px] font-medium text-cyan-200">
              {visualTypeLabel}
            </span>
          )}
          {visual.classification && visual.classification !== "not_suitable" && (
            <span className="rounded-full bg-white/10 px-2 py-0.5 text-[10px] text-slate-300">
              {visual.classification.replace("_", " ")}
            </span>
          )}
        </div>
      </div>

      {/* Loading / Pending */}
      {isLoadingState && (
        <div className="flex items-center gap-2.5 py-4 text-xs text-slate-300">
          <Loader2 className="h-4 w-4 animate-spin text-cyan-300 shrink-0" />
          <span>
            Generating visual representation from the verified final answer via{" "}
            <span className="font-medium text-white">Cloudflare FLUX.1 Schnell</span>...
          </span>
        </div>
      )}

      {/* Accurate Chart (rendered before/above or standalone for data/mixed answers) */}
      {!isLoadingState && chartImageUrl && (
        <div className="mt-2.5 overflow-hidden rounded-xl border border-white/10 bg-slate-900/70">
          <img
            src={chartImageUrl}
            alt={visual.overlay?.title || "Verified Data Chart"}
            className="w-full h-auto max-h-80 object-contain block mx-auto"
            loading="lazy"
          />
        </div>
      )}

      {/* Generated Cloudflare FLUX Visual */}
      {!isLoadingState && primaryArtUrl && (
        <div className="mt-2.5 overflow-hidden rounded-xl border border-white/10 bg-slate-900/70">
          <img
            src={primaryArtUrl}
            alt={visual.overlay?.title || "AI Visual Representation"}
            className="w-full h-auto max-h-96 object-contain block mx-auto"
            loading="lazy"
          />
        </div>
      )}

      {/* Factual Verified Overlay Caption (never fabricated) */}
      {!isLoadingState && visual.overlay && visual.visual_status === "completed" && (
        <div className="mt-2.5 rounded-xl border border-white/10 bg-white/[0.03] p-2.5 text-[11px] space-y-1">
          <div className="flex items-center gap-1.5 font-semibold text-white">
            <ShieldCheck className="h-3.5 w-3.5 text-emerald-400 shrink-0" />
            <span className="truncate">{visual.overlay.title}</span>
          </div>
          <p className="text-slate-300 leading-snug">{visual.overlay.key_takeaway}</p>
          {visual.overlay.verified_metrics.length > 0 && (
            <div className="flex flex-wrap gap-1 pt-0.5">
              {visual.overlay.verified_metrics.map((m, i) => (
                <span
                  key={i}
                  className="rounded-md border border-emerald-400/25 bg-emerald-500/10 px-1.5 py-0.5 text-[10px] text-emerald-200"
                >
                  {m}
                </span>
              ))}
            </div>
          )}
          {visual.overlay.citations.length > 0 && (
            <p className="text-[10px] text-slate-400">
              Verified sources: {visual.overlay.citations.join(", ")}
            </p>
          )}
        </div>
      )}

      {/* Failure / Unavailable Notice with Retry */}
      {!isLoadingState &&
        (visual.visual_status === "failed" || visual.visual_status === "unavailable") && (
          <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-amber-400/30 bg-amber-950/30 p-2.5 text-xs text-amber-200">
            <div className="flex items-start gap-2 min-w-0 flex-1">
              <AlertTriangle className="h-4 w-4 text-amber-300 shrink-0 mt-0.5" />
              <div className="min-w-0">
                <p className="font-medium">
                  {visual.visual_status === "unavailable"
                    ? "Visual generation unavailable"
                    : "Visual generation could not complete"}
                </p>
                {visual.error && (
                  <p className="mt-0.5 text-[11px] text-amber-200/80 break-words">
                    {visual.error}
                  </p>
                )}
              </div>
            </div>
            {onRetry && (
              <button
                type="button"
                onClick={onRetry}
                className="inline-flex items-center gap-1 rounded-lg border border-amber-400/40 bg-amber-500/15 px-2.5 py-1 text-[11px] font-medium text-amber-100 hover:bg-amber-500/25 transition-colors"
              >
                <RefreshCw className="h-3 w-3" />
                Retry Visual
              </button>
            )}
          </div>
        )}

      {/* Metadata & Action Bar */}
      {!isLoadingState && visual.visual_status === "completed" && (
        <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-white/10 text-[11px] text-slate-300">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <span>
              <span className="text-slate-400">Provider:</span> {providerDisplay}
            </span>
            <span>
              <span className="text-slate-400">Model:</span> {modelDisplay}
            </span>
            {visual.width && visual.height && (
              <span className="text-slate-400">
                {visual.width}x{visual.height}
              </span>
            )}
          </div>

          {activeDownloadUrl && (
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                onClick={() => setPreviewUrl(activeDownloadUrl)}
                className="inline-flex items-center gap-1 rounded-lg border border-white/15 bg-white/5 px-2.5 py-1 text-[11px] text-white/90 hover:bg-white/15 transition-colors"
              >
                <Maximize2 className="h-3 w-3" />
                View Image
              </button>
              <button
                type="button"
                disabled={downloading}
                onClick={() => void handleDownload()}
                className="inline-flex items-center gap-1 rounded-lg border border-cyan-400/35 bg-cyan-500/15 px-2.5 py-1 text-[11px] font-medium text-cyan-100 hover:bg-cyan-500/25 transition-colors disabled:opacity-50"
              >
                <Download className="h-3 w-3" />
                {downloading ? "Saving..." : "Download PNG"}
              </button>
            </div>
          )}
        </div>
      )}

      {/* Full-size Preview Modal */}
      {previewUrl && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-4 backdrop-blur-sm"
          role="dialog"
          aria-modal="true"
          aria-label="Visual Representation Preview"
          onClick={() => setPreviewUrl(null)}
        >
          <div
            className="relative max-w-5xl max-h-[90vh] w-full rounded-2xl border border-white/15 bg-slate-900 p-3 shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="mb-2 flex items-center justify-between px-1">
              <span className="text-xs font-semibold text-white">
                {visual.overlay?.title || "AI Visual Representation"}
              </span>
              <button
                type="button"
                onClick={() => setPreviewUrl(null)}
                className="rounded-lg p-1 text-slate-300 hover:bg-white/10 hover:text-white"
                aria-label="Close preview"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <img
              src={previewUrl}
              alt={visual.overlay?.title || "Preview"}
              className="max-h-[78vh] w-full object-contain rounded-xl bg-slate-950"
            />
          </div>
        </div>
      )}
    </div>
  );
}
