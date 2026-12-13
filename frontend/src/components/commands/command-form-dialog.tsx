/**
 * CommandFormDialog Component
 *
 * Modal dialog for creating a new custom slash command or editing an existing one.
 * Validates command name (`/[a-z0-9-]+`), extracts dynamic `{variables}` in real time,
 * exposes optional RAG/language/format settings, and integrates `CommandPreview`.
 */

import * as React from "react";
import { createPortal } from "react-dom";
import { X, Save, Loader2, AlertCircle, Sparkles, Tag } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Badge } from "@/components/ui/badge";
import { CommandPreview } from "./command-preview";
import {
  extractTemplateVariables,
  validateCommandName,
} from "@/lib/command-parser";
import {
  COMMAND_CATEGORIES,
  type CommandCategory,
  type CommandConfiguration,
  type CommandPreviewRequest,
  type CommandPreviewResponse,
  type CreateCommandRequest,
  type SlashCommandItem,
  type UpdateCommandRequest,
} from "@/types";

export interface CommandFormDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  editingCommand?: SlashCommandItem | null;
  initialSuggestedName?: string;
  activeDocumentNames?: string[];
  onCreate: (req: CreateCommandRequest) => Promise<SlashCommandItem>;
  onUpdate: (id: string, req: UpdateCommandRequest) => Promise<SlashCommandItem>;
  onPreview: (req: CommandPreviewRequest) => Promise<CommandPreviewResponse>;
}

const DEFAULT_CONFIG: CommandConfiguration = {
  include_uploaded_docs: true,
  use_conversation_history: true,
  include_citations: true,
  enable_web_search: false,
  structured_output: true,
  preferred_language: "",
  preferred_format: "",
  required_variables: [],
  optional_variables: [],
};

