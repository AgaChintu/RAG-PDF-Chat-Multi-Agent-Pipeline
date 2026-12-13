/**
 * Local Guest Mode Command Repository
 *
 * Distinct from authenticated Supabase Cloud Commands: provides immediate zero-login
 * functionality while allowing conflict-safe explicit import when a user signs in.
 */

import type {
  CommandCategory,
  CommandConfiguration,
  CommandUsageSummary,
  CreateCommandRequest,
  ImportCommandItemResult,
  ImportCommandsResponse,
  SlashCommandItem,
  UpdateCommandRequest,
} from "@/types";
import { COMMAND_CATEGORIES } from "@/types";
import { validateCommandName } from "./command-parser";

const GUEST_COMMANDS_KEY = "rag-pdf-chat:guest-commands:v1";
const GUEST_SEEDED_KEY = "rag-pdf-chat:guest-commands-seeded:v1";

const DEFAULT_CONFIG: CommandConfiguration = {
  include_uploaded_docs: true,
  use_conversation_history: true,
  include_citations: true,
  enable_web_search: false,
  structured_output: false,
  preferred_language: null,
  preferred_format: null,
  required_variables: [],
  optional_variables: ["input"],
};

function makeBuiltinDefaults(): SlashCommandItem[] {
  const now = new Date().toISOString();
  const defs: Array<{
    name: string;
    description: string;
    instructions: string;
    category: CommandCategory;
    configuration: CommandConfiguration;
    action_type?: "prompt" | "export_chat";
  }> = [
    {
      name: "/explain",
      description:
        "Explain any technical or non-technical concept from basic to advanced level.",
      instructions:
        "Explain the requested topic from basic to advanced level. Use simple language, practical examples, clear headings, and a short summary.\n\nTopic / Question: {input}",
      category: "General",
      configuration: {
        ...DEFAULT_CONFIG,
        structured_output: true,
        preferred_language: "English",
        preferred_format: "Structured Headings & Summary",
        optional_variables: ["input", "topic"],
      },
    },
    {
      name: "/summarize",
      description:
        "Summarize uploaded documents or conversation content into key points and conclusions.",
      instructions:
        "Create a structured summary containing key points, important facts, definitions, and conclusions. Use only available source information.\n\nFocus area: {input}",
      category: "Document Analysis",
      configuration: {
        ...DEFAULT_CONFIG,
        structured_output: true,
        preferred_format: "Bullet Summary",
        optional_variables: ["input", "document"],
      },
    },
    {
      name: "/compare",
      description:
        "Compare two or more concepts, technologies, documents, or approaches in a table.",
      instructions:
        "Create a detailed comparison using a table. Explain similarities, differences, advantages, disadvantages, and suitable use cases.\n\nItems to compare: {input}",
      category: "Research",
      configuration: {
        ...DEFAULT_CONFIG,
        structured_output: true,
        preferred_format: "Markdown Comparison Table",
        optional_variables: ["input", "technology1", "technology2"],
      },
    },
    {
      name: "/rag-test",
      description:
        "Generate detailed RAG evaluation questions with expected answers and hallucination checks.",
      instructions:
        "Generate detailed RAG evaluation questions with expected answers. Include cross-document retrieval, analytical reasoning, numerical questions, source verification, and hallucination detection tests.\n\nAdditional scope: {input}",
      category: "RAG",
      configuration: {
        ...DEFAULT_CONFIG,
        use_conversation_history: false,
        structured_output: true,
        preferred_format: "Numbered Test Suite",
        optional_variables: ["input", "documents"],
      },
    },
    {
      name: "/research",
      description:
        "Perform structured research separating verified source facts from assumptions.",
      instructions:
        "Analyze the requested topic thoroughly. Separate verified information from assumptions and provide sources wherever available.\n\nResearch objective: {input}",
      category: "Research",
      configuration: {
        ...DEFAULT_CONFIG,
        structured_output: true,
        preferred_format: "Research Brief",
        optional_variables: ["input", "topic"],
      },
    },
    {
      name: "/code-review",
      description:
        "Review programming code for bugs, security issues, performance, and best practices.",
      instructions:
        "Analyze the provided code for bugs, performance issues, security problems, readability, and best practices. Explain problems and provide corrected code where appropriate.\n\nCode / Context:\n{input}",
      category: "Programming",
      configuration: {
        ...DEFAULT_CONFIG,
        include_uploaded_docs: false,
        include_citations: false,
        structured_output: true,
        preferred_format: "Review Checklist + Corrected Code",
        required_variables: ["input"],
        optional_variables: [],
      },
    },
    {
      name: "/hinglish",
      description:
        "Generate clear, practical explanations in natural Hindi-English (Hinglish).",
      instructions:
        "Respond in natural Hindi-English mixed language. Keep explanations simple, practical, and understandable for an engineering student.\n\nQuestion: {input}",
      category: "Writing",
      configuration: {
        ...DEFAULT_CONFIG,
        preferred_language: "Hinglish (Hindi + English)",
        optional_variables: ["input", "topic"],
      },
    },
    {
      name: "/export-chat",
      description:
        "Open the Export Chat modal to export selected Q&A pairs as A4 PDF or editable DOCX.",
      instructions:
        "Allow the user to select conversation exchanges and export them as PDF or editable DOCX, including proper formatting and available generated images.",
      category: "General",
      configuration: {
        ...DEFAULT_CONFIG,
        include_uploaded_docs: false,
        use_conversation_history: false,
        preferred_format: "PDF / DOCX",
        optional_variables: [],
      },
      action_type: "export_chat",
    },
  ];

  return defs.map((d, idx) => ({
    id: `guest-builtin-${idx + 1}`,
    user_id: "guest",
    name: d.name,
    description: d.description,
    instructions: d.instructions,
    category: d.category,
    configuration: d.configuration,
    is_builtin: true,
    action_type: d.action_type ?? "prompt",
    created_at: now,
    updated_at: now,
    usage_count: 0,
    last_used_at: null,
    is_favorite: false,
  }));
}

