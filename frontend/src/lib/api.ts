/**
 * API Client Module
 *
 * Centralized API client for all backend communication.
 * Handles requests, responses, error handling, and SSE streaming.
 *
 * Walkthrough:
 *   1. ``withSessionHeaders`` injects ``X-Chat-Session-Id`` (see ``chat-session.ts``).
 *   2. JSON helpers use ``fetchWithErrorHandling``; streaming uses manual ``fetch`` + ReadableStream.
 *   3. ``api`` object groups REST calls used by hooks and components.
 */

import { API_ENDPOINTS, joinApiUrl } from "./constants";
import { getChatApiSessionId, isValidChatApiSessionId } from "./chat-session";
import {
  consumeSseStream,
  type StreamCallbacks,
  type StreamErrorMeta,
} from "./sse-parser";
import type {
  AskQuestionRequest,
  AskQuestionResponse,
  CompareResponse,
  LlmProviderId,
  RagPipelineId,
  UploadResponse,
  StatusResponse,
  APIError,
  RuntimeSummary,
  VisualGenerationMode,
  VisualResult,
} from "@/types";

/**
 * Custom error class for API errors
 */
export class ApiError extends Error {
  status: number;
  detail: string;

  constructor(message: string, status: number, detail?: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail || message;
  }
}

function withSessionHeaders(init?: RequestInit): RequestInit {
  // Every stateful backend route is partitioned by this session header.
  // If we ever send a malformed value, upload/status/ask routes should fail fast.
  const sid = getChatApiSessionId();
  if (!isValidChatApiSessionId(sid)) {
    throw new ApiError(
      "Chat session id is missing or invalid. Use a modern browser with Web Crypto enabled.",
      400,
      "missing_session_id",
    );
  }
  const merged: Record<string, string> = { "X-Chat-Session-Id": sid };
  const inHeaders = init?.headers;
  if (inHeaders instanceof Headers) {
    inHeaders.forEach((v, k) => {
      if (k.toLowerCase() !== "x-chat-session-id") merged[k] = v;
    });
  } else if (inHeaders && typeof inHeaders === "object") {
    for (const [k, v] of Object.entries(inHeaders as Record<string, string>)) {
      if (k.toLowerCase() !== "x-chat-session-id" && v !== undefined) {
        merged[k] = String(v);
      }
    }
  }
  return { ...init, headers: merged };
}

/**
 * Base fetch wrapper with error handling
 */
async function fetchWithErrorHandling<T>(
  url: string,
  options?: RequestInit,
): Promise<T> {
  try {
    // Single wrapper keeps network error shape consistent for all callers/hooks.
    const response = await fetch(url, withSessionHeaders(options));

    if (!response.ok) {
      const errorData: APIError & {
        error_category?: string;
        failed_providers?: string[];
        retry_after_seconds?: number | null;
      } = await response.json().catch(() => ({
        detail: `HTTP error ${response.status}`,
      }));
      const provTag =
        errorData.failed_providers && errorData.failed_providers.length > 0
          ? `[${errorData.failed_providers.join(", ")} · HTTP ${response.status}] `
          : response.status >= 400
            ? `[HTTP ${response.status}] `
            : "";
      throw new ApiError(
        `${provTag}${errorData.detail}`,
        response.status,
        errorData.error_category || errorData.detail,
      );
    }

    const data = (await response.json()) as T;
    return data;
  } catch (error) {
    if (error instanceof ApiError) {
      throw error;
    }
    throw new ApiError(
      "Network error. Please check if the backend server is running.",
      0,
      "Connection failed",
    );
  }
}

// ---------------------------------------------------------------------------
// SSE streaming helpers
// ---------------------------------------------------------------------------

export type { StreamCallbacks, StreamErrorMeta };

/**
 * Open an SSE connection to the streaming /ask endpoint and dispatch
 * incremental events to the supplied callbacks.
 *
 * Returns an AbortController so the caller can cancel the stream.
 */
