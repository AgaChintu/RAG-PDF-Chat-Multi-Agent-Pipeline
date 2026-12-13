/**
 * CommandImportExport Component
 *
 * JSON Export & Conflict-Safe Import panel embedded inside CommandManager.
 */

import * as React from "react";
import {
  Download,
  Upload,
  AlertTriangle,
  CheckCircle2,
  Loader2,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import type { ImportCommandsResponse } from "@/types";

export interface CommandImportExportProps {
  onExportJson: () => Promise<void>;
  onImportEntries: (
    entries: Array<Record<string, unknown>>,
    strategy: "inspect" | "skip" | "replace" | "rename",
  ) => Promise<ImportCommandsResponse>;
}

export function CommandImportExport({
  onExportJson,
  onImportEntries,
}: CommandImportExportProps) {
  const [rawJson, setRawJson] = React.useState("");
  const [parsedEntries, setParsedEntries] = React.useState<
    Array<Record<string, unknown>> | null
  >(null);
  const [conflictNames, setConflictNames] = React.useState<string[]>([]);
  const [busy, setBusy] = React.useState(false);
  const [errorMsg, setErrorMsg] = React.useState<string | null>(null);
  const [successMsg, setSuccessMsg] = React.useState<string | null>(null);
  const fileInputRef = React.useRef<HTMLInputElement>(null);

  const extractEntries = (
    text: string,
  ): Array<Record<string, unknown>> => {
    const parsed = JSON.parse(text) as
      | Array<Record<string, unknown>>
      | { commands?: Array<Record<string, unknown>> };
    const list = Array.isArray(parsed) ? parsed : parsed?.commands;
    if (!Array.isArray(list) || list.length === 0) {
      throw new Error(
        "JSON must contain a non-empty array or { commands: [...] } object.",
      );
    }
    return list;
  };

  const runImport = async (
    entries: Array<Record<string, unknown>>,
    strategy: "inspect" | "skip" | "replace" | "rename",
  ) => {
    setBusy(true);
    setErrorMsg(null);
    setSuccessMsg(null);
    try {
      const res = await onImportEntries(entries, strategy);
      if (res.requires_confirmation) {
        setParsedEntries(entries);
        setConflictNames(res.conflict_names);
        return;
      }
      setConflictNames([]);
      setParsedEntries(null);
      setRawJson("");
      setSuccessMsg(
        `Imported commands: ${res.created_count} created, ${res.replaced_count} replaced, ${res.renamed_count} renamed, ${res.skipped_count} skipped.`,
      );
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to import JSON.");
    } finally {
      setBusy(false);
    }
  };

  const handleFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const text = await file.text();
      setRawJson(text);
      const entries = extractEntries(text);
      await runImport(entries, "inspect");
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Invalid JSON file.");
    } finally {
      e.target.value = "";
    }
  };

  const handlePasteImport = async () => {
    try {
      const entries = extractEntries(rawJson);
      await runImport(entries, "inspect");
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Invalid JSON text.");
    }
  };

  return (
    <div className="rounded-xl border border-[#D1D5DB] bg-[#F9FAFB] p-4 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h4 className="text-[18px] font-bold text-[#111827]">
            Import &amp; Export Commands (JSON)
          </h4>
          <p className="text-[14px] text-[#374151]">
            Back up your slash command library or migrate commands safely between environments.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button
            type="button"
            variant="outline"
            disabled={busy}
            onClick={() => void onExportJson()}
            className="bg-white text-[15px] border-[#D1D5DB]"
          >
            <Download className="h-4 w-4 mr-1.5" />
            Export JSON
          </Button>
          <Button
            type="button"
            variant="outline"
            disabled={busy}
            onClick={() => fileInputRef.current?.click()}
            className="bg-white text-[15px] border-[#D1D5DB]"
          >
            <Upload className="h-4 w-4 mr-1.5" />
            Upload JSON File
          </Button>
          <input
            ref={fileInputRef}
            type="file"
            accept=".json,application/json"
            className="hidden"
            onChange={(e) => void handleFileChange(e)}
          />
        </div>
      </div>

      <div className="space-y-2">
        <Textarea
          rows={4}
          value={rawJson}
          onChange={(e) => setRawJson(e.target.value)}
          placeholder='Or paste JSON here: { "commands": [ { "name": "/study", "description": "...", "instructions": "...", "category": "Education" } ] }'
          className="bg-white font-mono text-[13px]"
        />
        <div className="flex justify-end">
          <Button
            type="button"
            disabled={busy || !rawJson.trim()}
            onClick={() => void handlePasteImport()}
            className="bg-[#2563EB] hover:bg-[#1D4ED8] text-white text-[15px]"
          >
            {busy ? <Loader2 className="h-4 w-4 animate-spin mr-1.5" /> : null}
            Validate &amp; Import
          </Button>
        </div>
      </div>

      {conflictNames.length > 0 && parsedEntries && (
        <div className="rounded-lg border border-amber-300 bg-amber-50 p-3.5 space-y-2.5">
          <div className="flex items-center gap-2 font-semibold text-amber-950 text-[15px]">
            <AlertTriangle className="h-5 w-5 text-amber-700" />
            Duplicate command names detected: {conflictNames.join(", ")}
          </div>
          <p className="text-[14px] text-amber-900">
            Choose how to resolve duplicate names before saving:
          </p>
          <div className="flex flex-wrap gap-2">
            <Button
              type="button"
              size="sm"
              disabled={busy}
              onClick={() => void runImport(parsedEntries, "skip")}
              className="bg-[#2563EB] hover:bg-[#1D4ED8] text-white"
            >
              Skip Duplicates
            </Button>
            <Button
              type="button"
              size="sm"
              variant="outline"
              disabled={busy}
              onClick={() => void runImport(parsedEntries, "rename")}
              className="bg-white"
            >
              Auto-Rename Imported
            </Button>
            <Button
              type="button"
              size="sm"
              variant="outline"
              disabled={busy}
              onClick={() => void runImport(parsedEntries, "replace")}
              className="bg-white border-red-300 text-red-700 hover:bg-red-50"
            >
              Replace Existing
            </Button>
          </div>
        </div>
      )}

      {errorMsg && (
        <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-[14px] text-red-700">
          {errorMsg}
        </div>
      )}

      {successMsg && (
        <div className="flex items-center gap-2 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-[14px] text-emerald-800">
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          <span>{successMsg}</span>
        </div>
      )}
    </div>
  );
}