function saveGuestCommands(list: SlashCommandItem[]): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(GUEST_COMMANDS_KEY, JSON.stringify(list));
  } catch {
    /* ignore storage errors */
  }
}

export function loadGuestCommands(): SlashCommandItem[] {
  if (typeof window === "undefined") return makeBuiltinDefaults();
  try {
    const raw = window.localStorage.getItem(GUEST_COMMANDS_KEY);
    if (raw) {
      const parsed = JSON.parse(raw);
      if (Array.isArray(parsed)) return parsed as SlashCommandItem[];
    }
    const alreadySeeded = window.localStorage.getItem(GUEST_SEEDED_KEY) === "1";
    if (alreadySeeded) return [];
    const defaults = makeBuiltinDefaults();
    saveGuestCommands(defaults);
    window.localStorage.setItem(GUEST_SEEDED_KEY, "1");
    return defaults;
  } catch {
    return makeBuiltinDefaults();
  }
}

export function computeUsageSummary(items: SlashCommandItem[]): CommandUsageSummary {
  const recent = [...items]
    .filter((c) => Boolean(c.last_used_at))
    .sort((a, b) => (b.last_used_at || "").localeCompare(a.last_used_at || ""))
    .slice(0, 6)
    .map((c) => c.id);
  const most = [...items]
    .filter((c) => c.usage_count > 0)
    .sort((a, b) => b.usage_count - a.usage_count)
    .slice(0, 6)
    .map((c) => c.id);
  return {
    total_commands: items.length,
    total_executions: items.reduce((sum, c) => sum + (c.usage_count || 0), 0),
    favorite_count: items.filter((c) => c.is_favorite).length,
    recently_used_ids: recent,
    most_used_ids: most,
  };
}

