/**
 * ChatInput Component
 *
 * Chat input area with:
 * - Auto-resizing textarea
 * - Send button with keyboard shortcut
 * - Disabled state when no PDF loaded
 *
 * Usage:
 * <ChatInput
 *   onSend={handleSend}
 *   disabled={!pdfLoaded}
 *   isLoading={false}
 * />
 *
 * Enter submits; Shift+Enter inserts newline — common chat UX pattern.
 */

import * as React from "react";
import { Send, Sparkles, GitCompare, Terminal } from "lucide-react";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { SlashCommandAutocomplete } from "@/components/commands";
import {
  buildAutocompleteOptions,
  detectAutocompleteQuery,
  filterCommandsLocally,
  type AutocompleteOption,
} from "@/lib/command-parser";
import type { SlashCommandItem } from "@/types";

export interface ChatInputProps {
  /** Callback when message is sent */
  onSend: (message: string) => void;
  /** Optional callback to run both pipelines side-by-side */
  onCompare?: (message: string) => void;
  /** Whether input is disabled */
  disabled?: boolean;
  /** Whether a message is being processed */
  isLoading?: boolean;
  /** Placeholder text */
  placeholder?: string;
  /** Loaded slash commands (Cloud + Built-ins or Guest + Built-ins) */
  commands?: SlashCommandItem[];
  /** Recently executed commands for priority grouping */
  recentCommands?: SlashCommandItem[];
  /** Optional externally injected draft command string (from CommandManager "Use") */
  injectedDraft?: { text: string; seq: number } | null;
  /** Open Create Command modal */
  onOpenCreateCommand?: (suggestedName?: string) => void;
  /** Open Manage Commands modal */
  onOpenManageCommands?: () => void;
}