export function CommandFormDialog({
  open,
  onOpenChange,
  editingCommand,
  initialSuggestedName = "",
  activeDocumentNames = [],
  onCreate,
  onUpdate,
  onPreview,
}: CommandFormDialogProps) {
  const isEditing = Boolean(editingCommand);

  const [name, setName] = React.useState("/");
  const [description, setDescription] = React.useState("");
  const [instructions, setInstructions] = React.useState("");
  const [category, setCategory] = React.useState<CommandCategory>("General");
  const [config, setConfig] = React.useState<CommandConfiguration>(DEFAULT_CONFIG);
  const [isFavorite, setIsFavorite] = React.useState(false);
  const [requiredVarsInput, setRequiredVarsInput] = React.useState("");
  const [showPreview, setShowPreview] = React.useState(false);
  const [saving, setSaving] = React.useState(false);
  const [errorMsg, setErrorMsg] = React.useState<string | null>(null);

  React.useEffect(() => {
    if (!open) return;
    setErrorMsg(null);
    setShowPreview(false);
    if (editingCommand) {
      setName(editingCommand.name);
      setDescription(editingCommand.description);
      setInstructions(editingCommand.instructions);
      setCategory(editingCommand.category);
      setConfig({
        ...DEFAULT_CONFIG,
        ...editingCommand.configuration,
        preferred_language: editingCommand.configuration.preferred_language ?? "",
        preferred_format: editingCommand.configuration.preferred_format ?? "",
      });
      setIsFavorite(editingCommand.is_favorite);
      setRequiredVarsInput(
        (editingCommand.configuration.required_variables ?? []).join(", "),
      );
    } else {
      const cleaned = initialSuggestedName.trim().toLowerCase().replace(/[^a-z0-9-]/g, "");
      setName(cleaned ? `/${cleaned}` : "/");
      setDescription("");
      setInstructions("");
      setCategory("Custom");
      setConfig(DEFAULT_CONFIG);
      setIsFavorite(false);
      setRequiredVarsInput("");
    }
  }, [open, editingCommand, initialSuggestedName]);

  const detectedVars = React.useMemo(
    () => extractTemplateVariables(instructions),
    [instructions],
  );

  const nameError = React.useMemo(() => {
    if (!name.trim() || name.trim() === "/") return null;
    return validateCommandName(name);
  }, [name]);

  if (!open || typeof document === "undefined") return null;

  const parseReqVars = (csv: string): string[] =>
    csv
      .split(",")
      .map((s) => s.trim())
      .filter((s) => /^[a-zA-Z0-9_]{1,32}$/.test(s));

  const normalizedConfig: CommandConfiguration = {
    ...config,
    preferred_language: config.preferred_language?.trim() || null,
    preferred_format: config.preferred_format?.trim() || null,
    required_variables: parseReqVars(requiredVarsInput),
    optional_variables: detectedVars.filter(
      (v) => !parseReqVars(requiredVarsInput).includes(v),
    ),
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const validationErr = validateCommandName(name);
    if (validationErr) {
      setErrorMsg(validationErr);
      return;
    }
    if (!description.trim()) {
      setErrorMsg("Please enter a short description for autocomplete.");
      return;
    }
    if (!instructions.trim()) {
      setErrorMsg("Please enter the reusable AI instructions / prompt.");
      return;
    }

    setSaving(true);
    setErrorMsg(null);
    try {
      const cleanName = name.trim().toLowerCase();
      if (editingCommand) {
        await onUpdate(editingCommand.id, {
          name: cleanName,
          description: description.trim(),
          instructions: instructions.trim(),
          category,
          configuration: normalizedConfig,
          is_favorite: isFavorite,
        });
      } else {
        await onCreate({
          name: cleanName,
          description: description.trim(),
          instructions: instructions.trim(),
          category,
          configuration: normalizedConfig,
          is_favorite: isFavorite,
        });
      }
      onOpenChange(false);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not save command.");
    } finally {
      setSaving(false);
    }
  };

  return createPortal(
    <div
      className="fixed inset-0 z-[110] flex items-center justify-center bg-black/50 p-4 overflow-y-auto"
      role="dialog"
      aria-modal="true"
      aria-labelledby="cmd-form-title"
    >
      <div className="my-6 w-full max-w-3xl rounded-2xl border border-[#D1D5DB] bg-white shadow-xl">
        <div className="flex items-center justify-between border-b border-[#E5E7EB] px-6 py-4">
          <div className="flex items-center gap-2.5">
            <Sparkles className="h-6 w-6 text-[#2563EB]" />
            <div>
              <h3
                id="cmd-form-title"
                className="text-[22px] font-bold text-[#111827]"
              >
                {isEditing ? `Edit ${editingCommand?.name}` : "Create Custom Slash Command"}
              </h3>
              <p className="text-[15px] text-[#374151]">
                Save reusable instructions executed through your active RAG &amp; LLM pipeline
              </p>
            </div>
          </div>
          <Button
            type="button"
            variant="ghost"
            size="icon"
            onClick={() => onOpenChange(false)}
            aria-label="Close command form"
          >
            <X className="h-5 w-5" />
          </Button>
        </div>

        <form onSubmit={(e) => void handleSubmit(e)} className="p-6 space-y-5 max-h-[80vh] overflow-y-auto">
          {errorMsg && (
            <div className="flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-[15px] text-red-700">
              <AlertCircle className="h-5 w-5 shrink-0 mt-0.5" />
              <span>{errorMsg}</span>
            </div>
          )}

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div className="space-y-1.5">
              <label className="block text-[16px] font-semibold text-[#111827]">
                Command Name *
              </label>
              <Input
                value={name}
                onChange={(e) => {
                  const val = e.target.value;
                  setName(val.startsWith("/") ? val.toLowerCase() : `/${val.toLowerCase()}`);
                }}
                placeholder="/study-notes"
                className="bg-white font-mono text-[16px] h-11"
                required
              />
              {nameError ? (
                <p className="text-[13px] text-red-600">{nameError}</p>
              ) : (
                <p className="text-[13px] text-[#6B7280]">
                  Lowercase letters, numbers, and hyphens only (no spaces).
                </p>
              )}
            </div>

            <div className="space-y-1.5">
              <label className="block text-[16px] font-semibold text-[#111827]">
                Category
              </label>
              <select
                value={category}
                onChange={(e) => setCategory(e.target.value as CommandCategory)}
                className="w-full h-11 rounded-md border border-[#D1D5DB] bg-white px-3 text-[16px] text-[#111827] focus:outline-none focus:ring-2 focus:ring-[#2563EB]"
              >
                {COMMAND_CATEGORIES.map((cat) => (
                  <option key={cat} value={cat}>
                    {cat}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="space-y-1.5">
            <label className="block text-[16px] font-semibold text-[#111827]">
              Short Description *
            </label>
            <Input
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Explain any topic in simple language with practical examples."
              className="bg-white text-[16px] h-11"
              maxLength={240}
              required
            />
          </div>

          <div className="space-y-1.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <label className="block text-[16px] font-semibold text-[#111827]">
                Reusable AI Instructions / Prompt *
              </label>
              {detectedVars.length > 0 && (
                <div className="flex flex-wrap items-center gap-1">
                  <Tag className="h-3.5 w-3.5 text-[#2563EB]" />
                  <span className="text-[13px] text-[#374151]">Variables:</span>
                  {detectedVars.map((v) => (
                    <Badge
                      key={v}
                      variant="secondary"
                      className="bg-[#EFF6FF] text-[#1D4ED8] border border-blue-200 font-mono text-[12px]"
                    >
                      {`{${v}}`}
                    </Badge>
                  ))}
                </div>
              )}
            </div>
            <Textarea
              rows={5}
              value={instructions}
              onChange={(e) => setInstructions(e.target.value)}
              placeholder="Example: You are an AI/ML tutor. Explain {topic} in simple Hinglish for an engineering student with real examples and concise terminology."
              className="bg-white text-[16px] leading-relaxed"
              required
            />
            <p className="text-[13px] text-[#6B7280]">
              Optional dynamic placeholders supported: <code className="font-mono">{`{topic}`}</code>,{" "}
              <code className="font-mono">{`{input}`}</code>, <code className="font-mono">{`{question}`}</code>,{" "}
              <code className="font-mono">{`{code}`}</code>, or any custom <code className="font-mono">{`{variable}`}</code>.
            </p>
          </div>

          <div className="rounded-xl border border-[#E5E7EB] bg-[#F9FAFB] p-4 space-y-4">
            <h4 className="text-[16px] font-semibold text-[#111827]">
              Execution Configuration (Optional)
            </h4>

            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3 text-[15px] text-[#111827]">
              <label className="flex items-center gap-2.5 cursor-pointer">
                <input
                  type="checkbox"
                  checked={config.include_uploaded_docs}
                  onChange={(e) =>
                    setConfig((c) => ({ ...c, include_uploaded_docs: e.target.checked }))
                  }
                  className="h-4 w-4 accent-[#2563EB]"
                />
                Include uploaded docs (RAG)
              </label>

              <label className="flex items-center gap-2.5 cursor-pointer">
                <input
                  type="checkbox"
                  checked={config.use_conversation_history}
                  onChange={(e) =>
                    setConfig((c) => ({ ...c, use_conversation_history: e.target.checked }))
                  }
                  className="h-4 w-4 accent-[#2563EB]"
                />
                Use conversation history
              </label>

              <label className="flex items-center gap-2.5 cursor-pointer">
                <input
                  type="checkbox"
                  checked={config.include_citations}
                  onChange={(e) =>
                    setConfig((c) => ({ ...c, include_citations: e.target.checked }))
                  }
                  className="h-4 w-4 accent-[#2563EB]"
                />
                Include citations
              </label>

              <label className="flex items-center gap-2.5 cursor-pointer">
                <input
                  type="checkbox"
                  checked={config.structured_output}
                  onChange={(e) =>
                    setConfig((c) => ({ ...c, structured_output: e.target.checked }))
                  }
                  className="h-4 w-4 accent-[#2563EB]"
                />
                Structured output
              </label>

              <label className="flex items-center gap-2.5 cursor-pointer">
                <input
                  type="checkbox"
                  checked={config.enable_web_search}
                  onChange={(e) =>
                    setConfig((c) => ({ ...c, enable_web_search: e.target.checked }))
                  }
                  className="h-4 w-4 accent-[#2563EB]"
                />
                Enable web search hint
              </label>

              <label className="flex items-center gap-2.5 cursor-pointer">
                <input
                  type="checkbox"
                  checked={isFavorite}
                  onChange={(e) => setIsFavorite(e.target.checked)}
                  className="h-4 w-4 accent-[#2563EB]"
                />
                Pin as favorite
              </label>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
              <div className="space-y-1">
                <label className="block text-[14px] font-medium text-[#374151]">
                  Preferred Language
                </label>
                <Input
                  value={config.preferred_language ?? ""}
                  onChange={(e) =>
                    setConfig((c) => ({ ...c, preferred_language: e.target.value }))
                  }
                  placeholder="e.g. English, Hinglish"
                  className="bg-white text-[15px]"
                />
              </div>

              <div className="space-y-1">
                <label className="block text-[14px] font-medium text-[#374151]">
                  Preferred Format
                </label>
                <Input
                  value={config.preferred_format ?? ""}
                  onChange={(e) =>
                    setConfig((c) => ({ ...c, preferred_format: e.target.value }))
                  }
                  placeholder="e.g. Markdown table, bullets"
                  className="bg-white text-[15px]"
                />
              </div>

              <div className="space-y-1">
                <label className="block text-[14px] font-medium text-[#374151]">
                  Required Variables (comma-separated)
                </label>
                <Input
                  value={requiredVarsInput}
                  onChange={(e) => setRequiredVarsInput(e.target.value)}
                  placeholder="e.g. topic, audience"
                  className="bg-white text-[15px] font-mono"
                />
              </div>
            </div>
          </div>

          <div>
            <Button
              type="button"
              variant="outline"
              onClick={() => setShowPreview((p) => !p)}
              className="text-[15px] border-[#D1D5DB]"
            >
              {showPreview ? "Hide Prompt Preview" : "Show Prompt Preview"}
            </Button>
          </div>

          {showPreview && (
            <CommandPreview
              name={name}
              description={description}
              instructions={instructions}
              category={category}
              configuration={normalizedConfig}
              activeDocumentNames={activeDocumentNames}
              onPreview={onPreview}
            />
          )}

          <div className="flex items-center justify-end gap-3 border-t border-[#E5E7EB] pt-4">
            <Button
              type="button"
              variant="outline"
              onClick={() => onOpenChange(false)}
              className="text-[16px]"
            >
              Cancel
            </Button>
            <Button
              type="submit"
              disabled={saving || Boolean(nameError)}
              className="bg-[#2563EB] hover:bg-[#1D4ED8] text-white text-[16px]"
            >
              {saving ? (
                <Loader2 className="h-4 w-4 animate-spin mr-1.5" />
              ) : (
                <Save className="h-4 w-4 mr-1.5" />
              )}
              {isEditing ? "Save Changes" : "Save Command"}
            </Button>
          </div>
        </form>
      </div>
    </div>,
    document.body,
  );
}
