/**
 * Pure state-transition helpers for chat request lifecycle.
 *
 * Keeps loading, streaming, completed, empty_response, failed, and interrupted
 * transitions consistent across hooks and testable without DOM mounting.
 */

import { createChatEntry } from "./chat-history.ts";
import type {
  AskQuestionRequest,
  ChatEntry,
  CompareResponse,
  IntelligentPipelineTrace,
  LlmProviderId,
  RagPipelineId,
  VisualGenerationMode,
  VisualResult,
} from "../types/index.ts";

export type CommandRequestOptions = Pick<
  AskQuestionRequest,
  | "command_id"
  | "command_name"
  | "command_payload"
  | "command_variables"
  | "conversation_history"
>;

export type ChatRequestStatus =
  | "idle"
  | "pending"
  | "streaming"
  | "completed"
  | "failed"
  | "empty_response"
  | "interrupted";

export interface LastFailedRequest {
  mode: "json" | "stream" | "compare";
  message: string;
  model?: string;
  provider?: LlmProviderId;
  visualMode?: VisualGenerationMode;
  includeSources?: boolean;
  pipeline?: RagPipelineId;
  commandOpts?: CommandRequestOptions;
}

export interface ChatState {
  chatHistory: ChatEntry[];
  isLoading: boolean;
  error: string | null;
  streamingAnswer: string | null;
  pipelineStatus: string | null;
  pipelineStage?: string | null;
  requestStatus: ChatRequestStatus;
  lastFailedRequest: LastFailedRequest | null;
}

export const EMPTY_RESPONSE_MSG =
  "Unable to generate a response right now. Please try again.";

export const initialChatState: ChatState = {
  chatHistory: [],
  isLoading: false,
  error: null,
  streamingAnswer: null,
  pipelineStatus: null,
  pipelineStage: null,
  requestStatus: "idle",
  lastFailedRequest: null,
};

export function transitionToPending(
  prev: ChatState,
  opts: {
    streamingAnswer: string | null;
    pipelineStatus: string | null;
    pipelineStage?: string | null;
  },
): ChatState {
  return {
    ...prev,
    isLoading: true,
    error: null,
    streamingAnswer: opts.streamingAnswer,
    pipelineStatus: opts.pipelineStatus,
    pipelineStage: opts.pipelineStage ?? null,
    requestStatus: "pending",
    lastFailedRequest: null,
  };
}

export function transitionToStreaming(
  prev: ChatState,
  accumulated: string,
): ChatState {
  return {
    ...prev,
    streamingAnswer: accumulated,
    pipelineStatus: null,
    pipelineStage: "generating",
    requestStatus: "streaming",
  };
}

export function transitionToCompleted(
  prev: ChatState,
  opts: {
    requestId?: string;
    question: string;
    answer: string;
    sources?: string[];
    modelUsed?: string;
    providerUsed?: string;
    requestedProvider?: string;
    fallbackUsed?: boolean;
    fallbackReason?: string | null;
    pipelineUsed?: RagPipelineId;
    commandUsed?: string;
    intelligentTrace?: IntelligentPipelineTrace;
    visual?: VisualResult | null;
    comparison?: CompareResponse;
    fallbackReq: LastFailedRequest;
  },
): ChatState {
  if (!opts.answer || opts.answer.trim().length === 0) {
    return transitionToFailed(prev, {
      message: EMPTY_RESPONSE_MSG,
      category: "empty_response",
      fallbackReq: opts.fallbackReq,
    });
  }

  const entry: ChatEntry = {
    ...createChatEntry({
      question: opts.question,
      answer: opts.answer,
      sources: opts.sources,
      modelUsed: opts.modelUsed,
    }),
    requestId: opts.requestId,
    providerUsed: opts.providerUsed,
    requestedProvider: opts.requestedProvider,
    fallbackUsed: opts.fallbackUsed,
    fallbackReason: opts.fallbackReason ?? undefined,
    pipelineUsed: opts.pipelineUsed,
    commandUsed: opts.commandUsed,
    intelligentTrace: opts.intelligentTrace,
    visual: opts.visual ?? undefined,
    comparison: opts.comparison,
    status: "completed",
  };

  return {
    ...prev,
    chatHistory: [...prev.chatHistory, entry],
    isLoading: false,
    error: null,
    streamingAnswer: null,
    pipelineStatus: null,
    pipelineStage: null,
    requestStatus: "completed",
    lastFailedRequest: null,
  };
}

export function transitionToFailed(
  prev: ChatState,
  opts: {
    message: string;
    category?: string;
    partialText?: string;
    pipelineUsed?: RagPipelineId;
    fallbackReq: LastFailedRequest;
  },
): ChatState {
  const hasPartial = Boolean(opts.partialText && opts.partialText.trim().length > 0);
  if (hasPartial && opts.partialText) {
    const interruptedEntry: ChatEntry = {
      ...createChatEntry({
        question: opts.fallbackReq.message,
        answer: opts.partialText,
      }),
      pipelineUsed: opts.pipelineUsed,
      status: "interrupted",
    };
    return {
      ...prev,
      chatHistory: [...prev.chatHistory, interruptedEntry],
      isLoading: false,
      error:
        "Response generation was interrupted before completion. You can retry below.",
      streamingAnswer: null,
      pipelineStatus: null,
      pipelineStage: null,
      requestStatus: "interrupted",
      lastFailedRequest: opts.fallbackReq,
    };
  }

  const isEmptyErr = opts.category === "empty_response";
  return {
    ...prev,
    isLoading: false,
    error: opts.message || EMPTY_RESPONSE_MSG,
    streamingAnswer: null,
    pipelineStatus: null,
    pipelineStage: null,
    requestStatus: isEmptyErr ? "empty_response" : "failed",
    lastFailedRequest: opts.fallbackReq,
  };
}

export function updateEntryVisual(
  prev: ChatState,
  opts: { requestId: string; visual: VisualResult },
): ChatState {
  let changed = false;
  const nextHistory = prev.chatHistory.map((entry) => {
    if (entry.requestId === opts.requestId) {
      changed = true;
      return { ...entry, visual: opts.visual };
    }
    if (entry.comparison) {
      let compChanged = false;
      let existing = entry.comparison.existing;
      let intelligent = entry.comparison.intelligent;
      if (existing.request_id === opts.requestId) {
        existing = { ...existing, visual: opts.visual };
        compChanged = true;
      }
      if (intelligent.request_id === opts.requestId) {
        intelligent = { ...intelligent, visual: opts.visual };
        compChanged = true;
      }
      if (compChanged) {
        changed = true;
        return {
          ...entry,
          comparison: {
            ...entry.comparison,
            existing,
            intelligent,
          },
        };
      }
    }
    return entry;
  });
  return changed ? { ...prev, chatHistory: nextHistory } : prev;
}
