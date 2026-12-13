/**
 * ChatMessage Component
 *
 * Individual chat message bubble with:
 * - User/Assistant styling
 * - Animated entrance
 * - Timestamp display
 * - Copy functionality
 * - Optional source citations & model badge
 *
 * ``sources`` are page hints from the pipeline — surfaced when the user enables "include sources".
 */

import * as React from "react";
import { User, Bot, Copy, Check, FileText, Cpu, BrainCircuit, Zap } from "lucide-react";
import { cn, formatRelativeTime } from "@/lib/utils";
import type {
  IntelligentPipelineTrace,
  RagPipelineId,
  VisualResult,
} from "@/types";
import { IntelligentDetailsPanel } from "./intelligent-details-panel";
import { VisualRepresentation } from "./visual-representation";

const assistantBubbleGlowClass = "shadow-sm";

export interface ChatMessageProps {
  role: "user" | "assistant";
  content: string;
  timestamp?: Date;
  isLatest?: boolean;
  index?: number;
  sources?: string[];
  modelUsed?: string;
  providerUsed?: string;
  fallbackUsed?: boolean;
  fallbackReason?: string;
  pipelineUsed?: RagPipelineId;
  commandUsed?: string;
  intelligentTrace?: IntelligentPipelineTrace;
  visual?: VisualResult | null;
  onRetryVisual?: () => void;
  retryingVisual?: boolean;
  status?: "completed" | "interrupted";
}