export function createGuestCommand(req: CreateCommandRequest): SlashCommandItem {
  const list = loadGuestCommands();
  const cleanName = req.name.trim().toLowerCase();
  const err = validateCommandName(cleanName);
  if (err) throw new Error(err);
  if (list.some((c) => c.name.toLowerCase() === cleanName)) {
    throw new Error(`A command named '${cleanName}' already exists.`);
  }
  const now = new Date().toISOString();
  const item: SlashCommandItem = {
    id: `guest-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
    user_id: "guest",
    name: cleanName,
    description: req.description.trim(),
    instructions: req.instructions.trim(),
    category: req.category,
    configuration: req.configuration,
    is_builtin: false,
    action_type: "prompt",
    created_at: now,
    updated_at: now,
    usage_count: 0,
    last_used_at: null,
    is_favorite: Boolean(req.is_favorite),
  };
  const next = [item, ...list];
  saveGuestCommands(next);
  return item;
}

export function updateGuestCommand(
  id: string,
  req: UpdateCommandRequest,
): SlashCommandItem {
  const list = loadGuestCommands();
  const idx = list.findIndex((c) => c.id === id);
  if (idx < 0) throw new Error("Command not found.");

  const nextName = req.name !== undefined ? req.name.trim().toLowerCase() : list[idx].name;
  if (req.name !== undefined) {
    const err = validateCommandName(nextName);
    if (err) throw new Error(err);
    if (list.some((c) => c.id !== id && c.name.toLowerCase() === nextName)) {
      throw new Error(`A command named '${nextName}' already exists.`);
    }
  }
  const updated: SlashCommandItem = {
    ...list[idx],
    name: nextName,
    description: req.description !== undefined ? req.description.trim() : list[idx].description,
    instructions: req.instructions !== undefined ? req.instructions.trim() : list[idx].instructions,
    category: req.category ?? list[idx].category,
    configuration: req.configuration ?? list[idx].configuration,
    is_favorite: req.is_favorite ?? list[idx].is_favorite,
    updated_at: new Date().toISOString(),
  };
  const next = [...list];
  next[idx] = updated;
  saveGuestCommands(next);
  return updated;
}

export function deleteGuestCommand(id: string): void {
  const list = loadGuestCommands().filter((c) => c.id !== id);
  saveGuestCommands(list);
}

export function duplicateGuestCommand(id: string, customName?: string): SlashCommandItem {
  const list = loadGuestCommands();
  const src = list.find((c) => c.id === id);
  if (!src) throw new Error("Command not found.");
  const taken = new Set(list.map((c) => c.name.toLowerCase()));
  let targetName = customName?.trim().toLowerCase() || `${src.name}-copy`;
  if (customName) {
    const err = validateCommandName(targetName);
    if (err) throw new Error(err);
    if (taken.has(targetName)) throw new Error(`Command '${targetName}' already exists.`);
  } else {
    let n = 1;
    while (taken.has(targetName)) {
      n += 1;
      targetName = `${src.name}-copy-${n}`;
    }
  }
  const now = new Date().toISOString();
  const copy: SlashCommandItem = {
    ...src,
    id: `guest-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
    name: targetName,
    is_builtin: false,
    is_favorite: false,
    usage_count: 0,
    last_used_at: null,
    created_at: now,
    updated_at: now,
  };
  saveGuestCommands([copy, ...list]);
  return copy;
}

export function recordGuestExecution(id: string): void {
  const list = loadGuestCommands();
  const idx = list.findIndex((c) => c.id === id);
  if (idx < 0) return;
  const now = new Date().toISOString();
  const next = [...list];
  next[idx] = {
    ...next[idx],
    usage_count: (next[idx].usage_count || 0) + 1,
    last_used_at: now,
  };
  saveGuestCommands(next);
}

export function getGuestCustomCommandsForCloudImport(): SlashCommandItem[] {
  return loadGuestCommands().filter((c) => !c.is_builtin || c.updated_at !== c.created_at);
}

