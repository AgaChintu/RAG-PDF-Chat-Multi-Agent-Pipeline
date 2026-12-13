/**
 * SlashCommandAutocomplete Component
 *
 * Floating instant autocomplete dropdown triggered when typing `/` in ChatInput.
 * Supports keyboard navigation (ArrowUp/ArrowDown/Enter/Tab/Escape),
 * Recently Used highlights, Favorite stars, category tags, `/new` and Manage Commands.
 */

import * as React from "react";
import { Plus, Settings2, Star, Clock, Sparkles } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import {
  buildAutocompleteOptions,
  type AutocompleteOption,
} from "@/lib/command-parser";
import type { SlashCommandItem } from "@/types";

export interface SlashCommandAutocompleteProps {
  open: boolean;
  query: string;
  filteredCommands: SlashCommandItem[];
  recentCommands: SlashCommandItem[];
  highlightedIndex: number;
  onHighlightIndexChange: (idx: number) => void;
  onSelectOption: (option: AutocompleteOption) => void;
  onCreateFromQuery: (suggestedName: string) => void;
}

export function SlashCommandAutocomplete({
  open,
  query,
  filteredCommands,
  recentCommands,
  highlightedIndex,
  onHighlightIndexChange,
  onSelectOption,
  onCreateFromQuery,
}: SlashCommandAutocompleteProps) {
  const itemRefs = React.useRef<Array<HTMLButtonElement | null>>([]);

  const options = React.useMemo(
    () => buildAutocompleteOptions(query, filteredCommands, recentCommands),
    [query, filteredCommands, recentCommands],
  );

  React.useEffect(() => {
    const el = itemRefs.current[highlightedIndex];
    if (el) {
      el.scrollIntoView({ block: "nearest" });
    }
  }, [highlightedIndex, open]);

  if (!open) return null;

  const recentOptions = options.filter((o) => o.kind === "command" && o.isRecent);
  const commandOptions = options.filter((o) => o.kind === "command" && !o.isRecent);
  const actionOptions = options.filter((o) => o.kind !== "command");

  let flatIdx = -1;

  const renderButton = (opt: AutocompleteOption) => {
    flatIdx += 1;
    const myIdx = flatIdx;
    const active = myIdx === highlightedIndex;

    return (
      <button
        key={opt.id}
        ref={(el) => {
          itemRefs.current[myIdx] = el;
        }}
        type="button"
        role="option"
        aria-selected={active}
        onMouseEnter={() => onHighlightIndexChange(myIdx)}
        onMouseDown={(e) => {
          e.preventDefault();
          onSelectOption(opt);
        }}
        className={`w-full flex items-center justify-between gap-3 px-4 py-2.5 text-left transition-colors ${
          active
            ? "bg-[#EFF6FF] text-[#111827]"
            : "bg-white text-[#111827] hover:bg-[#F9FAFB]"
        }`}
      >
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            {opt.kind === "new" ? (
              <Plus className="h-4 w-4 text-[#2563EB] shrink-0" />
            ) : opt.kind === "manage" ? (
              <Settings2 className="h-4 w-4 text-[#374151] shrink-0" />
            ) : opt.isRecent ? (
              <Clock className="h-4 w-4 text-[#6B7280] shrink-0" />
            ) : (
              <Sparkles className="h-4 w-4 text-[#2563EB] shrink-0" />
            )}
            <span className="font-mono text-[16px] font-bold text-[#2563EB]">
              {opt.label}
            </span>
            {opt.isFavorite && (
              <Star className="h-3.5 w-3.5 fill-amber-400 text-amber-500 shrink-0" />
            )}
          </div>
          <p className="text-[14px] text-[#374151] truncate pl-6">
            {opt.description}
          </p>
        </div>
        {opt.category && (
          <Badge
            variant="secondary"
            className="shrink-0 bg-[#F3F4F6] text-[#374151] border border-[#E5E7EB] text-[12px]"
          >
            {opt.category}
          </Badge>
        )}
      </button>
    );
  };

  return (
    <div
      role="listbox"
      aria-label="Slash command suggestions"
      className="absolute bottom-full left-0 right-0 z-50 mb-2 overflow-hidden rounded-xl border border-[#D1D5DB] bg-white shadow-xl"
    >
      <div className="max-h-80 overflow-y-auto divide-y divide-[#F3F4F6]">
        {recentOptions.length > 0 && (
          <div>
            <div className="bg-[#F9FAFB] px-4 py-1.5 text-[12px] font-bold uppercase tracking-wider text-[#6B7280]">
              Recently Used
            </div>
            {recentOptions.map((o) => renderButton(o))}
          </div>
        )}

        {commandOptions.length > 0 && (
          <div>
            <div className="bg-[#F9FAFB] px-4 py-1.5 text-[12px] font-bold uppercase tracking-wider text-[#6B7280]">
              Commands
            </div>
            {commandOptions.map((o) => renderButton(o))}
          </div>
        )}

        {recentOptions.length === 0 && commandOptions.length === 0 && (
          <div className="px-4 py-4 text-center space-y-2 bg-white">
            <p className="text-[15px] font-medium text-[#374151]">
              No saved commands matching <code className="font-mono font-semibold text-[#111827]">/{query}</code>
            </p>
            <button
              type="button"
              onMouseDown={(e) => {
                e.preventDefault();
                onCreateFromQuery(query);
              }}
              className="inline-flex items-center gap-1.5 rounded-lg bg-[#2563EB] px-3 py-1.5 text-[14px] font-semibold text-white hover:bg-[#1D4ED8]"
            >
              <Plus className="h-4 w-4" />
              Create /{query || "new-command"}
            </button>
          </div>
        )}

        {actionOptions.length > 0 && (
          <div>
            <div className="bg-[#F9FAFB] px-4 py-1.5 text-[12px] font-bold uppercase tracking-wider text-[#6B7280]">
              Actions
            </div>
            {actionOptions.map((o) => renderButton(o))}
          </div>
        )}
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[#E5E7EB] bg-[#F9FAFB] px-4 py-2 text-[13px] text-[#6B7280]">
        <span>↑↓ Navigate · Enter/Tab Select · Esc Dismiss</span>
        <span>Type args after selecting command</span>
      </div>
    </div>
  );
}