export function ChatMessage({
  role,
  content,
  timestamp,
  isLatest: _isLatest = false,
  index: _index = 0,
  sources,
  modelUsed,
  providerUsed,
  fallbackUsed = false,
  fallbackReason,
  pipelineUsed,
  commandUsed,
  intelligentTrace,
  visual,
  onRetryVisual,
  retryingVisual = false,
  status = "completed",
}: ChatMessageProps) {
  const [copied, setCopied] = React.useState(false);
  const [sourcesOpen, setSourcesOpen] = React.useState(false);
  const isUser = role === "user";

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(content);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch (err) {
      console.error("Failed to copy:", err);
    }
  };

  const formattedSources = React.useMemo(() => {
    if (!sources) return [];
    return sources.map((src) => {
      const raw = String(src).trim();
      // Backend often stores page metadata as zero-based ints; present one-based pages in UI.
      if (/^\d+$/.test(raw)) {
        const pageNum = Number.parseInt(raw, 10) + 1;
        return `Page ${pageNum}`;
      }
      return raw;
    });
  }, [sources]);

  return (
    <div
      className={cn(
        "flex gap-4 group",
        isUser ? "flex-row-reverse" : "flex-row",
      )}
    >
      {/* Avatar */}
      <div
        className={cn(
          "shrink-0 w-11 h-11 rounded-full flex items-center justify-center border",
          isUser
            ? "bg-[#2563EB] border-[#1D4ED8] text-white"
            : "bg-gray-100 border-[#D1D5DB] text-[#2563EB]",
        )}
      >
        {isUser ? (
          <User className="w-5 h-5 text-white" />
        ) : (
          <Bot className="w-5 h-5 text-[#2563EB]" />
        )}
      </div>

      {/* Message Content */}
      <div
        className={cn(
          "relative max-w-[90%] xl:max-w-[82%]",
          isUser ? "items-end" : "items-start",
        )}
      >
        <div
          className={cn(
            "px-6 py-4 rounded-2xl",
            isUser
              ? "message-user rounded-br-sm"
              : status === "interrupted"
                ? "message-assistant rounded-bl-sm border-amber-400 bg-amber-50/50"
                : "message-assistant rounded-bl-sm",
          )}
        >
          <p className="text-xl text-[#111827] leading-relaxed whitespace-pre-wrap break-words">
            {content.trim().length > 0
              ? content
              : "Unable to display response content for this turn."}
          </p>
          {!isUser && status === "interrupted" && (
            <p className="mt-3 text-base font-semibold text-amber-800 bg-amber-50 border border-amber-200 rounded-lg px-3 py-2">
              Generation interrupted before completion. Please retry for a full answer.
            </p>
          )}
        </div>

        {/* Source citations collapsible */}
        {!isUser && formattedSources.length > 0 && (
          <div className="mt-2.5">
            <button
              onClick={() => setSourcesOpen((p) => !p)}
              className="flex items-center gap-2 text-base font-semibold text-[#2563EB] hover:text-[#1D4ED8] transition-colors"
            >
              <FileText className="w-4 h-4" />
              {sourcesOpen ? "Hide" : "Show"} {formattedSources.length} source
              {formattedSources.length > 1 ? "s" : ""}
            </button>
            {sourcesOpen && (
              <div className="mt-2 flex flex-wrap gap-2">
                {formattedSources.map((src, i) => (
                  <div
                    key={i}
                    className="inline-flex max-w-full items-center break-words text-base font-medium text-[#111827] bg-white rounded-xl px-3.5 py-1.5 border border-[#D1D5DB] shadow-2xs"
                  >
                    {src}
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {/* Intelligent RAG structured details panel */}
        {!isUser && intelligentTrace && (
          <IntelligentDetailsPanel trace={intelligentTrace} />
        )}

        {/* Downstream AI Visual Representation */}
        {!isUser && visual && (
          <VisualRepresentation
            visual={visual}
            onRetry={onRetryVisual}
            retrying={retryingVisual}
          />
        )}

        {/* Footer with timestamp, model badge, and copy button */}
        {/* Model badge uses response metadata to expose backend fallback decisions. */}
        <div
          className={cn(
            "flex items-center gap-2.5 mt-2 px-1 flex-wrap",
            isUser ? "justify-end" : "justify-start",
          )}
        >
          {timestamp && (
            <span className="text-sm font-medium text-[#4B5563]">
              {formatRelativeTime(timestamp)}
            </span>
          )}

          {!isUser && pipelineUsed && (
            <span
              className={cn(
                "inline-flex items-center gap-1.5 text-sm font-semibold rounded-full px-3 py-0.5 border",
                pipelineUsed === "intelligent"
                  ? "bg-purple-50 text-purple-800 border-purple-200"
                  : "bg-emerald-50 text-emerald-800 border-emerald-200",
              )}
            >
              {pipelineUsed === "intelligent" ? (
                <BrainCircuit className="w-3.5 h-3.5" />
              ) : (
                <Zap className="w-3.5 h-3.5" />
              )}
              {pipelineUsed === "intelligent" ? "Intelligent RAG" : "Existing RAG"}
            </span>
          )}

          {!isUser && commandUsed && (
            <span className="inline-flex items-center gap-1 text-sm font-mono font-bold text-[#1D4ED8] bg-[#EFF6FF] border border-blue-200 rounded-full px-3 py-0.5">
              {commandUsed}
            </span>
          )}

          {!isUser && providerUsed && (
            <span
              className={cn(
                "inline-flex items-center gap-1 text-sm font-semibold rounded-full px-3 py-0.5 border",
                providerUsed === "groq"
                  ? "bg-orange-50 text-orange-800 border-orange-200"
                  : "bg-blue-50 text-[#1D4ED8] border-blue-200",
              )}
            >
              {providerUsed === "groq" ? "Groq" : providerUsed === "openrouter" ? "OpenRouter" : providerUsed}
            </span>
          )}

          {!isUser && modelUsed && (
            <span className="inline-flex items-center gap-1.5 text-sm font-medium text-[#374151] bg-gray-100 border border-[#D1D5DB] rounded-full px-3 py-0.5">
              <Cpu className="w-3.5 h-3.5 text-[#2563EB]" />
              {modelUsed.split("/").pop()}
            </span>
          )}

          {!isUser && fallbackUsed && (
            <span
              className="inline-flex items-center gap-1 text-sm font-semibold text-amber-800 bg-amber-50 border border-amber-300 rounded-full px-3 py-0.5"
              title={fallbackReason || "Fallback model used"}
            >
              Fallback
            </span>
          )}

          {!isUser && (
            <button
              onClick={handleCopy}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-[#D1D5DB] bg-white text-sm font-medium text-[#374151] hover:bg-gray-100 hover:text-[#111827] transition-colors"
              aria-label="Copy message"
            >
              {copied ? (
                <>
                  <Check className="w-4 h-4 text-emerald-600" />
                  <span className="text-emerald-700">Copied</span>
                </>
              ) : (
                <>
                  <Copy className="w-4 h-4" />
                  <span>Copy</span>
                </>
              )}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}

/**
 * TypingIndicator / StreamingIndicator
 *
 * Shows animated dots or streaming text while assistant is generating.
 * Plain DOM + CSS only (no Framer Motion) — avoids insertBefore crashes during SSE.
 */
export const TypingIndicator = React.forwardRef<
  HTMLDivElement,
  { streamingText?: string | null; statusText?: string | null }
>(function TypingIndicator({ streamingText, statusText }, ref) {
  // One stable <p> subtree: dots until first token, then text + CSS cursor.
  const hasTokens =
    streamingText != null && streamingText.length > 0;

  return (
    <div ref={ref} className="flex gap-4">
      <div className="shrink-0 w-11 h-11 rounded-full flex items-center justify-center bg-gray-100 border border-[#D1D5DB]">
        <Bot className="w-5 h-5 text-[#2563EB]" />
      </div>

      <div
        className={cn(
          "message-assistant rounded-2xl rounded-bl-sm px-6 py-4 max-w-[90%] xl:max-w-[82%]",
          assistantBubbleGlowClass,
        )}
      >
        {!hasTokens && statusText && (
          <p className="mb-2 text-lg font-semibold text-[#2563EB]">{statusText}</p>
        )}
        <p className="text-xl text-[#111827] leading-relaxed whitespace-pre-wrap break-words min-h-[1.75rem]">
          {hasTokens ? streamingText : null}
          {!hasTokens && (
            <span
              className="inline-flex items-center gap-1.5 align-middle"
              aria-hidden
            >
              {[0, 1, 2].map((i) => (
                <span
                  key={i}
                  className="w-2.5 h-2.5 bg-[#2563EB] rounded-full animate-bounce"
                  style={{ animationDelay: `${i * 0.15}s` }}
                />
              ))}
            </span>
          )}
          {hasTokens && (
            <span
              className="inline-block w-2.5 h-5 ml-1 align-middle bg-[#2563EB] rounded-sm animate-pulse"
              aria-hidden
            />
          )}
        </p>
      </div>
    </div>
  );
});
TypingIndicator.displayName = "TypingIndicator";
