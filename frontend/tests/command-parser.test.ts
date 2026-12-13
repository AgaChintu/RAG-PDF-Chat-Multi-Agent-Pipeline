import test from "node:test";
import assert from "node:assert/strict";
import {
  detectAutocompleteQuery,
  filterCommandsLocally,
  findMissingRequiredVariables,
  parseSubmittedSlashCommand,
  validateCommandName,
} from "../src/lib/command-parser.ts";
import type { SlashCommandItem } from "../src/types/index.ts";

const makeCmd = (
  name: string,
  description: string,
  category: SlashCommandItem["category"] = "General",
  overrides: Partial<SlashCommandItem> = {},
): SlashCommandItem => ({
  id: `id-${name}`,
  user_id: "guest",
  name,
  description,
  instructions: `Run ${name} on {input}`,
  category,
  configuration: {
    include_uploaded_docs: true,
    use_conversation_history: true,
    include_citations: true,
    enable_web_search: false,
    structured_output: true,
    preferred_language: null,
    preferred_format: null,
    required_variables: [],
    optional_variables: ["input"],
  },
  is_builtin: true,
  action_type: "prompt",
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
  usage_count: 0,
  last_used_at: null,
  is_favorite: false,
  ...overrides,
});

test("detectAutocompleteQuery triggers on leading slash only", () => {
  assert.equal(detectAutocompleteQuery("/", 1), "");
  assert.equal(detectAutocompleteQuery("/ex", 3), "ex");
  assert.equal(detectAutocompleteQuery("  /rag-t", 8), "rag-t");
  assert.equal(detectAutocompleteQuery("/explain what is rag?", 21), null);
  assert.equal(detectAutocompleteQuery("https://example.com/ex", 22), null);
  assert.equal(detectAutocompleteQuery("foo/bar", 7), null);
  assert.equal(detectAutocompleteQuery("1/2", 3), null);
  assert.equal(detectAutocompleteQuery("```\n/explain", 12), null);
});

test("filterCommandsLocally prioritizes favorites & prefix matches instantly", () => {
  const list = [
    makeCmd("/explain", "Explain concepts simply"),
    makeCmd("/export-chat", "Export chat as PDF"),
    makeCmd("/summarize", "Summarize document", "Document Analysis", { is_favorite: true }),
    makeCmd("/rag-test", "Generate RAG test questions", "RAG"),
  ];

  const ex = filterCommandsLocally(list, "ex").map((c) => c.name);
  assert.deepEqual(ex, ["/explain", "/export-chat"]);

  const sum = filterCommandsLocally(list, "sum").map((c) => c.name);
  assert.deepEqual(sum, ["/summarize"]);

  const all = filterCommandsLocally(list, "").map((c) => c.name);
  assert.equal(all[0], "/summarize");
});

test("validateCommandName enforces syntax and reserved actions", () => {
  assert.equal(validateCommandName("/study-notes"), null);
  assert.ok(validateCommandName("study-notes"));
  assert.ok(validateCommandName("/study notes"));
  assert.ok(validateCommandName("/new"));
  assert.ok(validateCommandName("/manage"));
});

test("parseSubmittedSlashCommand and required variable detection work cleanly", () => {
  assert.deepEqual(parseSubmittedSlashCommand("/explain What is FAISS?"), {
    commandName: "/explain",
    argsText: "What is FAISS?",
  });
  assert.equal(parseSubmittedSlashCommand("https://site.com/path"), null);

  const reqCmd = makeCmd("/teach", "Teach topic", "Education", {
    configuration: {
      include_uploaded_docs: true,
      use_conversation_history: true,
      include_citations: true,
      enable_web_search: false,
      structured_output: true,
      required_variables: ["topic"],
      optional_variables: [],
    },
  });
  assert.deepEqual(findMissingRequiredVariables(reqCmd, ""), ["topic"]);
  assert.deepEqual(findMissingRequiredVariables(reqCmd, "Neural Nets"), []);
});
