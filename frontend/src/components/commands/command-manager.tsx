/**
 * CommandManager Component
 *
 * Full projector-friendly modal for browsing, searching, filtering, creating,
 * editing, duplicating, favoriting, deleting, importing/exporting, previewing,
 * and running custom slash commands. Displays Supabase Cloud Sync vs Guest Mode.
 */

import * as React from "react";
import { createPortal } from "react-dom";
import {
  Terminal,
  Plus,
  Search,
  Star,
  Copy,
  Pencil,
  Trash2,
  Play,
  Eye,
  Cloud,
  HardDrive,
  FileJson,
  X,
  BarChart3,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { ConfirmAlertDialog } from "@/components/ui/confirm-alert-dialog";
import { CommandImportExport } from "./command-import-export";
import { CommandPreview } from "./command-preview";
import {
  COMMAND_CATEGORIES,
  type AuthUserInfo,
  type CommandPreviewRequest,
  type CommandPreviewResponse,
  type CommandUsageSummary,
  type ImportCommandsResponse,
  type SlashCommandItem,
} from "@/types";

export interface CommandManagerProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  commands: SlashCommandItem[];
  summary: CommandUsageSummary;
  storageMode: "cloud" | "guest";
  isAuthenticated: boolean;
  user: AuthUserInfo | null;
  activeDocumentNames?: string[];
  onOpenCreate: () => void;
  onOpenEdit: (cmd: SlashCommandItem) => void;
  onOpenAuthDialog: () => void;
  onRunCommand: (cmd: SlashCommandItem) => void;
  onToggleFavorite: (id: string) => Promise<SlashCommandItem>;
  onDuplicate: (id: string) => Promise<SlashCommandItem>;
  onDelete: (id: string) => Promise<void>;
  onPreview: (req: CommandPreviewRequest) => Promise<CommandPreviewResponse>;
  onExportJson: () => Promise<void>;
  onImportEntries: (
    entries: Array<Record<string, unknown>>,
    strategy: "inspect" | "skip" | "replace" | "rename",
  ) => Promise<ImportCommandsResponse>;
}