export function streamQuestion(
  request: AskQuestionRequest,
  callbacks: StreamCallbacks,
): AbortController {
  const controller = new AbortController();

  (async () => {
    try {
      const response = await fetch(
        joinApiUrl(API_ENDPOINTS.ASK_STREAM),
        withSessionHeaders({
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(request),
          signal: controller.signal,
        }),
      );

      if (!response.ok || !response.body) {
        const err = await response.json().catch(() => ({
          detail: "Unable to generate a response right now. Please try again.",
        }));
        callbacks.onError(
          err.detail ??
            "Unable to generate a response right now. Please try again.",
          {
            partial_received: false,
            error_category: err.error_category || "http_error",
            failed_providers: Array.isArray(err.failed_providers)
              ? err.failed_providers
              : undefined,
            retry_after_seconds: err.retry_after_seconds,
          },
        );
        return;
      }

      await consumeSseStream(response.body, callbacks, controller.signal);
    } catch (err) {
      if ((err as Error).name !== "AbortError") {
        callbacks.onError(
          (err as Error).message ||
            "Unable to generate a response right now. Please try again.",
          {
            partial_received: false,
            error_category: "network_error",
          },
        );
      }
    }
  })();

  return controller;
}

// ---------------------------------------------------------------------------
// REST API Client
// ---------------------------------------------------------------------------
// Grouped methods keep components free of raw URL strings and duplicate header logic.

export const api = {
  async checkHealth(): Promise<StatusResponse> {
    return fetchWithErrorHandling<StatusResponse>(
      joinApiUrl(API_ENDPOINTS.HEALTH),
    );
  },

  async getStatus(): Promise<StatusResponse> {
    return fetchWithErrorHandling<StatusResponse>(
      joinApiUrl(API_ENDPOINTS.STATUS),
    );
  },

  async uploadPDF(file: File): Promise<UploadResponse> {
    const formData = new FormData();
    formData.append("file", file);

    return fetchWithErrorHandling<UploadResponse>(
      joinApiUrl(API_ENDPOINTS.UPLOAD),
      {
        method: "POST",
        body: formData,
      },
    );
  },

  /**
   * Ask a question about the uploaded PDF (JSON response)
   */
  async askQuestion(
    question: string,
    model?: string,
    includeSources?: boolean,
    pipeline?: RagPipelineId,
    provider?: LlmProviderId,
    visualMode?: VisualGenerationMode,
  ): Promise<AskQuestionResponse> {
    const requestBody: AskQuestionRequest = { question };
    if (model) requestBody.model = model;
    if (provider) requestBody.provider = provider;
    if (includeSources) requestBody.include_sources = true;
    if (pipeline) requestBody.pipeline = pipeline;
    if (visualMode) requestBody.visual_mode = visualMode;

    const res = await fetchWithErrorHandling<AskQuestionResponse>(
      joinApiUrl(API_ENDPOINTS.ASK),
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(requestBody),
      },
    );
    if (typeof res.answer !== "string" || res.answer.trim().length === 0) {
      throw new ApiError(
        "Unable to generate a response right now. Please try again.",
        502,
        "empty_response",
      );
    }
    return res;
  },

  /**
   * Run both Existing RAG and Intelligent RAG independently on the same input.
   */
  async comparePipelines(
    question: string,
    model?: string,
    includeSources = true,
    provider?: LlmProviderId,
    visualMode?: VisualGenerationMode,
  ): Promise<CompareResponse> {
    const requestBody: AskQuestionRequest = { question, include_sources: includeSources };
    if (model) requestBody.model = model;
    if (provider) requestBody.provider = provider;
    if (visualMode) requestBody.visual_mode = visualMode;

    return fetchWithErrorHandling<CompareResponse>(
      joinApiUrl(API_ENDPOINTS.COMPARE),
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(requestBody),
      },
    );
  },

  async getVisualStatus(requestId: string): Promise<VisualResult> {
    return fetchWithErrorHandling<VisualResult>(
      joinApiUrl(`${API_ENDPOINTS.VISUALS_STATUS}/${encodeURIComponent(requestId)}`),
    );
  },

  async generateVisual(params: {
    request_id: string;
    pipeline: RagPipelineId;
    final_answer: string;
    citations?: string[];
    mode?: VisualGenerationMode;
    force?: boolean;
  }): Promise<VisualResult> {
    return fetchWithErrorHandling<VisualResult>(
      joinApiUrl(API_ENDPOINTS.VISUALS_GENERATE),
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(params),
      },
    );
  },
};

/** Public dashboard JSON — no ``X-Chat-Session-Id`` (not used by backend for this route). */
export async function fetchRuntimeSummary(
  options?: { signal?: AbortSignal },
): Promise<RuntimeSummary> {
  const response = await fetch(joinApiUrl(API_ENDPOINTS.RUNTIME_SUMMARY), {
    signal: options?.signal,
  });
  if (!response.ok) {
    const text = await response.text().catch(() => "");
    throw new ApiError(text || `HTTP ${response.status}`, response.status);
  }
  return response.json() as Promise<RuntimeSummary>;
}

export default api;
