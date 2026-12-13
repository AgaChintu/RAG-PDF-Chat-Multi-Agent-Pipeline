/**
 * AuthCloudDialog Component
 *
 * Supabase Email/Password Sign In & Sign Up modal for cloud-synchronized slash commands.
 * Also displays:
 * - Setup guidance when SUPABASE_URL / SUPABASE_ANON_KEY are not yet configured.
 * - Explicit Guest-to-Cloud import confirmation prompt with duplicate strategy selector.
 */

import * as React from "react";
import { createPortal } from "react-dom";
import {
  Cloud,
  CloudOff,
  LogIn,
  UserPlus,
  LogOut,
  X,
  Loader2,
  AlertCircle,
  CheckCircle2,
  UploadCloud,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import type { AuthUserInfo, ImportCommandsResponse, SlashCommandItem } from "@/types";

export interface AuthCloudDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  supabaseConfigured: boolean;
  supabaseConfigReason: string | null;
  isAuthenticated: boolean;
  user: AuthUserInfo | null;
  guestImportCandidates: SlashCommandItem[];
  onDismissGuestImport: () => void;
  onImportGuestToCloud: (
    strategy: "inspect" | "skip" | "replace" | "rename",
  ) => Promise<ImportCommandsResponse>;
  onLogin: (email: string, password: string) => Promise<string>;
  onSignup: (
    email: string,
    password: string,
  ) => Promise<{ message: string; emailConfirmationRequired: boolean }>;
  onLogout: () => Promise<void>;
}

