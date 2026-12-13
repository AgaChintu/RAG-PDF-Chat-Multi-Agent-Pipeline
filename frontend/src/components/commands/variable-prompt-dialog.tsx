/**
 * VariablePromptDialog Component
 *
 * Collects missing required `{variable}` values before executing a custom slash command.
 */

import * as React from "react";
import { createPortal } from "react-dom";
import { X, Play, Tag } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import type { SlashCommandItem } from "@/types";

export interface VariablePromptDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  command: SlashCommandItem | null;
  missingVariables: string[];
  initialQuestionText: string;
  onSubmitVariables: (variables: Record<string, string>) => void;
}

export function VariablePromptDialog({
  open,
  onOpenChange,
  command,
  missingVariables,
  initialQuestionText,
  onSubmitVariables,
}: VariablePromptDialogProps) {
  const [values, setValues] = React.useState<Record<string, string>>({});

  React.useEffect(() => {
    if (!open) return;
    const init: Record<string, string> = {};
    missingVariables.forEach((v, idx) => {
      init[v] = idx === 0 && initialQuestionText.trim() ? initialQuestionText.trim() : "";
    });
    setValues(init);
  }, [open, missingVariables, initialQuestionText]);

  if (!open || !command || typeof document === "undefined") return null;

  const allFilled = missingVariables.every(
    (v) => (values[v] ?? "").trim().length > 0,
  );

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!allFilled) return;
    onSubmitVariables(values);
    onOpenChange(false);
  };

  return createPortal(
    <div
      className="fixed inset-0 z-[110] flex items-center justify-center bg-black/50 p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="var-prompt-title"
    >
      <div className="w-full max-w-lg rounded-2xl border border-[#D1D5DB] bg-white shadow-xl">
        <div className="flex items-center justify-between border-b border-[#E5E7EB] px-6 py-4">
          <div className="flex items-center gap-2.5">
            <Tag className="h-5 w-5 text-[#2563EB]" />
            <div>
              <h3
                id="var-prompt-title"
                className="text-[20px] font-bold text-[#111827]"
              >
                Provide Required Inputs
              </h3>
              <p className="text-[15px] text-[#374151]">
                Command <code className="font-mono font-semibold text-[#2563EB]">{command.name}</code> needs values for:
              </p>
            </div>
          </div>
          <Button
            type="button"
            variant="ghost"
            size="icon"
            onClick={() => onOpenChange(false)}
            aria-label="Close variable prompt"
          >
            <X className="h-5 w-5" />
          </Button>
        </div>

        <form onSubmit={handleSubmit} className="p-6 space-y-4">
          {missingVariables.map((varName) => (
            <div key={varName} className="space-y-1.5">
              <label
                htmlFor={`cmd-var-${varName}`}
                className="block text-[16px] font-semibold text-[#111827]"
              >
                {varName}
              </label>
              <Input
                id={`cmd-var-${varName}`}
                value={values[varName] ?? ""}
                onChange={(e) =>
                  setValues((prev) => ({ ...prev, [varName]: e.target.value }))
                }
                placeholder={`Enter value for {${varName}}...`}
                className="bg-white text-[17px] h-11"
                autoFocus={missingVariables[0] === varName}
              />
            </div>
          ))}

          <div className="flex items-center justify-end gap-3 pt-2">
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
              disabled={!allFilled}
              className="bg-[#2563EB] hover:bg-[#1D4ED8] text-white text-[16px]"
            >
              <Play className="h-4 w-4 mr-1.5" />
              Run {command.name}
            </Button>
          </div>
        </form>
      </div>
    </div>,
    document.body,
  );
}
