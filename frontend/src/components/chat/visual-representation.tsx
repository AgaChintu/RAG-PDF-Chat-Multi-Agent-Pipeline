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
        "mt-3.5 rounded-2xl border border-[#D1D5DB] bg-white text-[#111827] overflow-hidden shadow-xs",
        compact ? "p-3.5" : "p-5",
      )}
    >
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#D1D5DB] pb-3">
        <div className="flex items-center gap-2">
          {visual.chart_spec ? (
            <BarChart3 className="h-5 w-5 text-[#2563EB]" aria-hidden />
          ) : (
            <Sparkles className="h-5 w-5 text-[#2563EB]" aria-hidden />
          )}
          <span className="text-base font-bold uppercase tracking-wider text-[#111827]">
            AI Visual Representation
          </span>
        </div>

        <div className="flex items-center gap-2">
          {visual.visual_type !== "none" && (
            <span className="rounded-full border border-blue-200 bg-blue-50 px-3 py-0.5 text-sm font-semibold text-[#1D4ED8]">
              {visualTypeLabel}
            </span>
          )}
          {visual.classification && visual.classification !== "not_suitable" && (
            <span className="rounded-full border border-[#D1D5DB] bg-gray-100 px-3 py-0.5 text-sm font-medium text-[#374151]">
              {visual.classification.replace("_", " ")}
            </span>
          )}
        </div>
      </div>

      {/* Loading / Pending */}
      {isLoadingState && (
        <div className="flex items-center gap-3 py-5 text-base text-[#374151]">
          <Loader2 className="h-5 w-5 animate-spin text-[#2563EB] shrink-0" />
          <span>
            Generating visual representation from the verified final answer via{" "}
            <span className="font-semibold text-[#111827]">Cloudflare FLUX.1 Schnell</span>...
          </span>
        </div>
      )}

      {/* Accurate Chart (rendered before/above or standalone for data/mixed answers) */}
      {!isLoadingState && chartImageUrl && (
        <div className="mt-3.5 overflow-hidden rounded-xl border border-[#D1D5DB] bg-[#F8FAFC] p-2">
          <img
            src={chartImageUrl}
            alt={visual.overlay?.title || "Verified Data Chart"}
            className="w-full h-auto max-h-96 object-contain block mx-auto"
            loading="lazy"
          />
        </div>
      )}

      {/* Generated Cloudflare FLUX Visual */}
      {!isLoadingState && primaryArtUrl && (
        <div className="mt-3.5 overflow-hidden rounded-xl border border-[#D1D5DB] bg-[#F8FAFC] p-2">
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
        <div className="mt-3.5 rounded-xl border border-[#D1D5DB] bg-[#F8FAFC] p-3.5 text-base space-y-1.5">
          <div className="flex items-center gap-2 font-bold text-[#111827]">
            <ShieldCheck className="h-5 w-5 text-emerald-600 shrink-0" />
            <span className="truncate">{visual.overlay.title}</span>
          </div>
          <p className="text-[#374151] leading-relaxed">{visual.overlay.key_takeaway}</p>
          {visual.overlay.verified_metrics.length > 0 && (
            <div className="flex flex-wrap gap-1.5 pt-1">
              {visual.overlay.verified_metrics.map((m, i) => (
                <span
                  key={i}
                  className="rounded-md border border-emerald-200 bg-emerald-50 px-2.5 py-0.5 text-sm font-medium text-emerald-800"
                >
                  {m}
                </span>
              ))}
            </div>
          )}
          {visual.overlay.citations.length > 0 && (
            <p className="text-sm text-[#4B5563]">
              Verified sources: {visual.overlay.citations.join(", ")}
            </p>
          )}
        </div>
      )}

      {/* Failure / Unavailable Notice with Retry */}
      {!isLoadingState &&
        (visual.visual_status === "failed" || visual.visual_status === "unavailable") && (
          <div className="mt-3.5 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-amber-300 bg-amber-50 p-3.5 text-base text-amber-900">
            <div className="flex items-start gap-2.5 min-w-0 flex-1">
              <AlertTriangle className="h-5 w-5 text-amber-700 shrink-0 mt-0.5" />
              <div className="min-w-0">
                <p className="font-semibold">
                  {visual.visual_status === "unavailable"
                    ? "Visual generation unavailable"
                    : "Visual generation could not complete"}
                </p>
                {visual.error && (
                  <p className="mt-1 text-sm text-amber-800 break-words">
                    {visual.error}
                  </p>
                )}
              </div>
            </div>
            {onRetry && (
              <button
                type="button"
                onClick={onRetry}
                className="inline-flex items-center gap-1.5 rounded-xl border border-amber-400 bg-white px-3.5 py-1.5 text-sm font-semibold text-amber-900 hover:bg-amber-100 transition-colors"
              >
                <RefreshCw className="h-4 w-4" />
                Retry Visual
              </button>
            )}
          </div>
        )}

      {/* Metadata & Action Bar */}
      {!isLoadingState && visual.visual_status === "completed" && (
        <div className="mt-3.5 flex flex-wrap items-center justify-between gap-3 pt-3 border-t border-[#D1D5DB] text-sm text-[#374151]">
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
            <span>
              <span className="font-semibold text-[#111827]">Provider:</span> {providerDisplay}
            </span>
            <span>
              <span className="font-semibold text-[#111827]">Model:</span> {modelDisplay}
            </span>
            {visual.width && visual.height && (
              <span className="text-[#4B5563]">
                {visual.width}x{visual.height}
              </span>
            )}
          </div>

          {activeDownloadUrl && (
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => setPreviewUrl(activeDownloadUrl)}
                className="inline-flex items-center gap-1.5 rounded-xl border border-[#D1D5DB] bg-white px-3.5 py-1.5 text-sm font-semibold text-[#111827] hover:bg-gray-100 transition-colors"
              >
                <Maximize2 className="h-4 w-4" />
                View Image
              </button>
              <button
                type="button"
                disabled={downloading}
                onClick={() => void handleDownload()}
                className="inline-flex items-center gap-1.5 rounded-xl bg-[#2563EB] px-3.5 py-1.5 text-sm font-semibold text-white hover:bg-[#1D4ED8] transition-colors disabled:opacity-50"
              >
                <Download className="h-4 w-4" />
                {downloading ? "Saving..." : "Download PNG"}
              </button>
            </div>
          )}
        </div>
      )}

      {/* Full-size Preview Modal */}
      {previewUrl && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-6 backdrop-blur-xs"
          role="dialog"
          aria-modal="true"
          aria-label="Visual Representation Preview"
          onClick={() => setPreviewUrl(null)}
        >
          <div
            className="relative max-w-5xl max-h-[90vh] w-full rounded-2xl border border-[#D1D5DB] bg-white p-5 shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="mb-3 flex items-center justify-between px-1">
              <span className="text-lg font-bold text-[#111827]">
                {visual.overlay?.title || "AI Visual Representation"}
              </span>
              <button
                type="button"
                onClick={() => setPreviewUrl(null)}
                className="rounded-lg p-1.5 text-[#374151] hover:bg-gray-100 hover:text-[#111827]"
                aria-label="Close preview"
              >
                <X className="h-5 w-5" />
              </button>
            </div>
            <img
              src={previewUrl}
              alt={visual.overlay?.title || "Preview"}
              className="max-h-[78vh] w-full object-contain rounded-xl bg-[#F8FAFC] border border-[#D1D5DB]"
            />
          </div>
        </div>
      )}
    </div>
  );
}
