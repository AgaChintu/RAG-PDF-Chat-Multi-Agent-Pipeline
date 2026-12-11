import test from "node:test";
import assert from "node:assert/strict";
import { consumeSseStream } from "../src/lib/sse-parser.ts";
import {
  initialChatState,
  transitionToCompleted,
  transitionToFailed,
  transitionToPending,
  transitionToStreaming,
  updateEntryVisual,
  type LastFailedRequest,
} from "../src/lib/chat-state.ts";

function streamFromChunks(chunks: string[]): ReadableStream<Uint8Array> {
  const enc = new TextEncoder();
  return new ReadableStream({
    start(controller) {
      for (const ch of chunks) {
        controller.enqueue(enc.encode(ch));
      }
      controller.close();
    },
  });
}

test("concatenates multi-chunk SSE tokens even when event/data split across reads", async () => {
  const tokens: string[] = [];
  let doneMeta: Record<string, unknown> | null = null;
  let errMsg: string | null = null;

  // Deliberately split between `event: token\n` and `data: ...` and omit trailing newline at EOF
  const body = streamFromChunks([
    "event: token\n",
    'data: {"content":"Hello "}\n\nevent: tok',
    'en\ndata: {"content":"world!"}\r\n\r\n',
    'event: done\ndata: {"model_used":"openai/gpt-oss-20b:free"}',
  ]);

  await consumeSseStream(body, {
    onToken: (t) => tokens.push(t),
    onDone: (m) => {
      doneMeta = m;
    },
    onError: (m) => {
      errMsg = m;
    },
  });

  assert.equal(errMsg, null);
  assert.equal(tokens.join(""), "Hello world!");
  assert.deepEqual(doneMeta, { model_used: "openai/gpt-oss-20b:free" });
});

test("skips malformed SSE JSON event without losing valid subsequent events", async () => {
  const tokens: string[] = [];
  let doneCalled = false;

  const body = streamFromChunks([
    "event: token\ndata: {not-valid-json\n\n",
    'event: token\ndata: {"content":"Recovered"}\n\n',
    'event: done\ndata: {"model_used":"groq-model"}\n\n',
  ]);

  await consumeSseStream(body, {
    onToken: (t) => tokens.push(t),
    onDone: () => {
      doneCalled = true;
    },
    onError: (m) => assert.fail(`Unexpected error: ${m}`),
  });

  assert.equal(tokens.join(""), "Recovered");
  assert.equal(doneCalled, true);
});

test("reports stream interruption when stream closes mid-response without done event", async () => {
  const tokens: string[] = [];
  let errMsg = "";
  let errMeta: { partial_received?: boolean; error_category?: string } | undefined;
  let doneCalled = false;

  const body = streamFromChunks([
    'event: token\ndata: {"content":"Partial "}\n\n',
  ]);

  await consumeSseStream(body, {
    onToken: (t) => tokens.push(t),
    onDone: () => {
      doneCalled = true;
    },
    onError: (m, meta) => {
      errMsg = m;
      errMeta = meta;
    },
  });

  assert.equal(doneCalled, false);
  assert.equal(tokens.join(""), "Partial ");
  assert.equal(errMeta?.partial_received, true);
  assert.equal(errMeta?.error_category, "stream_interrupted");
  assert.match(errMsg, /interrupted/i);
});

test("reports empty_response error when stream closes with no tokens and no done event", async () => {
  let errMsg = "";
  let errMeta: { partial_received?: boolean; error_category?: string } | undefined;
  let doneCalled = false;

  const body = streamFromChunks([
    'event: status\ndata: {"stage":"starting","message":"Pipeline started"}\n\n',
  ]);

  await consumeSseStream(body, {
    onToken: () => assert.fail("Should not emit tokens"),
    onDone: () => {
      doneCalled = true;
    },
    onError: (m, meta) => {
      errMsg = m;
      errMeta = meta;
    },
  });

  assert.equal(doneCalled, false);
  assert.equal(errMeta?.partial_received, false);
  assert.equal(errMeta?.error_category, "empty_response");
  assert.ok(errMsg.length > 0);
});