export function importGuestCommands(
  rawEntries: Array<Record<string, unknown>>,
  strategy: "inspect" | "skip" | "replace" | "rename",
): ImportCommandsResponse {
  const existing = loadGuestCommands();
  const byName = new Map(existing.map((c) => [c.name.toLowerCase(), c]));
  const results: ImportCommandItemResult[] = [];
  const validEntries: Array<{
    name: string;
    description: string;
    instructions: string;
    category: CommandCategory;
    configuration: CommandConfiguration;
    is_favorite: boolean;
    action_type: "prompt" | "export_chat";
  }> = [];
  const conflicts: string[] = [];
  let invalidCount = 0;

  for (const raw of rawEntries) {
    const rawName = String(raw?.name ?? "(unnamed)").trim().toLowerCase();
    const nameErr = validateCommandName(rawName);
    const desc = String(raw?.description ?? "").trim();
    const instr = String(raw?.instructions ?? "").trim();
    if (nameErr || desc.length < 3 || instr.length < 5) {
      invalidCount += 1;
      results.push({
        name: rawName || "(invalid)",
        status: "invalid",
        reason: nameErr || "Description (min 3) and instructions (min 5) are required.",
      });
      continue;
    }
    const rawCat = String(raw?.category ?? "Custom").trim();
    const matchedCat =
      COMMAND_CATEGORIES.find((c) => c.toLowerCase() === rawCat.toLowerCase()) ??
      "Custom";
    const cfgRaw =
      raw?.configuration && typeof raw.configuration === "object"
        ? (raw.configuration as Partial<CommandConfiguration>)
        : {};
    const cfg: CommandConfiguration = {
      ...DEFAULT_CONFIG,
      ...cfgRaw,
      required_variables: Array.isArray(cfgRaw.required_variables)
        ? cfgRaw.required_variables.map(String)
        : [],
      optional_variables: Array.isArray(cfgRaw.optional_variables)
        ? cfgRaw.optional_variables.map(String)
        : ["input"],
    };
    if (byName.has(rawName)) {
      conflicts.push(rawName);
      if (strategy === "inspect") {
        results.push({
          name: rawName,
          status: "duplicate_conflict",
          reason: "Command already exists locally.",
        });
        continue;
      }
    }
    validEntries.push({
      name: rawName,
      description: desc.slice(0, 280),
      instructions: instr.slice(0, 8000),
      category: matchedCat,
      configuration: cfg,
      is_favorite: Boolean(raw?.is_favorite),
      action_type: raw?.action_type === "export_chat" ? "export_chat" : "prompt",
    });
  }

  if (strategy === "inspect" && conflicts.length > 0) {
    return {
      requires_confirmation: true,
      total_submitted: rawEntries.length,
      created_count: 0,
      replaced_count: 0,
      renamed_count: 0,
      skipped_count: 0,
      conflict_names: Array.from(new Set(conflicts)),
      invalid_count: invalidCount,
      results,
      commands: existing,
    };
  }

  let created = 0;
  let replaced = 0;
  let renamed = 0;
  let skipped = 0;
  const nextList = [...existing];
  const now = new Date().toISOString();

  for (const item of validEntries) {
    const cur = byName.get(item.name);
    if (cur) {
      if (strategy === "skip") {
        skipped += 1;
        results.push({ name: item.name, status: "skipped" });
        continue;
      }
      if (strategy === "replace") {
        const idx = nextList.findIndex((c) => c.id === cur.id);
        if (idx >= 0) {
          nextList[idx] = {
            ...nextList[idx],
            ...item,
            updated_at: now,
          };
          byName.set(item.name, nextList[idx]);
        }
        replaced += 1;
        results.push({ name: item.name, final_name: item.name, status: "replaced" });
        continue;
      }
      let n = 1;
      let candidate = `${item.name}-imported`;
      while (byName.has(candidate)) {
        n += 1;
        candidate = `${item.name}-imported-${n}`;
      }
      const added: SlashCommandItem = {
        ...item,
        name: candidate,
        id: `guest-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
        user_id: "guest",
        is_builtin: false,
        usage_count: 0,
        last_used_at: null,
        created_at: now,
        updated_at: now,
      };
      nextList.unshift(added);
      byName.set(candidate, added);
      renamed += 1;
      results.push({ name: item.name, final_name: candidate, status: "renamed" });
      continue;
    }

    const added: SlashCommandItem = {
      ...item,
      id: `guest-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
      user_id: "guest",
      is_builtin: false,
      usage_count: 0,
      last_used_at: null,
      created_at: now,
      updated_at: now,
    };
    nextList.unshift(added);
    byName.set(item.name, added);
    created += 1;
    results.push({ name: item.name, final_name: item.name, status: "created" });
  }

  saveGuestCommands(nextList);
  return {
    requires_confirmation: false,
    total_submitted: rawEntries.length,
    created_count: created,
    replaced_count: replaced,
    renamed_count: renamed,
    skipped_count: skipped,
    conflict_names: Array.from(new Set(conflicts)),
    invalid_count: invalidCount,
    results,
    commands: nextList,
  };
}
