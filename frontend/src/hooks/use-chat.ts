/**
 * useChat Hook
 *
 * Custom hook for managing chat state and operations.
 * Supports both standard JSON and SSE streaming responses.
 *
 * Usage:
 * const { chatHistory, isLoading, sendMessage, clearHistory } = useChat();
 *
 * Implementation note: ``sendMessageStreaming`` owns an ``AbortController`` in
 * ``abortRef`` so the UI can cancel in-flight SSE when the user navigates away
 * or hits Stop.
 */

import * as React from "react";
import { api, ApiError, streamQuestion } from "@/lib/api";
import {
  EMPTY_RESPONSE_MSG,
  initialChatState,
  transitionToCompleted,
  transitionToFailed,
  transitionToPending,
  transitionToStreaming,
  updateEntryVisual,
  type ChatRequestStatus,
  type ChatState,
  type CommandRequestOptions,
  type LastFailedRequest,
} from "@/lib/chat-state";
import type {
  ChatEntry,
  LlmProviderId,
  RagPipelineId,
  VisualGenerationMode,
} from "@/types";

export type { ChatRequestStatus, CommandRequestOptions, LastFailedRequest };

interface UseChatReturn extends ChatState {
  sendMessage: (
    message: string,
    model?: string,
    includeSources?: boolean,
    pipeline?: RagPipelineId,
    provider?: LlmProviderId,
    visualMode?: VisualGenerationMode,
    commandOpts?: CommandRequestOptions,
  ) => Promise<void>;
  sendMessageStreaming: (
    message: string,
    model?: string,
    includeSources?: boolean,
    pipeline?: RagPipelineId,
    provider?: LlmProviderId,
    visualMode?: VisualGenerationMode,
    commandOpts?: CommandRequestOptions,
  ) => void;
  sendComparison: (
    message: string,
    model?: string,
    includeSources?: boolean,
    provider?: LlmProviderId,
    visualMode?: VisualGenerationMode,
    commandOpts?: CommandRequestOptions,
  ) => Promise<void>;
  retryVisualGeneration: (params: {
    requestId: string;
    pipeline: RagPipelineId;
    finalAnswer: string;
    citations?: string[];
    mode?: VisualGenerationMode;
  }) => Promise<void>;
  retryingVisualIds: Record<string, boolean>;
  retryLastRequest: () => void;
  clearHistory: () => void;
  cancelStream: () => void;
  /** Replace the entire chat history (e.g. restore from IndexedDB) */
  setChatHistory: (entries: ChatEntry[]) => void;
}