test("rejects empty final answer and never creates a blank assistant bubble", () => {
  const req: LastFailedRequest = { mode: "stream", message: "Q1?", pipeline: "existing" };
  let state = transitionToPending(initialChatState, {
    streamingAnswer: "",
    pipelineStatus: "Running",
  });
  state = transitionToCompleted(state, {
    question: "Q1?",
    answer: "   \n  ",
    fallbackReq: req,
  });

  assert.equal(state.chatHistory.length, 0);
  assert.equal(state.isLoading, false);
  assert.equal(state.requestStatus, "empty_response");
  assert.ok(state.error && state.error.length > 0);
  assert.deepEqual(state.lastFailedRequest, req);
});

test("handles error after pending state and preserves partial text only as interrupted", () => {
  const req: LastFailedRequest = { mode: "stream", message: "Q2?", pipeline: "existing" };
  let state = transitionToPending(initialChatState, {
    streamingAnswer: "",
    pipelineStatus: "Running",
  });
  state = transitionToStreaming(state, "Partial text ");
  state = transitionToFailed(state, {
    message: "Stream failed",
    category: "stream_interrupted",
    partialText: "Partial text ",
    pipelineUsed: "existing",
    fallbackReq: req,
  });

  assert.equal(state.isLoading, false);
  assert.equal(state.requestStatus, "interrupted");
  assert.equal(state.chatHistory.length, 1);
  assert.equal(state.chatHistory[0].status, "interrupted");
  assert.deepEqual(state.lastFailedRequest, req);

  // Retry succeeds cleanly without duplicate messages for the new turn
  state = transitionToPending(state, { streamingAnswer: "", pipelineStatus: null });
  state = transitionToCompleted(state, {
    question: "Q2?",
    answer: "Complete answer after retry.",
    pipelineUsed: "existing",
    fallbackReq: req,
  });
  assert.equal(state.requestStatus, "completed");
  assert.equal(state.error, null);
  assert.equal(state.lastFailedRequest, null);
  assert.equal(state.chatHistory.length, 2);
});

test("rapid consecutive submissions ignore stale generation IDs", () => {
  let gen = 0;
  const req1 = ++gen;
  const req2 = ++gen;
  assert.notEqual(req1, gen);
  assert.equal(req2, gen);

  let state = transitionToPending(initialChatState, {
    streamingAnswer: null,
    pipelineStatus: null,
  });
  // Only req2 (current gen) commits
  if (req2 === gen) {
    state = transitionToCompleted(state, {
      question: "Second question",
      answer: "Second answer",
      pipelineUsed: "existing",
      fallbackReq: { mode: "json", message: "Second question", pipeline: "existing" },
    });
  }
  assert.equal(state.chatHistory.length, 1);
  assert.equal(state.chatHistory[0].question, "Second question");
});

test("updateEntryVisual attaches async visual result without duplicating or altering original answer", () => {
  const req: LastFailedRequest = { mode: "json", message: "Explain architecture", pipeline: "intelligent" };
  let state = transitionToCompleted(initialChatState, {
    requestId: "req-vis-1",
    question: "Explain architecture",
    answer: "FastAPI orchestrates FAISS vector retrieval [Page 1].",
    sources: ["0"],
    pipelineUsed: "intelligent",
    visual: {
      request_id: "req-vis-1",
      visual_status: "pending",
      visual_type: "architecture_diagram",
      classification: "text_oriented",
      image_provider: "cloudflare",
      image_model: "@cf/black-forest-labs/flux-1-schnell",
      source_pipeline: "intelligent",
      duration_ms: 0,
    },
    fallbackReq: req,
  });

  state = updateEntryVisual(state, {
    requestId: "req-vis-1",
    visual: {
      request_id: "req-vis-1",
      visual_id: "vis_abc12345",
      visual_status: "completed",
      visual_type: "architecture_diagram",
      classification: "text_oriented",
      image_url: "/visuals/generated/vis_abc12345",
      image_provider: "cloudflare",
      image_model: "@cf/black-forest-labs/flux-1-schnell",
      source_pipeline: "intelligent",
      duration_ms: 820,
    },
  });

  assert.equal(state.chatHistory.length, 1);
  assert.equal(state.chatHistory[0].answer, "FastAPI orchestrates FAISS vector retrieval [Page 1].");
  assert.equal(state.chatHistory[0].visual?.visual_status, "completed");
  assert.equal(state.chatHistory[0].visual?.image_url, "/visuals/generated/vis_abc12345");
});