export function CommandManager({
  open,
  onOpenChange,
  commands,
  summary,
  storageMode,
  isAuthenticated,
  user,
  activeDocumentNames = [],
  onOpenCreate,
  onOpenEdit,
  onOpenAuthDialog,
  onRunCommand,
  onToggleFavorite,
  onDuplicate,
  onDelete,
  onPreview,
  onExportJson,
  onImportEntries,
}: CommandManagerProps) {
  const [search, setSearch] = React.useState("");
  const [selectedCategory, setSelectedCategory] = React.useState<string>("All");
  const [favoritesOnly, setFavoritesOnly] = React.useState(false);
  const [showImportExport, setShowImportExport] = React.useState(false);
  const [previewCmd, setPreviewCmd] = React.useState<SlashCommandItem | null>(
    null,
  );
  const [deleteTarget, setDeleteTarget] =
    React.useState<SlashCommandItem | null>(null);
  const [actionError, setActionError] = React.useState<string | null>(null);

  React.useEffect(() => {
    if (!open) {
      setPreviewCmd(null);
      setActionError(null);
    }
  }, [open]);

  const filtered = React.useMemo(() => {
    const q = search.trim().toLowerCase();
    return commands.filter((c) => {
      if (favoritesOnly && !c.is_favorite) return false;
      if (selectedCategory !== "All" && c.category !== selectedCategory) {
        return false;
      }
      if (!q) return true;
      return (
        c.name.toLowerCase().includes(q) ||
        c.description.toLowerCase().includes(q) ||
        c.category.toLowerCase().includes(q)
      );
    });
  }, [commands, search, selectedCategory, favoritesOnly]);

  if (!open || typeof document === "undefined") return null;

  return createPortal(
    <>
      <div
        className="fixed inset-0 z-[60] flex items-center justify-center bg-black/50 p-4"
        role="dialog"
        aria-modal="true"
        aria-labelledby="manage-commands-title"
      >
        <div className="flex flex-col w-full max-w-3xl max-h-[78vh] rounded-2xl border border-[#D1D5DB] bg-white shadow-2xl overflow-hidden">
          {/* Header */}
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E5E7EB] px-5 py-3">
            <div className="flex items-center gap-2.5">
              <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-[#EFF6FF] border border-blue-200">
                <Terminal className="h-4 w-4 text-[#2563EB]" />
              </div>
              <div>
                <h3
                  id="manage-commands-title"
                  className="text-[18px] font-bold text-[#111827] leading-tight"
                >
                  Manage Slash Commands
                </h3>
                <p className="text-[13px] text-[#4B5563]">
                  Type <code className="font-mono font-semibold text-[#2563EB]">/</code> in chat for instant autocomplete
                </p>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-1.5">
              <button
                type="button"
                onClick={onOpenAuthDialog}
                className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-[13px] font-semibold transition-colors ${
                  isAuthenticated
                    ? "border-emerald-300 bg-emerald-50 text-emerald-800 hover:bg-emerald-100"
                    : "border-[#D1D5DB] bg-[#F9FAFB] text-[#374151] hover:bg-gray-100"
                }`}
              >
                {storageMode === "cloud" ? (
                  <>
                    <Cloud className="h-3.5 w-3.5 text-emerald-600" />
                    {user?.email ?? "Synced"}
                  </>
                ) : (
                  <>
                    <HardDrive className="h-3.5 w-3.5 text-[#2563EB]" />
                    Guest · Sign in
                  </>
                )}
              </button>

              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setShowImportExport((s) => !s)}
                className="h-8 text-[13px] border-[#D1D5DB]"
              >
                <FileJson className="h-3.5 w-3.5 mr-1" />
                Import / Export
              </Button>

              <Button
                type="button"
                size="sm"
                onClick={onOpenCreate}
                className="h-8 bg-[#2563EB] hover:bg-[#1D4ED8] text-white text-[13px]"
              >
                <Plus className="h-3.5 w-3.5 mr-1" />
                New
              </Button>

              <Button
                type="button"
                variant="ghost"
                size="icon"
                onClick={() => onOpenChange(false)}
                className="h-8 w-8"
                aria-label="Close command manager"
              >
                <X className="h-4 w-4" />
              </Button>
            </div>
          </div>

          {/* Stats & Filter Bar */}
          <div className="border-b border-[#E5E7EB] bg-[#F9FAFB] px-5 py-2.5 space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-3 text-[13px] text-[#374151]">
                <span className="inline-flex items-center gap-1 font-semibold text-[#111827]">
                  <BarChart3 className="h-3.5 w-3.5 text-[#2563EB]" />
                  {summary.total_commands}
                </span>
                <span>{summary.total_executions} Runs</span>
                <span>{summary.favorite_count} Favs</span>
              </div>

              <div className="flex flex-wrap items-center gap-1.5">
                <div className="relative w-48 sm:w-56">
                  <Search className="h-3.5 w-3.5 text-[#6B7280] absolute left-2.5 top-1/2 -translate-y-1/2" />
                  <Input
                    value={search}
                    onChange={(e) => setSearch(e.target.value)}
                    placeholder="Search commands..."
                    className="pl-8 bg-white text-[13px] h-8"
                  />
                </div>

                <select
                  value={selectedCategory}
                  onChange={(e) => setSelectedCategory(e.target.value)}
                  className="h-8 rounded-md border border-[#D1D5DB] bg-white px-2.5 text-[13px] text-[#111827]"
                >
                  <option value="All">All Categories</option>
                  {COMMAND_CATEGORIES.map((cat) => (
                    <option key={cat} value={cat}>
                      {cat}
                    </option>
                  ))}
                </select>

                <Button
                  type="button"
                  size="sm"
                  variant={favoritesOnly ? "default" : "outline"}
                  onClick={() => setFavoritesOnly((f) => !f)}
                  className={
                    favoritesOnly
                      ? "h-8 bg-[#2563EB] hover:bg-[#1D4ED8] text-white text-[13px]"
                      : "h-8 bg-white text-[13px] border-[#D1D5DB]"
                  }
                >
                  <Star
                    className={`h-3.5 w-3.5 mr-1 ${favoritesOnly ? "fill-current" : ""}`}
                  />
                  Favs
                </Button>
              </div>
            </div>

            {showImportExport && (
              <CommandImportExport
                onExportJson={onExportJson}
                onImportEntries={onImportEntries}
              />
            )}

            {actionError && (
              <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-[14px] text-red-700">
                {actionError}
              </div>
            )}
          </div>

          {/* Commands List */}
          <div className="flex-1 overflow-y-auto p-4 space-y-2.5">
            {previewCmd && (
              <div className="space-y-2">
                <div className="flex items-center justify-between">
                  <span className="text-[15px] font-semibold text-[#111827]">
                    Previewing <code className="font-mono text-[#2563EB]">{previewCmd.name}</code>
                  </span>
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    onClick={() => setPreviewCmd(null)}
                  >
                    Close Preview
                  </Button>
                </div>
                <CommandPreview
                  name={previewCmd.name}
                  description={previewCmd.description}
                  instructions={previewCmd.instructions}
                  category={previewCmd.category}
                  configuration={previewCmd.configuration}
                  activeDocumentNames={activeDocumentNames}
                  onPreview={onPreview}
                />
              </div>
            )}

            {filtered.length === 0 ? (
              <div className="rounded-xl border border-dashed border-[#D1D5DB] bg-[#F9FAFB] p-8 text-center space-y-3">
                <p className="text-[18px] font-semibold text-[#111827]">
                  No matching slash commands found
                </p>
                <p className="text-[15px] text-[#374151]">
                  Adjust your filters or create a new custom prompt command.
                </p>
                <Button
                  type="button"
                  onClick={onOpenCreate}
                  className="bg-[#2563EB] hover:bg-[#1D4ED8] text-white text-[15px]"
                >
                  <Plus className="h-4 w-4 mr-1.5" />
                  Create Command
                </Button>
              </div>
            ) : (
              <div className="grid grid-cols-1 gap-2">
                {filtered.map((cmd) => (
                  <div
                    key={cmd.id}
                    className="rounded-xl border border-[#D1D5DB] bg-white px-3.5 py-2.5 hover:border-[#93C5FD] transition-colors"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="min-w-0 flex-1 space-y-0.5">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <code className="text-[15px] font-mono font-bold text-[#2563EB]">
                            {cmd.name}
                          </code>
                          <Badge
                            variant="secondary"
                            className="bg-[#F3F4F6] text-[#374151] border border-[#E5E7EB] text-[11px] px-1.5 py-0"
                          >
                            {cmd.category}
                          </Badge>
                          {cmd.is_builtin && (
                            <Badge
                              variant="outline"
                              className="text-[#4B5563] border-[#D1D5DB] text-[11px] px-1.5 py-0"
                            >
                              Built-in
                            </Badge>
                          )}
                          <span className="text-[12px] text-[#6B7280]">
                            · {cmd.usage_count} runs
                          </span>
                        </div>
                        <p className="text-[14px] text-[#374151] truncate">
                          {cmd.description}
                        </p>
                      </div>

                      <div className="flex items-center gap-1 shrink-0">
                        <Button
                          type="button"
                          size="sm"
                          onClick={() => {
                            onRunCommand(cmd);
                            onOpenChange(false);
                          }}
                          className="h-8 px-2.5 bg-[#2563EB] hover:bg-[#1D4ED8] text-white text-[13px]"
                          title="Insert command into chat input"
                        >
                          <Play className="h-3 w-3 mr-1" />
                          Use
                        </Button>
                        <Button
                          type="button"
                          size="icon"
                          variant="outline"
                          onClick={() => {
                            void onToggleFavorite(cmd.id).catch((e) =>
                              setActionError(e instanceof Error ? e.message : "Error"),
                            );
                          }}
                          title={
                            cmd.is_favorite ? "Remove favorite" : "Mark favorite"
                          }
                          className="h-8 w-8 border-[#D1D5DB]"
                        >
                          <Star
                            className={`h-3.5 w-3.5 ${
                              cmd.is_favorite
                                ? "fill-amber-400 text-amber-500"
                                : "text-[#6B7280]"
                            }`}
                          />
                        </Button>
                        <Button
                          type="button"
                          size="icon"
                          variant="outline"
                          onClick={() => setPreviewCmd(cmd)}
                          title="Preview prompt assembly"
                          className="h-8 w-8 border-[#D1D5DB]"
                        >
                          <Eye className="h-3.5 w-3.5 text-[#374151]" />
                        </Button>
                        <Button
                          type="button"
                          size="icon"
                          variant="outline"
                          onClick={() => onOpenEdit(cmd)}
                          title="Edit command"
                          className="h-8 w-8 border-[#D1D5DB]"
                        >
                          <Pencil className="h-3.5 w-3.5 text-[#374151]" />
                        </Button>
                        <Button
                          type="button"
                          size="icon"
                          variant="outline"
                          onClick={() => {
                            void onDuplicate(cmd.id).catch((e) =>
                              setActionError(e instanceof Error ? e.message : "Error"),
                            );
                          }}
                          title="Duplicate command"
                          className="h-8 w-8 border-[#D1D5DB]"
                        >
                          <Copy className="h-3.5 w-3.5 text-[#374151]" />
                        </Button>
                        <Button
                          type="button"
                          size="icon"
                          variant="outline"
                          onClick={() => setDeleteTarget(cmd)}
                          title="Delete command"
                          className="h-8 w-8 border-[#D1D5DB] hover:bg-red-50 hover:border-red-300"
                        >
                          <Trash2 className="h-3.5 w-3.5 text-red-600" />
                        </Button>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>

      <ConfirmAlertDialog
        open={Boolean(deleteTarget)}
        onOpenChange={(v) => !v && setDeleteTarget(null)}
        title={`Delete ${deleteTarget?.name ?? "command"}?`}
        description="This permanently removes the saved slash command without affecting your past conversations or AI answers."
        confirmLabel="Delete Command"
        destructive
        onConfirm={async () => {
          if (deleteTarget) {
            await onDelete(deleteTarget.id);
            setDeleteTarget(null);
          }
        }}
      />
    </>,
    document.body,
  );
}
