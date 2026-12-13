/**
 * Client-side Slash Command Detector, Validation & Variable Inspector.
 *
 * Ensures `/` only opens suggestions when typing a slash command token
 * (never inside URLs like https://..., file paths foo/bar, math 1/2, or normal text).
 */

import type { SlashCommandItem } from "@/types";

export const COMMAND_NAME_REGEX = /^\/[a-z0-9]+(?:-[a-z0-9]+)*$/;
export const RESERVED_SHORTCUT_NAMES = new Set(["/new", "/manage"]);
const RUNTIME_SUPPLIED_VARS = new Set([
  "context",
  "chat_history",
  "documents",
]);

export function validateCommandName(
  raw: string,
  { allowReserved = false }: { allowReserved?: boolean } = {},
): string | null {
  const trimmed = raw.trim().toLowerCase();
  if (!trimmed.startsWith("/")) {
    return "Command name must start with '/'.";
  }
  if (/\s/.test(trimmed)) {
    return "Command name cannot contain spaces.";
  }
  if (trimmed.length < 2 || trimmed.length > 48) {
    return "Command name must be between 2 and 48 characters.";
  }
  if (!COMMAND_NAME_REGEX.test(trimmed)) {
    return "Use only lowercase letters, numbers, and hyphens after '/' (e.g. '/code-review').";
  }
  if (!allowReserved && RESERVED_SHORTCUT_NAMES.has(trimmed)) {
    return `'${trimmed}' is reserved as a built-in workspace action.`;
  }
  return null;
}

/**
 * Inspect text up to caret position to decide if slash-command autocomplete should be open.
 * Returns the lowercase prefix (without leading `/`) or `null` when autocomplete stays closed.
 */
export function detectAutocompleteQuery(
  fullValue: string,
  caretIndex: number,
): string | null {
  const beforeCaret = fullValue.slice(0, caretIndex);
  // Ignore URLs, code fences, or mid-sentence text: command must start at line start (leading whitespace allowed).
  if (beforeCaret.includes("```")) return null;
  const match = /^\s*\/([a-z0-9-]*)$/i.exec(beforeCaret);
  if (!match) return null;
  // Also ensure the text after caret isn't part of a URL or path like /usr/bin
  const afterCaret = fullValue.slice(caretIndex);
  if (afterCaret.startsWith("/")) return null;
  return match[1].toLowerCase();
}

/**
 * Parse a submitted message for a leading `/command` token and remaining user text.
 */
export function parseSubmittedSlashCommand(
  rawMessage: string,
): { commandName: string; argsText: string } | null {
  const trimmed = rawMessage.trim();
  if (!trimmed.startsWith("/") || trimmed.startsWith("//")) return null;
  const m = /^(\/[a-z0-9]+(?:-[a-z0-9]+)*)(?:\s+([\s\S]*))?$/i.exec(trimmed);
  if (!m) return null;
  return {
    commandName: m[1].toLowerCase(),
    argsText: (m[2] || "").trim(),
  };
}

/**
 * Extract `{variable}` names from command instructions (ignoring code blocks).
 */
export function extractTemplateVariables(instructions: string): string[] {
  const clean = instructions.replace(/```[\s\S]*?```/g, "");
  const seen = new Set<string>();
  const out: string[] = [];
  const re = /\{([a-zA-Z0-9_]{1,32})\}/g;
  let m: RegExpExecArray | null;
  while ((m = re.exec(clean)) !== null) {
    const v = m[1];
    if (!seen.has(v.toLowerCase())) {
      seen.add(v.toLowerCase());
      out.push(v);
    }
  }
  return out;
}

/**
 * Identify required variables that were NOT satisfied by inline `argsText`.
 */
export function findMissingRequiredVariables(
  command: SlashCommandItem,
  argsText: string,
): string[] {
  const reqVars = command.configuration.required_variables ?? [];
  if (reqVars.length === 0) return [];
  const hasInline = argsText.trim().length > 0;
  const customVars = reqVars.filter(
    (v) => !RUNTIME_SUPPLIED_VARS.has(v.toLowerCase()),
  );
  if (!hasInline) {
    return customVars;
  }
  if (customVars.length === 1) {
    return [];
  }
  if (customVars.length === 2) {
    const parts = argsText.split(/\s+(?:vs\.?|versus|and|&|,)\s+/i);
    if (parts.length >= 2 && parts[0].trim() && parts[1].trim()) {
      return [];
    }
    return customVars;
  }
  return customVars.filter(
    (v) => !["input", "question", "topic", "document"].includes(v.toLowerCase()),
  );
}

/**
 * Filter loaded commands locally (instant typing, zero DB requests per keystroke).
 */
export function filterCommandsLocally(
  commands: SlashCommandItem[],
  queryWithoutSlash: string,
): SlashCommandItem[] {
  const q = queryWithoutSlash.trim().toLowerCase();
  const base = [...commands].sort((a, b) => {
    if (a.is_favorite !== b.is_favorite) return a.is_favorite ? -1 : 1;
    if (a.usage_count !== b.usage_count) return b.usage_count - a.usage_count;
    return a.name.localeCompare(b.name);
  });
  if (!q) return base;

  // Prefer prefix matches on command name first, then substring matches on name/description
  const prefixMatches: SlashCommandItem[] = [];
  const subMatches: SlashCommandItem[] = [];
  for (const cmd of base) {
    const nameClean = cmd.name.slice(1).toLowerCase();
    if (nameClean.startsWith(q)) {
      prefixMatches.push(cmd);
    } else if (
      nameClean.includes(q) ||
      cmd.description.toLowerCase().includes(q) ||
      cmd.category.toLowerCase().includes(q)
    ) {
      subMatches.push(cmd);
    }
  }
  return [...prefixMatches, ...subMatches];
}

export interface AutocompleteOption {
  kind: "command" | "new" | "manage";
  id: string;
  label: string;
  description: string;
  category?: string;
  isFavorite?: boolean;
  isRecent?: boolean;
  command?: SlashCommandItem;
}

export function buildAutocompleteOptions(
  query: string,
  filteredCommands: SlashCommandItem[],
  recentCommands: SlashCommandItem[],
): AutocompleteOption[] {
  const q = query.trim().toLowerCase();
  const options: AutocompleteOption[] = [];
  const recentIds = new Set(recentCommands.map((r) => r.id));

  if (!q && recentCommands.length > 0) {
    for (const cmd of recentCommands.slice(0, 3)) {
      options.push({
        kind: "command",
        id: `recent-${cmd.id}`,
        label: cmd.name,
        description: cmd.description,
        category: cmd.category,
        isFavorite: cmd.is_favorite,
        isRecent: true,
        command: cmd,
      });
    }
  }

  for (const cmd of filteredCommands) {
    if (!q && recentIds.has(cmd.id)) continue;
    options.push({
      kind: "command",
      id: `cmd-${cmd.id}`,
      label: cmd.name,
      description: cmd.description,
      category: cmd.category,
      isFavorite: cmd.is_favorite,
      isRecent: false,
      command: cmd,
    });
  }

  if (!q || "new".startsWith(q)) {
    options.push({
      kind: "new",
      id: "builtin-new",
      label: "/new",
      description: "Create a new custom slash command",
      category: "Action",
    });
  }

  if (!q || "manage".startsWith(q)) {
    options.push({
      kind: "manage",
      id: "builtin-manage",
      label: "Manage Commands",
      description: "Edit, duplicate, import, or delete saved commands",
      category: "Settings",
    });
  }

  return options;
}
