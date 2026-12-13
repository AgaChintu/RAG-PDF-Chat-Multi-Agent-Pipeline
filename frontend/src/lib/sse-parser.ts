/**
 * Resilient SSE stream consumer shared by api.ts and unit tests.
 *
 * Handles:
 * - `event:` and `data:` lines split across arbitrary TCP chunk boundaries
 * - `\r\n` and `\n` line endings
 * - Flushing final buffered lines on stream EOF
 * - Skipping malformed JSON lines without dropping valid events
 * - Reporting abrupt stream closure when no terminal `done` or `error` event arrived
 */

import type {
  IntelligentPipelineTrace,
  RagPipelineId,
  VisualResult,
} from "@/types";

export interface StreamErrorMeta {
  partial_received?: boolean;
  error_category?: string;
  failed_providers?: string[];
  retry_after_seconds?: number | null;
  provider?: string | null;
}

export interface StreamCallbacks {
  onToken: (text: string) => void;
  onDone: (meta: {
    request_id?: string;
    model_used?: string;
    provider_used?: string;
    requested_provider?: string;
    fallback_used?: boolean;
    fallback_reason?: string | null;
    processing_time?: number;
    sources?: string[];
    pipeline_used?: RagPipelineId;
    command_used?: string | null;
    intelligent_trace?: IntelligentPipelineTrace;
    visual?: VisualResult | null;
  }) => void;
  onError: (message: string, meta?: StreamErrorMeta) => void;
  onStatus?: (stage: string, message: string) => void;
}

export async function consumeSseStream(
  body: ReadableStream<Uint8Array>,
  callbacks: StreamCallbacks,
  signal?: AbortSignal,
): Promise<void> {
  let terminalEventSeen = false;
  let receivedAnyText = false;
  let eventName = "";
  let dataLines: string[] = [];

  const dispatchEvent = (rawEvent: string, rawData: string) => {
    const trimmedData = rawData.trim();
    if (!trimmedData) return;
    if (trimmedData === "[DONE]") {
      if (!terminalEventSeen) {
        terminalEventSeen = true;
        callbacks.onDone({});
      }
      return;
    }
    try {
      const data = JSON.parse(trimmedData);
      const ev = rawEvent || "message";
      switch (ev) {
        case "token": {
          const content = typeof data.content === "string" ? data.content : "";
          if (content) {
            if (content.trim().length > 0) receivedAnyText = true;
            callbacks.onToken(content);
          }
          break;
        }
        case "done":
          terminalEventSeen = true;
          callbacks.onDone(data);
          break;
        case "error":
          terminalEventSeen = true;
          callbacks.onError(
            data.message ??
              "Unable to generate a response right now. Please try again.",
            {
              partial_received: Boolean(data.partial_received) || receivedAnyText,
              error_category: data.error_category,
              failed_providers: Array.isArray(data.failed_providers)
                ? data.failed_providers
                : undefined,
              retry_after_seconds: data.retry_after_seconds,
              provider: data.provider,
            },
          );
          break;
        case "status":
          callbacks.onStatus?.(data.stage, data.message);
          break;
      }
    } catch {
      /* skip malformed JSON chunk without dropping subsequent valid events */
    }
  };

  const processLines = (lines: string[]) => {
    for (const line of lines) {
      if (line === "") {
        if (dataLines.length > 0) {
          dispatchEvent(eventName, dataLines.join("\n"));
          dataLines = [];
        }
        eventName = "";
        continue;
      }
      if (line.startsWith(":")) {
        continue;
      }
      if (line.startsWith("event:")) {
        eventName = line.slice(6).trim();
      } else if (line.startsWith("data:")) {
        dataLines.push(line.slice(5).trimStart());
      }
    }
  };

  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;

    buffer += decoder.decode(value, { stream: true });
    const lines = buffer.split(/\r?\n/);
    buffer = lines.pop() ?? "";
    processLines(lines);
  }

  buffer += decoder.decode();
  if (buffer.length > 0) {
    processLines(buffer.split(/\r?\n/));
  }
  if (dataLines.length > 0) {
    dispatchEvent(eventName, dataLines.join("\n"));
    dataLines = [];
  }

  if (!terminalEventSeen && !signal?.aborted) {
    callbacks.onError(
      receivedAnyText
        ? "Response stream was interrupted before completion."
        : "Unable to generate a response right now. Please try again.",
      {
        partial_received: receivedAnyText,
        error_category: receivedAnyText ? "stream_interrupted" : "empty_response",
      },
    );
  }
}