export function AuthCloudDialog({
  open,
  onOpenChange,
  supabaseConfigured,
  supabaseConfigReason,
  isAuthenticated,
  user,
  guestImportCandidates,
  onDismissGuestImport,
  onImportGuestToCloud,
  onLogin,
  onSignup,
  onLogout,
}: AuthCloudDialogProps) {
  const [mode, setMode] = React.useState<"login" | "signup">("login");
  const [email, setEmail] = React.useState("");
  const [password, setPassword] = React.useState("");
  const [submitting, setSubmitting] = React.useState(false);
  const [errorMsg, setErrorMsg] = React.useState<string | null>(null);
  const [statusMsg, setStatusMsg] = React.useState<string | null>(null);
  const [importBusy, setImportBusy] = React.useState(false);
  const [conflicts, setConflicts] = React.useState<string[]>([]);

  React.useEffect(() => {
    if (!open) return;
    setErrorMsg(null);
    setStatusMsg(null);
    setConflicts([]);
  }, [open]);

  if (!open) return null;

  const handleAuthSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      if (mode === "login") {
        const msg = await onLogin(email.trim(), password);
        setStatusMsg(msg);
      } else {
        const res = await onSignup(email.trim(), password);
        setStatusMsg(res.message);
      }
      setPassword("");
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Authentication failed.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleGuestImport = async (
    strategy: "inspect" | "skip" | "replace" | "rename",
  ) => {
    setImportBusy(true);
    setErrorMsg(null);
    try {
      const res = await onImportGuestToCloud(strategy);
      if (res.requires_confirmation) {
        setConflicts(res.conflict_names);
      } else {
        setConflicts([]);
        setStatusMsg(
          `Synced guest commands to Supabase (${res.created_count} created, ${res.replaced_count} replaced, ${res.renamed_count} renamed).`,
        );
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Guest import failed.");
    } finally {
      setImportBusy(false);
    }
  };

  if (!open || typeof document === "undefined") return null;

  return createPortal(
    <div
      className="fixed inset-0 z-[110] flex items-center justify-center bg-black/50 p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="auth-cloud-title"
    >
      <div className="w-full max-w-xl rounded-2xl border border-[#D1D5DB] bg-white shadow-xl">
        <div className="flex items-center justify-between border-b border-[#E5E7EB] px-6 py-4">
          <div className="flex items-center gap-2.5">
            {isAuthenticated ? (
              <Cloud className="h-6 w-6 text-emerald-600" />
            ) : (
              <Cloud className="h-6 w-6 text-[#2563EB]" />
            )}
            <div>
              <h3
                id="auth-cloud-title"
                className="text-[22px] font-bold text-[#111827]"
              >
                Supabase Cloud Sync & Account
              </h3>
              <p className="text-[15px] text-[#374151]">
                Sync your custom slash commands securely across devices via PostgreSQL RLS
              </p>
            </div>
          </div>
          <Button
            type="button"
            variant="ghost"
            size="icon"
            onClick={() => onOpenChange(false)}
            aria-label="Close Supabase account dialog"
          >
            <X className="h-5 w-5" />
          </Button>
        </div>

        <div className="p-6 space-y-5">
          {!supabaseConfigured && (
            <div className="rounded-xl border border-amber-300 bg-amber-50 p-4 space-y-2 text-[15px] text-amber-950">
              <div className="flex items-center gap-2 font-semibold">
                <CloudOff className="h-5 w-5 text-amber-700" />
                Supabase Cloud Sync Not Configured — Using Local Guest Mode
              </div>
              <p className="text-[14px] leading-relaxed">
                {supabaseConfigReason ||
                  "Add SUPABASE_URL and SUPABASE_ANON_KEY in backend/.env and run supabase/migrations/001_create_custom_commands.sql in your Supabase SQL Editor."}
              </p>
              <p className="text-[14px] text-amber-900">
                All custom slash commands you create right now are saved safely in Guest Mode on this browser.
              </p>
            </div>
          )}

          {errorMsg && (
            <div className="flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-[15px] text-red-700">
              <AlertCircle className="h-5 w-5 shrink-0 mt-0.5" />
              <span>{errorMsg}</span>
            </div>
          )}

          {statusMsg && (
            <div className="flex items-start gap-2 rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-[15px] text-emerald-800">
              <CheckCircle2 className="h-5 w-5 shrink-0 mt-0.5" />
              <span>{statusMsg}</span>
            </div>
          )}

          {isAuthenticated && user ? (
            <div className="space-y-4">
              <div className="rounded-xl border border-emerald-200 bg-emerald-50/70 p-4 flex flex-wrap items-center justify-between gap-3">
                <div>
                  <p className="text-[14px] font-medium text-emerald-700">
                    Connected to Supabase Cloud
                  </p>
                  <p className="text-[18px] font-bold text-[#111827]">
                    {user.email || user.id}
                  </p>
                </div>
                <Button
                  type="button"
                  variant="outline"
                  onClick={() => void onLogout()}
                  className="text-[15px] border-[#D1D5DB]"
                >
                  <LogOut className="h-4 w-4 mr-1.5" />
                  Sign Out
                </Button>
              </div>

              {guestImportCandidates.length > 0 && (
                <div className="rounded-xl border border-blue-200 bg-[#EFF6FF] p-4 space-y-3">
                  <div className="flex items-center gap-2 text-[17px] font-bold text-[#111827]">
                    <UploadCloud className="h-5 w-5 text-[#2563EB]" />
                    Import {guestImportCandidates.length} Local Guest Command(s)?
                  </div>
                  <p className="text-[15px] text-[#374151]">
                    Found local guest commands created before sign-in:{" "}
                    <strong>
                      {guestImportCandidates.map((c) => c.name).join(", ")}
                    </strong>
                    . Choose how to handle duplicates:
                  </p>
                  {conflicts.length > 0 && (
                    <p className="text-[14px] font-medium text-amber-800 bg-amber-50 border border-amber-200 rounded-lg px-3 py-2">
                      Duplicate names already in cloud: {conflicts.join(", ")}
                    </p>
                  )}
                  <div className="flex flex-wrap gap-2">
                    <Button
                      type="button"
                      size="sm"
                      disabled={importBusy}
                      onClick={() => void handleGuestImport("skip")}
                      className="bg-[#2563EB] hover:bg-[#1D4ED8] text-white text-[14px]"
                    >
                      Import &amp; Skip Duplicates
                    </Button>
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      disabled={importBusy}
                      onClick={() => void handleGuestImport("rename")}
                      className="bg-white text-[14px]"
                    >
                      Import &amp; Rename Duplicates
                    </Button>
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      disabled={importBusy}
                      onClick={() => void handleGuestImport("replace")}
                      className="bg-white text-[14px]"
                    >
                      Replace Cloud Duplicates
                    </Button>
                    <Button
                      type="button"
                      size="sm"
                      variant="ghost"
                      disabled={importBusy}
                      onClick={onDismissGuestImport}
                      className="text-[14px] text-[#374151]"
                    >
                      Keep Guest Local Only
                    </Button>
                  </div>
                </div>
              )}
            </div>
          ) : (
            <form onSubmit={(e) => void handleAuthSubmit(e)} className="space-y-4">
              <div className="flex rounded-lg border border-[#D1D5DB] p-1 bg-[#F9FAFB]">
                <button
                  type="button"
                  onClick={() => setMode("login")}
                  className={`flex-1 rounded-md py-2 text-[16px] font-semibold transition-colors ${
                    mode === "login"
                      ? "bg-white text-[#111827] shadow-xs"
                      : "text-[#374151] hover:text-[#111827]"
                  }`}
                >
                  Sign In
                </button>
                <button
                  type="button"
                  onClick={() => setMode("signup")}
                  className={`flex-1 rounded-md py-2 text-[16px] font-semibold transition-colors ${
                    mode === "signup"
                      ? "bg-white text-[#111827] shadow-xs"
                      : "text-[#374151] hover:text-[#111827]"
                  }`}
                >
                  Create Account
                </button>
              </div>

              <div className="space-y-1.5">
                <label className="block text-[15px] font-semibold text-[#111827]">
                  Email Address
                </label>
                <Input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="you@example.com"
                  className="bg-white text-[16px] h-11"
                  disabled={!supabaseConfigured || submitting}
                />
              </div>

              <div className="space-y-1.5">
                <label className="block text-[15px] font-semibold text-[#111827]">
                  Password
                </label>
                <Input
                  type="password"
                  required
                  minLength={6}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Minimum 6 characters"
                  className="bg-white text-[16px] h-11"
                  disabled={!supabaseConfigured || submitting}
                />
              </div>

              <div className="flex items-center justify-end gap-3 pt-1">
                <Button
                  type="button"
                  variant="outline"
                  onClick={() => onOpenChange(false)}
                  className="text-[16px]"
                >
                  Close
                </Button>
                <Button
                  type="submit"
                  disabled={!supabaseConfigured || submitting}
                  className="bg-[#2563EB] hover:bg-[#1D4ED8] text-white text-[16px]"
                >
                  {submitting ? (
                    <Loader2 className="h-4 w-4 animate-spin mr-1.5" />
                  ) : mode === "login" ? (
                    <LogIn className="h-4 w-4 mr-1.5" />
                  ) : (
                    <UserPlus className="h-4 w-4 mr-1.5" />
                  )}
                  {mode === "login" ? "Sign In to Sync" : "Create Cloud Account"}
                </Button>
              </div>
            </form>
          )}
        </div>
      </div>
    </div>,
    document.body,
  );
}