export function ChatInput({
  onSend,
  onCompare,
  disabled = false,
  isLoading = false,
  placeholder = "Ask a question about your documents, or type / for slash commands...",
  commands = [],
  recentCommands = [],
  injectedDraft = null,
  onOpenCreateCommand,
  onOpenManageCommands,
}: ChatInputProps) {
  const [message, setMessage] = React.useState("");
  const [caretPos, setCaretPos] = React.useState(0);
  const [autocompleteDismissed, setAutocompleteDismissed] = React.useState(false);
  const [highlightedIndex, setHighlightedIndex] = React.useState(0);
  const textareaRef = React.useRef<HTMLTextAreaElement>(null);

  React.useEffect(() => {
    if (!injectedDraft) return;
    setMessage(injectedDraft.text);
    setCaretPos(injectedDraft.text.length);
    setAutocompleteDismissed(true);
    requestAnimationFrame(() => {
      const el = textareaRef.current;
      if (el) {
        el.focus();
        el.setSelectionRange(injectedDraft.text.length, injectedDraft.text.length);
      }
    });
  }, [injectedDraft]);

  const autocompleteQuery = React.useMemo(() => {
    if (autocompleteDismissed || disabled || isLoading) return null;
    return detectAutocompleteQuery(message, caretPos);
  }, [autocompleteDismissed, disabled, isLoading, message, caretPos]);

  const filteredCommands = React.useMemo(() => {
    if (autocompleteQuery === null) return [];
    return filterCommandsLocally(commands, autocompleteQuery);
  }, [commands, autocompleteQuery]);

  const autocompleteOptions = React.useMemo(() => {
    if (autocompleteQuery === null) return [];
    return buildAutocompleteOptions(
      autocompleteQuery,
      filteredCommands,
      recentCommands,
    );
  }, [autocompleteQuery, filteredCommands, recentCommands]);

  const isAutocompleteOpen = autocompleteQuery !== null;

  React.useEffect(() => {
    setHighlightedIndex(0);
  }, [autocompleteQuery]);

  const selectAutocompleteOption = React.useCallback(
    (option: AutocompleteOption) => {
      if (option.kind === "new") {
        setMessage("");
        setCaretPos(0);
        setAutocompleteDismissed(true);
        onOpenCreateCommand?.("");
        return;
      }
      if (option.kind === "manage") {
        setMessage("");
        setCaretPos(0);
        setAutocompleteDismissed(true);
        onOpenManageCommands?.();
        return;
      }
      const nextText = `${option.label} `;
      setMessage(nextText);
      setCaretPos(nextText.length);
      setAutocompleteDismissed(false);
      requestAnimationFrame(() => {
        const el = textareaRef.current;
        if (el) {
          el.focus();
          el.setSelectionRange(nextText.length, nextText.length);
        }
      });
    },
    [onOpenCreateCommand, onOpenManageCommands],
  );

  // Handle send action
  const handleSend = () => {
    const trimmedMessage = message.trim();
    if (!trimmedMessage || disabled || isLoading) return;

    onSend(trimmedMessage);
    setMessage("");
    setCaretPos(0);
    setAutocompleteDismissed(false);

    // Reset textarea height
    if (textareaRef.current) {
      textareaRef.current.style.height = "auto";
    }
  };

  const handleCompare = () => {
    const trimmedMessage = message.trim();
    if (!trimmedMessage || disabled || isLoading || !onCompare) return;

    onCompare(trimmedMessage);
    setMessage("");
    setCaretPos(0);
    setAutocompleteDismissed(false);
    if (textareaRef.current) {
      textareaRef.current.style.height = "auto";
    }
  };

  // Handle keyboard shortcuts + slash autocomplete navigation
  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (isAutocompleteOpen) {
      if (e.key === "ArrowDown" && autocompleteOptions.length > 0) {
        e.preventDefault();
        setHighlightedIndex((i) => (i + 1) % autocompleteOptions.length);
        return;
      }
      if (e.key === "ArrowUp" && autocompleteOptions.length > 0) {
        e.preventDefault();
        setHighlightedIndex(
          (i) => (i - 1 + autocompleteOptions.length) % autocompleteOptions.length,
        );
        return;
      }
      if (e.key === "Escape") {
        e.preventDefault();
        setAutocompleteDismissed(true);
        return;
      }
      if (e.key === "Tab" && autocompleteOptions.length > 0) {
        e.preventDefault();
        const chosen = autocompleteOptions[highlightedIndex] ?? autocompleteOptions[0];
        if (chosen) selectAutocompleteOption(chosen);
        return;
      }
      if (e.key === "Enter" && !e.shiftKey && autocompleteOptions.length > 0) {
        e.preventDefault();
        const chosen = autocompleteOptions[highlightedIndex] ?? autocompleteOptions[0];
        if (chosen) selectAutocompleteOption(chosen);
        return;
      }
    }

    // Send on Enter (without Shift)
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  };

  const canSend = message.trim().length > 0 && !disabled && !isLoading;
  // Keep send-button enable logic derived in one place to avoid UI drift.

  return (
    <div className="relative w-full min-w-0">
      <SlashCommandAutocomplete
        open={isAutocompleteOpen}
        query={autocompleteQuery ?? ""}
        filteredCommands={filteredCommands}
        recentCommands={recentCommands}
        highlightedIndex={highlightedIndex}
        onHighlightIndexChange={setHighlightedIndex}
        onSelectOption={selectAutocompleteOption}
        onCreateFromQuery={(suggested) => {
          setMessage("");
          setCaretPos(0);
          setAutocompleteDismissed(true);
          onOpenCreateCommand?.(suggested);
        }}
      />

      {/* Input container */}
      <div
        className={cn(
          "relative flex w-full min-w-0 items-end gap-3 p-3.5 rounded-2xl",
          "bg-white border-2 border-[#D1D5DB] shadow-xs",
          "transition-colors duration-200",
          "focus-within:border-[#2563EB] focus-within:ring-2 focus-within:ring-[#2563EB]/20",
        )}
      >
        {/* Textarea */}
        <Textarea
          ref={textareaRef}
          value={message}
          onChange={(e) => {
            setMessage(e.target.value);
            setCaretPos(e.target.selectionStart ?? e.target.value.length);
            setAutocompleteDismissed(false);
          }}
          onClick={(e) => {
            setCaretPos(e.currentTarget.selectionStart ?? e.currentTarget.value.length);
          }}
          onKeyUp={(e) => {
            setCaretPos(e.currentTarget.selectionStart ?? e.currentTarget.value.length);
          }}
          onKeyDown={handleKeyDown}
          placeholder={disabled ? "Upload a document or type / for commands..." : placeholder}
          disabled={disabled || isLoading}
          autoResize
          wrapperClassName="min-w-0 flex-1 self-stretch"
          className={cn(
            "w-full min-h-[64px] max-h-[220px] resize-none py-3 px-2",
            "bg-transparent border-transparent outline-none ring-0 shadow-none",
            "focus:border-transparent focus:outline-none focus:ring-0 focus:shadow-none",
            "focus-visible:border-transparent focus-visible:outline-none focus-visible:ring-0",
            "text-xl text-[#111827] placeholder:text-[#6B7280]",
          )}
          rows={2}
        />

        {/* Compare both button (Teacher Demo) */}
        {onCompare && (
          <div className="shrink-0 self-end">
            <Button
              type="button"
              onClick={handleCompare}
              disabled={!canSend}
              variant="outline"
              size="default"
              className={cn(
                "h-14 rounded-xl border-[#D1D5DB] bg-[#F8FAFC] px-5 text-lg font-semibold text-[#111827] hover:bg-blue-50 hover:border-[#2563EB] hover:text-[#2563EB]",
                !canSend && "opacity-50",
              )}
              title="Run Existing RAG and Intelligent RAG side-by-side on this question"
              icon={<GitCompare className="h-5 w-5" />}
            >
              <span className="hidden sm:inline">Compare</span>
            </Button>
          </div>
        )}

        {/* Send button */}
        <div className="shrink-0 self-end">
          <Button
            onClick={handleSend}
            disabled={!canSend}
            size="lg"
            className={cn(
              "shrink-0 h-14 px-6 rounded-xl text-lg font-semibold transition-colors",
              canSend
                ? "bg-[#2563EB] hover:bg-[#1D4ED8] text-white shadow-sm"
                : "bg-gray-200 text-gray-500 border border-[#D1D5DB]",
            )}
          >
            {isLoading ? (
              <Sparkles className="w-5 h-5 animate-spin mr-2" />
            ) : (
              <Send className="w-5 h-5 mr-2" />
            )}
            <span>{isLoading ? "Sending" : "Send"}</span>
          </Button>
        </div>
      </div>

      {/* Keyboard hint + Slash command hint */}
      <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 px-1">
        <p className="text-base text-[#4B5563]">
          Type{" "}
          <kbd className="px-2 py-0.5 rounded border border-[#D1D5DB] bg-[#EFF6FF] text-sm font-mono font-bold text-[#2563EB]">
            /
          </kbd>{" "}
          for commands ·{" "}
          <kbd className="px-2 py-0.5 rounded border border-[#D1D5DB] bg-gray-100 text-sm font-semibold text-[#111827]">
            Enter
          </kbd>{" "}
          to send ·{" "}
          <kbd className="px-2 py-0.5 rounded border border-[#D1D5DB] bg-gray-100 text-sm font-semibold text-[#111827]">
            Shift + Enter
          </kbd>{" "}
          new line
        </p>
        {onOpenManageCommands && (
          <button
            type="button"
            onClick={onOpenManageCommands}
            className="inline-flex items-center gap-1.5 text-sm font-semibold text-[#2563EB] hover:text-[#1D4ED8]"
          >
            <Terminal className="w-4 h-4" />
            Manage Commands ({commands.length})
          </button>
        )}
      </div>
    </div>
  );
}