export function useChat(): UseChatReturn {
  const [state, setState] = React.useState<ChatState>(initialChatState);
  const [retryingVisualIds, setRetryingVisualIds] = React.useState<Record<string, boolean>>({});
  const abortRef = React.useRef<AbortController | null>(null);
  /** Ignores stale onToken/onDone or stale JSON responses after abort or newer submissions */
  const streamGenerationRef = React.useRef(0);
  /** Active async visual status pollers keyed by requestId (dedup against React re-renders) */
  const activeVisualPollersRef = React.useRef<Set<string>>(new Set());

  React.useEffect(() => {
    const pendingJobs: string[] = [];
    for (const entry of state.chatHistory) {
      if (
        entry.requestId &&
        entry.visual &&
        (entry.visual.visual_status === "pending" ||
          entry.visual.visual_status === "processing")
      ) {
        pendingJobs.push(entry.requestId);
      }
      if (entry.comparison) {
        const sides = [entry.comparison.existing, entry.comparison.intelligent];
        for (const side of sides) {
          if (
            side.request_id &&
            side.visual &&
            (side.visual.visual_status === "pending" ||
              side.visual.visual_status === "processing")
          ) {
            pendingJobs.push(side.request_id);
          }
        }
      }
    }

    for (const reqId of pendingJobs) {
      if (activeVisualPollersRef.current.has(reqId)) continue;
      activeVisualPollersRef.current.add(reqId);

      void (async () => {
        try {
          for (let attempt = 0; attempt < 45; attempt++) {
            await new Promise((r) => setTimeout(r, attempt === 0 ? 900 : 1800));
            if (!activeVisualPollersRef.current.has(reqId)) return;
            const latest = await api.getVisualStatus(reqId);
            setState((prev) => updateEntryVisual(prev, { requestId: reqId, visual: latest }));
            if (
              latest.visual_status !== "pending" &&
              latest.visual_status !== "processing"
            ) {
              break;
            }
          }
        } catch {
          /* preserve existing answer on polling error */
        } finally {
          activeVisualPollersRef.current.delete(reqId);
        }
      })();
    }
  }, [state.chatHistory]);

  const retryVisualGeneration = React.useCallback(
    async (params: {
      requestId: string;
      pipeline: RagPipelineId;
      finalAnswer: string;
      citations?: string[];
      mode?: VisualGenerationMode;
    }) => {
      const { requestId } = params;
      setRetryingVisualIds((p) => ({ ...p, [requestId]: true }));
      try {
        const updated = await api.generateVisual({
          request_id: requestId,
          pipeline: params.pipeline,
          final_answer: params.finalAnswer,
          citations: params.citations ?? [],
          mode: params.mode,
          force: true,
        });
        setState((prev) =>
          updateEntryVisual(prev, { requestId, visual: updated }),
        );
      } catch (err) {
        setState((prev) =>
          updateEntryVisual(prev, {
            requestId,
            visual: {
              request_id: requestId,
              visual_status: "failed",
              visual_type: "none",
              classification: "not_suitable",
              image_provider: "cloudflare",
              image_model: "@cf/black-forest-labs/flux-1-schnell",
              source_pipeline: params.pipeline,
              duration_ms: 0,
              error:
                err instanceof ApiError
                  ? err.detail
                  : "Visual generation failed. Please try again.",
              error_category: "visual_retry_failed",
            },
          }),
        );
      } finally {
        setRetryingVisualIds((p) => {
          const next = { ...p };
          delete next[requestId];
          return next;
        });
      }
    },
    [],
  );

  /** Standard JSON request */
  const sendMessage = React.useCallback(
    async (
      message: string,
      model?: string,
      includeSources?: boolean,
      pipeline: RagPipelineId = "existing",
      provider?: LlmProviderId,
      visualMode?: VisualGenerationMode,
      commandOpts?: CommandRequestOptions,
    ) => {
      abortRef.current?.abort();
      const reqId = ++streamGenerationRef.current;
      const fallbackReq: LastFailedRequest = {
        mode: "json",
        message,
        model,
        provider,
        visualMode,
        includeSources,
        pipeline,
        commandOpts,
      };

      setState((prev) =>
        transitionToPending(prev, {
          streamingAnswer: null,
          pipelineStatus:
            pipeline === "intelligent"
              ? `Running LLM query planning & multi-query retrieval${provider ? ` (${provider})` : ""}...`
              : provider
                ? `Running Existing RAG (${provider})...`
                : null,
          pipelineStage: pipeline === "intelligent" ? "planning" : "starting",
        }),
      );

      try {
        const response = await api.askQuestion(
          message,
          model,
          includeSources,
          pipeline,
          provider,
          visualMode,
          commandOpts,
        );
        if (reqId !== streamGenerationRef.current) return;

        setState((prev) =>
          transitionToCompleted(prev, {
            requestId: response.request_id ?? response.visual?.request_id ?? undefined,
            question: message,
            answer: response.answer,
            sources: response.sources,
            modelUsed: response.model_used,
            providerUsed: response.provider_used ?? response.intelligent_trace?.provider_used ?? undefined,
            requestedProvider: response.requested_provider ?? provider,
            fallbackUsed: response.fallback_used ?? response.intelligent_trace?.fallback_used,
            fallbackReason: response.fallback_reason,
            pipelineUsed: response.pipeline_used ?? pipeline,
            commandUsed: response.command_used ?? commandOpts?.command_name ?? undefined,
            intelligentTrace: response.intelligent_trace ?? undefined,
            visual: response.visual ?? undefined,
            fallbackReq,
          }),
        );
      } catch (error) {
        if (reqId !== streamGenerationRef.current) return;
        const isEmptyErr =
          error instanceof ApiError && error.detail === "empty_response";
        const errorMessage = isEmptyErr
          ? EMPTY_RESPONSE_MSG
          : error instanceof ApiError
            ? error.detail || EMPTY_RESPONSE_MSG
            : EMPTY_RESPONSE_MSG;

        setState((prev) =>
          transitionToFailed(prev, {
            message: errorMessage,
            category: isEmptyErr ? "empty_response" : "failed",
            fallbackReq,
          }),
        );
      }
    },
    [],
  );

  /** SSE streaming request */
  const sendMessageStreaming = React.useCallback(
    (
      message: string,
      model?: string,
      includeSources?: boolean,
      pipeline: RagPipelineId = "existing",
      provider?: LlmProviderId,
      visualMode?: VisualGenerationMode,
      commandOpts?: CommandRequestOptions,
    ) => {
      // Cancel any in-flight SSE before starting a new turn (prevents overlapping streams).
      abortRef.current?.abort();
      const streamId = ++streamGenerationRef.current;
      const fallbackReq: LastFailedRequest = {
        mode: "stream",
        message,
        model,
        provider,
        visualMode,
        includeSources,
        pipeline,
        commandOpts,
      };

      setState((prev) =>
        transitionToPending(prev, {
          streamingAnswer: "",
          pipelineStatus:
            pipeline === "intelligent"
              ? `Profiling document & planning queries${provider ? ` (${provider})` : ""}...`
              : `Running baseline RAG pipeline${provider ? ` (${provider})` : ""}...`,
          pipelineStage: pipeline === "intelligent" ? "planning" : "starting",
        }),
      );

      const questionRef = message;
      let accumulated = "";

      const controller = streamQuestion(
        {
          question: message,
          model,
          provider,
          include_sources: includeSources,
          pipeline,
          visual_mode: visualMode,
          ...(commandOpts ?? {}),
        },
        {
          onStatus(stage, statusMessage) {
            if (streamId !== streamGenerationRef.current) return;
            setState((prev) => ({
              ...prev,
              pipelineStatus: statusMessage,
              pipelineStage: stage || prev.pipelineStage,
            }));
          },
          onToken(text) {
            if (streamId !== streamGenerationRef.current) return;
            accumulated += text;
            setState((prev) => transitionToStreaming(prev, accumulated));
          },
          onDone(meta) {
            if (streamId !== streamGenerationRef.current) return;
            setState((prev) =>
              transitionToCompleted(prev, {
                requestId: meta.request_id ?? meta.visual?.request_id ?? undefined,
                question: questionRef,
                answer: accumulated,
                sources: meta.sources,
                modelUsed: meta.model_used,
                providerUsed: meta.provider_used ?? meta.intelligent_trace?.provider_used ?? undefined,
                requestedProvider: meta.requested_provider ?? provider,
                fallbackUsed: meta.fallback_used ?? meta.intelligent_trace?.fallback_used,
                fallbackReason: meta.fallback_reason,
                pipelineUsed: meta.pipeline_used ?? pipeline,
                commandUsed: meta.command_used ?? commandOpts?.command_name ?? undefined,
                intelligentTrace: meta.intelligent_trace ?? undefined,
                visual: meta.visual ?? undefined,
                fallbackReq,
              }),
            );
          },
          onError(msg, errMeta) {
            if (streamId !== streamGenerationRef.current) return;
            const prov =
              errMeta?.failed_providers && errMeta.failed_providers.length > 0
                ? errMeta.failed_providers.join(", ")
                : errMeta?.provider ?? provider;
            const formattedMsg = prov ? `[${prov}] ${msg}` : msg;
            setState((prev) =>
              transitionToFailed(prev, {
                message: formattedMsg,
                category: errMeta?.error_category,
                partialText: accumulated,
                pipelineUsed: pipeline,
                fallbackReq,
              }),
            );
          },
        },
      );

      abortRef.current = controller;
    },
    [],
  );

  /** Side-by-side Teacher Demonstration comparison */
  const sendComparison = React.useCallback(
    async (
      message: string,
      model?: string,
      includeSources = true,
      provider?: LlmProviderId,
      visualMode?: VisualGenerationMode,
      commandOpts?: CommandRequestOptions,
    ) => {
      abortRef.current?.abort();
      const reqId = ++streamGenerationRef.current;
      const fallbackReq: LastFailedRequest = {
        mode: "compare",
        message,
        model,
        provider,
        visualMode,
        includeSources,
        commandOpts,
      };

      setState((prev) =>
        transitionToPending(prev, {
          streamingAnswer: null,
          pipelineStatus:
            `Running Existing RAG and Intelligent RAG independently${provider ? ` (${provider})` : ""}...`,
        }),
      );

      try {
        const comparison = await api.comparePipelines(
          message,
          model,
          includeSources,
          provider,
          visualMode,
          commandOpts,
        );
        if (reqId !== streamGenerationRef.current) return;
        const primaryAnswer =
          comparison.intelligent.answer || comparison.existing.answer;

        setState((prev) =>
          transitionToCompleted(prev, {
            question: message,
            answer: primaryAnswer,
            sources: comparison.intelligent.sources,
            modelUsed:
              comparison.intelligent.model_used ??
              comparison.existing.model_used ??
              undefined,
            providerUsed:
              comparison.intelligent.provider_used ??
              comparison.existing.provider_used ??
              provider,
            requestedProvider: comparison.provider_requested ?? provider,
            fallbackUsed: Boolean(
              comparison.intelligent.fallback_used ||
                comparison.existing.fallback_used,
            ),
            pipelineUsed: "intelligent",
            commandUsed: commandOpts?.command_name ?? undefined,
            comparison,
            fallbackReq,
          }),
        );
      } catch (error) {
        if (reqId !== streamGenerationRef.current) return;
        const errorMessage =
          error instanceof ApiError
            ? error.detail || EMPTY_RESPONSE_MSG
            : EMPTY_RESPONSE_MSG;
        setState((prev) =>
          transitionToFailed(prev, {
            message: errorMessage,
            category: "failed",
            fallbackReq,
          }),
        );
      }
    },
    [],
  );

  const retryLastRequest = React.useCallback(() => {
    const last = state.lastFailedRequest;
    if (!last || state.isLoading) return;
    if (last.mode === "compare") {
      void sendComparison(
        last.message,
        last.model,
        last.includeSources ?? true,
        last.provider,
        last.visualMode,
        last.commandOpts,
      );
    } else if (last.mode === "stream") {
      sendMessageStreaming(
        last.message,
        last.model,
        last.includeSources,
        last.pipeline ?? "existing",
        last.provider,
        last.visualMode,
        last.commandOpts,
      );
    } else {
      void sendMessage(
        last.message,
        last.model,
        last.includeSources,
        last.pipeline ?? "existing",
        last.provider,
        last.visualMode,
        last.commandOpts,
      );
    }
  }, [
    state.lastFailedRequest,
    state.isLoading,
    sendComparison,
    sendMessageStreaming,
    sendMessage,
  ]);

  const cancelStream = React.useCallback(() => {
    // Abort fetch reader first, then normalize UI state.
    abortRef.current?.abort();
    streamGenerationRef.current += 1;
    setState((prev) => ({
      ...prev,
      isLoading: false,
      streamingAnswer: null,
      pipelineStatus: null,
      pipelineStage: null,
      requestStatus: "idle",
    }));
  }, []);

  const clearHistory = React.useCallback(() => {
    abortRef.current?.abort();
    activeVisualPollersRef.current.clear();
    streamGenerationRef.current += 1;
    setState(initialChatState);
  }, []);

  const setChatHistory = React.useCallback((entries: ChatEntry[]) => {
    setState((prev) => ({ ...prev, chatHistory: entries }));
  }, []);

  return {
    ...state,
    sendMessage,
    sendMessageStreaming,
    sendComparison,
    retryVisualGeneration,
    retryingVisualIds,
    retryLastRequest,
    clearHistory,
    cancelStream,
    setChatHistory,
  };
}
