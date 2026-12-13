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
import { getAuthHeaders } from "./auth-session";
import {
  consumeSseStream,
  type StreamCallbacks,
  type StreamErrorMeta,
} from "./sse-parser";
import type {
  AskQuestionRequest,
  AskQuestionResponse,
  AuthSessionResponse,
  AuthStatusResponse,
  ChatExportRequest,
  CommandListResponse,
  CommandPreviewRequest,
  CommandPreviewResponse,
  CompareResponse,
  CreateCommandRequest,
  DeleteDocumentResponse,
  ExportFormat,
  ImportCommandsResponse,
  LlmProviderId,
  RagPipelineId,
  SessionDocumentsResponse,
  SlashCommandItem,
  UpdateCommandRequest,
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
  const merged: Record<string, string> = {
    ...getAuthHeaders(),
    "X-Chat-Session-Id": sid,
  };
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

function parseBackendErrorPayload(
  raw: unknown,
  status: number,
): { message: string; category?: string } {
  const errObj = (raw && typeof raw === "object" ? raw : {}) as {
    detail?: string | { detail?: string; error_category?: string; message?: string };
    error_category?: string;
    failed_providers?: string[];
  };
  let detailStr = `HTTP error ${status}`;
  let nestedCategory = errObj.error_category;
  if (typeof errObj.detail === "string") {
    detailStr = errObj.detail;
  } else if (errObj.detail && typeof errObj.detail === "object") {
    detailStr =
      errObj.detail.detail ||
      errObj.detail.message ||
      JSON.stringify(errObj.detail);
    nestedCategory = nestedCategory || errObj.detail.error_category;
  }
  const provTag =
    errObj.failed_providers && errObj.failed_providers.length > 0
      ? `[${errObj.failed_providers.join(", ")} · HTTP ${status}] `
      : status >= 400
        ? `[HTTP ${status}] `
        : "";
  return {
    message: `${provTag}${detailStr}`,
    category: nestedCategory || detailStr,
  };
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
      const parsed = parseBackendErrorPayload(errorData, response.status);
      throw new ApiError(parsed.message, response.status, parsed.category);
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
        const rawErr = await response.json().catch(() => ({
          detail: "Unable to generate a response right now. Please try again.",
        }));
        const parsed = parseBackendErrorPayload(rawErr, response.status);
        const err = (rawErr && typeof rawErr === "object" ? rawErr : {}) as {
          error_category?: string;
          failed_providers?: string[];
          retry_after_seconds?: number | null;
        };
        callbacks.onError(
          parsed.message ||
            "Unable to generate a response right now. Please try again.",
          {
            partial_received: false,
            error_category: parsed.category || err.error_category || "http_error",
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
    return this.uploadDocuments([file]);
  },

  async uploadDocuments(
    files: File[],
    replace = false,
  ): Promise<UploadResponse> {
    const formData = new FormData();
    for (const file of files) {
      formData.append("files", file);
    }

    const url = replace
      ? `${joinApiUrl(API_ENDPOINTS.UPLOAD)}?replace=true`
      : joinApiUrl(API_ENDPOINTS.UPLOAD);

    return fetchWithErrorHandling<UploadResponse>(url, {
      method: "POST",
      body: formData,
    });
  },

  async getDocuments(): Promise<SessionDocumentsResponse> {
    return fetchWithErrorHandling<SessionDocumentsResponse>(
      joinApiUrl(API_ENDPOINTS.DOCUMENTS),
    );
  },

  async deleteDocument(documentId: string): Promise<DeleteDocumentResponse> {
    return fetchWithErrorHandling<DeleteDocumentResponse>(
      `${joinApiUrl(API_ENDPOINTS.DOCUMENTS)}/${encodeURIComponent(documentId)}`,
      { method: "DELETE" },
    );
  },

  async clearDocuments(): Promise<SessionDocumentsResponse> {
    return fetchWithErrorHandling<SessionDocumentsResponse>(
      joinApiUrl(API_ENDPOINTS.DOCUMENTS),
      { method: "DELETE" },
    );
  },

  /**
   * Export selected conversation Q&A exchanges as formatted A4 PDF or editable DOCX.
   */
  async exportChatDocument(
    format: ExportFormat,
    payload: ChatExportRequest,
  ): Promise<{ blob: Blob; filename: string }> {
    const endpoint =
      format === "docx" ? API_ENDPOINTS.EXPORT_DOCX : API_ENDPOINTS.EXPORT_PDF;
    let response: Response;
    try {
      response = await fetch(
        joinApiUrl(endpoint),
        withSessionHeaders({
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ ...payload, format }),
        }),
      );
    } catch {
      throw new ApiError(
        "Network error while exporting conversation. Check if the backend server is running.",
        0,
        "Connection failed",
      );
    }

    if (!response.ok) {
      const errorData = await response.json().catch(() => ({
        detail: `Export failed with HTTP ${response.status}`,
      }));
      throw new ApiError(
        errorData.detail || `Export failed (HTTP ${response.status})`,
        response.status,
        errorData.error_category || errorData.detail,
      );
    }

    const blob = await response.blob();
    const disp = response.headers.get("content-disposition") || "";
    const match = /filename="?([^";\n]+)"?/i.exec(disp);
    const filename =
      (match && match[1]?.trim()) ||
      `chat-export-${Date.now()}.${format}`;
    return { blob, filename };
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
    commandOpts?: Pick<
      AskQuestionRequest,
      | "command_id"
      | "command_name"
      | "command_payload"
      | "command_variables"
      | "conversation_history"
    >,
  ): Promise<AskQuestionResponse> {
    const requestBody: AskQuestionRequest = {
      question,
      ...(commandOpts ?? {}),
    };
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
    commandOpts?: Pick<
      AskQuestionRequest,
      | "command_id"
      | "command_name"
      | "command_payload"
      | "command_variables"
      | "conversation_history"
    >,
  ): Promise<CompareResponse> {
    const requestBody: AskQuestionRequest = {
      question,
      include_sources: includeSources,
      ...(commandOpts ?? {}),
    };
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

  // -------------------------------------------------------------------------
  // Supabase Auth & Cloud Slash Commands
  // -------------------------------------------------------------------------

  async getAuthStatus(): Promise<AuthStatusResponse> {
    return fetchWithErrorHandling<AuthStatusResponse>(
      joinApiUrl(API_ENDPOINTS.AUTH_STATUS),
    );
  },

  async signUp(email: string, password: string): Promise<AuthSessionResponse> {
    return fetchWithErrorHandling<AuthSessionResponse>(
      joinApiUrl(API_ENDPOINTS.AUTH_SIGNUP),
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, password }),
      },
    );
  },

  async login(email: string, password: string): Promise<AuthSessionResponse> {
    return fetchWithErrorHandling<AuthSessionResponse>(
      joinApiUrl(API_ENDPOINTS.AUTH_LOGIN),
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, password }),
      },
    );
  },

  async refreshAuthSession(refreshToken: string): Promise<AuthSessionResponse> {
    return fetchWithErrorHandling<AuthSessionResponse>(
      joinApiUrl(API_ENDPOINTS.AUTH_REFRESH),
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ refresh_token: refreshToken }),
      },
    );
  },

  async logout(): Promise<{ message: string }> {
    return fetchWithErrorHandling<{ message: string }>(
      joinApiUrl(API_ENDPOINTS.AUTH_LOGOUT),
      { method: "POST" },
    );
  },

  async listCommands(params?: {
    search?: string;
    category?: string;
    favoriteOnly?: boolean;
    seedIfEmpty?: boolean;
  }): Promise<CommandListResponse> {
    const qs = new URLSearchParams();
    if (params?.search) qs.set("q", params.search);
    if (params?.category) qs.set("category", params.category);
    if (params?.favoriteOnly) qs.set("favorites_only", "true");
    if (params?.seedIfEmpty) qs.set("seed_if_empty", "true");
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return fetchWithErrorHandling<CommandListResponse>(
      `${joinApiUrl(API_ENDPOINTS.COMMANDS)}${suffix}`,
    );
  },

  async createCommand(req: CreateCommandRequest): Promise<SlashCommandItem> {
    return fetchWithErrorHandling<SlashCommandItem>(
      joinApiUrl(API_ENDPOINTS.COMMANDS),
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(req),
      },
    );
  },

  async updateCommand(
    id: string,
    req: UpdateCommandRequest,
  ): Promise<SlashCommandItem> {
    return fetchWithErrorHandling<SlashCommandItem>(
      `${joinApiUrl(API_ENDPOINTS.COMMANDS)}/${encodeURIComponent(id)}`,
      {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(req),
      },
    );
  },

  async deleteCommand(id: string): Promise<{ deleted: boolean; id: string }> {
    return fetchWithErrorHandling<{ deleted: boolean; id: string }>(
      `${joinApiUrl(API_ENDPOINTS.COMMANDS)}/${encodeURIComponent(id)}`,
      { method: "DELETE" },
    );
  },

  async duplicateCommand(
    id: string,
    newName?: string,
  ): Promise<SlashCommandItem> {
    return fetchWithErrorHandling<SlashCommandItem>(
      `${joinApiUrl(API_ENDPOINTS.COMMANDS)}/${encodeURIComponent(id)}/duplicate`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(newName ? { new_name: newName } : {}),
      },
    );
  },

  async toggleCommandFavorite(id: string): Promise<SlashCommandItem> {
    return fetchWithErrorHandling<SlashCommandItem>(
      `${joinApiUrl(API_ENDPOINTS.COMMANDS)}/${encodeURIComponent(id)}/favorite`,
      { method: "POST" },
    );
  },

  async previewCommand(
    req: CommandPreviewRequest,
  ): Promise<CommandPreviewResponse> {
    return fetchWithErrorHandling<CommandPreviewResponse>(
      joinApiUrl(API_ENDPOINTS.COMMANDS_PREVIEW),
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(req),
      },
    );
  },

  async exportCommandsJson(): Promise<Blob> {
    const response = await fetch(
      joinApiUrl(API_ENDPOINTS.COMMANDS_EXPORT),
      withSessionHeaders({ method: "GET" }),
    );
    if (!response.ok) {
      const errData = await response.json().catch(() => ({
        detail: `HTTP error ${response.status}`,
      }));
      const parsed = parseBackendErrorPayload(errData, response.status);
      throw new ApiError(parsed.message, response.status, parsed.category);
    }
    return response.blob();
  },

  async importCommandsJson(
    entries: Array<Record<string, unknown>>,
    duplicate_strategy: "inspect" | "skip" | "replace" | "rename",
  ): Promise<ImportCommandsResponse> {
    return fetchWithErrorHandling<ImportCommandsResponse>(
      joinApiUrl(API_ENDPOINTS.COMMANDS_IMPORT),
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ commands: entries, duplicate_strategy }),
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
