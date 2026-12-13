/**
 * useCommands Hook
 *
 * Unified state manager for Custom Slash Commands:
 * - Supports Supabase Auth (Cloud Synced across devices via PostgreSQL + RLS)
 * - Preserves seamless local Guest Mode when unauthenticated or unconfigured
 * - Loads commands once on mount/auth change so autocomplete filters locally with zero lag
 * - Offers explicit, conflict-safe Guest-to-Cloud import prompt upon login
 */

import * as React from "react";
import { api, ApiError } from "@/lib/api";
import {
  clearStoredAuthSession,
  getStoredAuthSession,
  setStoredAuthSession,
} from "@/lib/auth-session";
import {
  computeUsageSummary,
  createGuestCommand,
  deleteGuestCommand,
  duplicateGuestCommand,
  getGuestCustomCommandsForCloudImport,
  importGuestCommands,
  loadGuestCommands,
  recordGuestExecution,
  updateGuestCommand,
} from "@/lib/guest-commands";
import type {
  AuthStatusResponse,
  AuthUserInfo,
  CommandPreviewRequest,
  CommandPreviewResponse,
  CommandUsageSummary,
  CreateCommandRequest,
  ImportCommandsResponse,
  SlashCommandItem,
  UpdateCommandRequest,
} from "@/types";

const CLOUD_INIT_SEED_PREFIX = "rag-pdf-chat:cloud-seeded:";

export interface UseCommandsReturn {
  commands: SlashCommandItem[];
  summary: CommandUsageSummary;
  recentCommands: SlashCommandItem[];
  isLoading: boolean;
  error: string | null;
  storageMode: "cloud" | "guest";
  supabaseConfigured: boolean;
  supabaseConfigReason: string | null;
  user: AuthUserInfo | null;
  isAuthenticated: boolean;
  guestImportCandidates: SlashCommandItem[];
  dismissGuestImport: () => void;
  importGuestCommandsToCloud: (
    strategy: "inspect" | "skip" | "replace" | "rename",
  ) => Promise<ImportCommandsResponse>;
  refreshCommands: () => Promise<void>;
  login: (email: string, password: string) => Promise<string>;
  signup: (email: string, password: string) => Promise<{
    message: string;
    emailConfirmationRequired: boolean;
  }>;
  logout: () => Promise<void>;
  createCommand: (req: CreateCommandRequest) => Promise<SlashCommandItem>;
  updateCommand: (
    id: string,
    req: UpdateCommandRequest,
  ) => Promise<SlashCommandItem>;
  deleteCommand: (id: string) => Promise<void>;
  duplicateCommand: (id: string, newName?: string) => Promise<SlashCommandItem>;
  toggleFavorite: (id: string) => Promise<SlashCommandItem>;
  previewCommand: (req: CommandPreviewRequest) => Promise<CommandPreviewResponse>;
  exportCommands: () => Promise<void>;
  importCommands: (
    entries: Array<Record<string, unknown>>,
    strategy: "inspect" | "skip" | "replace" | "rename",
  ) => Promise<ImportCommandsResponse>;
  markCommandExecutedLocal: (cmd: SlashCommandItem) => void;
}

export function useCommands(): UseCommandsReturn {
  const [commands, setCommands] = React.useState<SlashCommandItem[]>(() =>
    loadGuestCommands(),
  );
  const [summary, setSummary] = React.useState<CommandUsageSummary>(() =>
    computeUsageSummary(loadGuestCommands()),
  );
  const [authStatus, setAuthStatus] = React.useState<AuthStatusResponse>({
    configured: false,
    reason: null,
    authenticated: false,
    user: getStoredAuthSession()?.user ?? null,
  });
  const [isLoading, setIsLoading] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  const [guestImportCandidates, setGuestImportCandidates] = React.useState<
    SlashCommandItem[]
  >([]);

  const loadCloudLibrary = React.useCallback(async (userId: string) => {
    const seedKey = `${CLOUD_INIT_SEED_PREFIX}${userId}`;
    const alreadySeeded =
      typeof window !== "undefined" && window.localStorage.getItem(seedKey) === "1";
    const res = await api.listCommands({ seedIfEmpty: !alreadySeeded });
    if (typeof window !== "undefined") {
      window.localStorage.setItem(seedKey, "1");
    }
    setCommands(res.commands);
    setSummary(res.summary);
  }, []);

  const reloadGuestLibrary = React.useCallback(() => {
    const local = loadGuestCommands();
    setCommands(local);
    setSummary(computeUsageSummary(local));
  }, []);

  const initializeAuthAndCommands = React.useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      let status = await api.getAuthStatus();
      // Attempt silent token refresh if expired locally
      if (status.configured && !status.authenticated) {
        const stored = getStoredAuthSession();
        if (stored?.refreshToken) {
          try {
            const refreshed = await api.refreshAuthSession(stored.refreshToken);
            if (refreshed.access_token) {
              setStoredAuthSession({
                accessToken: refreshed.access_token,
                refreshToken: refreshed.refresh_token ?? stored.refreshToken,
                user: refreshed.user,
              });
              status = {
                configured: true,
                reason: null,
                authenticated: true,
                user: refreshed.user,
              };
            }
          } catch {
            clearStoredAuthSession();
          }
        }
      }
      setAuthStatus(status);
      if (status.configured && status.authenticated && status.user) {
        await loadCloudLibrary(status.user.id);
      } else {
        reloadGuestLibrary();
      }
    } catch (err) {
      setError(
        err instanceof ApiError ? err.detail : "Could not check Supabase sync status.",
      );
      reloadGuestLibrary();
    } finally {
      setIsLoading(false);
    }
  }, [loadCloudLibrary, reloadGuestLibrary]);

  React.useEffect(() => {
    void initializeAuthAndCommands();
  }, [initializeAuthAndCommands]);

  const isAuthenticated = Boolean(
    authStatus.configured && authStatus.authenticated && authStatus.user,
  );
  const storageMode: "cloud" | "guest" = isAuthenticated ? "cloud" : "guest";

  const recentCommands = React.useMemo(() => {
    const idSet = new Map(commands.map((c) => [c.id, c]));
    return summary.recently_used_ids
      .map((id) => idSet.get(id))
      .filter((c): c is SlashCommandItem => Boolean(c));
  }, [commands, summary.recently_used_ids]);

  const checkGuestImportOffer = React.useCallback(() => {
    const customGuest = getGuestCustomCommandsForCloudImport();
    if (customGuest.length > 0) {
      setGuestImportCandidates(customGuest);
    }
  }, []);

  const login = React.useCallback(
    async (email: string, password: string): Promise<string> => {
      const session = await api.login(email, password);
      if (!session.access_token) {
        throw new Error(session.message || "Missing session token.");
      }
      setStoredAuthSession({
        accessToken: session.access_token,
        refreshToken: session.refresh_token ?? null,
        user: session.user,
      });
      setAuthStatus({
        configured: true,
        reason: null,
        authenticated: true,
        user: session.user,
      });
      await loadCloudLibrary(session.user.id);
      checkGuestImportOffer();
      return session.message;
    },
    [loadCloudLibrary, checkGuestImportOffer],
  );

  const signup = React.useCallback(
    async (
      email: string,
      password: string,
    ): Promise<{ message: string; emailConfirmationRequired: boolean }> => {
      const session = await api.signUp(email, password);
      if (session.access_token) {
        setStoredAuthSession({
          accessToken: session.access_token,
          refreshToken: session.refresh_token ?? null,
          user: session.user,
        });
        setAuthStatus({
          configured: true,
          reason: null,
          authenticated: true,
          user: session.user,
        });
        await loadCloudLibrary(session.user.id);
        checkGuestImportOffer();
        return { message: session.message, emailConfirmationRequired: false };
      }
      return {
        message: session.message,
        emailConfirmationRequired: Boolean(session.email_confirmation_required),
      };
    },
    [loadCloudLibrary, checkGuestImportOffer],
  );

  const logout = React.useCallback(async () => {
    await api.logout();
    clearStoredAuthSession();
    setAuthStatus((prev) => ({ ...prev, authenticated: false, user: null }));
    setGuestImportCandidates([]);
    reloadGuestLibrary();
  }, [reloadGuestLibrary]);

  const refreshCommands = React.useCallback(async () => {
    if (isAuthenticated && authStatus.user) {
      await loadCloudLibrary(authStatus.user.id);
    } else {
      reloadGuestLibrary();
    }
  }, [isAuthenticated, authStatus.user, loadCloudLibrary, reloadGuestLibrary]);

  const createCommand = React.useCallback(
    async (req: CreateCommandRequest): Promise<SlashCommandItem> => {
      if (isAuthenticated && authStatus.user) {
        const created = await api.createCommand(req);
        await loadCloudLibrary(authStatus.user.id);
        return created;
      }
      const created = createGuestCommand(req);
      reloadGuestLibrary();
      return created;
    },
    [isAuthenticated, authStatus.user, loadCloudLibrary, reloadGuestLibrary],
  );

  const updateCommand = React.useCallback(
    async (id: string, req: UpdateCommandRequest): Promise<SlashCommandItem> => {
      if (isAuthenticated && authStatus.user) {
        const updated = await api.updateCommand(id, req);
        await loadCloudLibrary(authStatus.user.id);
        return updated;
      }
      const updated = updateGuestCommand(id, req);
      reloadGuestLibrary();
      return updated;
    },
    [isAuthenticated, authStatus.user, loadCloudLibrary, reloadGuestLibrary],
  );

  const deleteCommand = React.useCallback(
    async (id: string): Promise<void> => {
      if (isAuthenticated && authStatus.user) {
        await api.deleteCommand(id);
        await loadCloudLibrary(authStatus.user.id);
        return;
      }
      deleteGuestCommand(id);
      reloadGuestLibrary();
    },
    [isAuthenticated, authStatus.user, loadCloudLibrary, reloadGuestLibrary],
  );

  const duplicateCommand = React.useCallback(
    async (id: string, newName?: string): Promise<SlashCommandItem> => {
      if (isAuthenticated && authStatus.user) {
        const dup = await api.duplicateCommand(id, newName);
        await loadCloudLibrary(authStatus.user.id);
        return dup;
      }
      const dup = duplicateGuestCommand(id, newName);
      reloadGuestLibrary();
      return dup;
    },
    [isAuthenticated, authStatus.user, loadCloudLibrary, reloadGuestLibrary],
  );

  const toggleFavorite = React.useCallback(
    async (id: string): Promise<SlashCommandItem> => {
      if (isAuthenticated && authStatus.user) {
        const updated = await api.toggleCommandFavorite(id);
        await loadCloudLibrary(authStatus.user.id);
        return updated;
      }
      const cur = commands.find((c) => c.id === id);
      if (!cur) throw new Error("Command not found.");
      const updated = updateGuestCommand(id, { is_favorite: !cur.is_favorite });
      reloadGuestLibrary();
      return updated;
    },
    [isAuthenticated, authStatus.user, commands, loadCloudLibrary, reloadGuestLibrary],
  );

  const previewCommand = React.useCallback(
    async (req: CommandPreviewRequest): Promise<CommandPreviewResponse> => {
      return api.previewCommand(req);
    },
    [],
  );

  const exportCommands = React.useCallback(async () => {
    let blob: Blob;
    if (isAuthenticated) {
      blob = await api.exportCommandsJson();
    } else {
      const bundle = {
        schema_version: "1.0",
        exported_at: new Date().toISOString(),
        commands: commands.map((c) => ({
          name: c.name,
          description: c.description,
          instructions: c.instructions,
          category: c.category,
          configuration: c.configuration,
          is_favorite: c.is_favorite,
          action_type: c.action_type,
        })),
      };
      blob = new Blob([JSON.stringify(bundle, null, 2)], {
        type: "application/json",
      });
    }
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `custom-slash-commands-${storageMode}.json`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }, [isAuthenticated, commands, storageMode]);

  const importCommands = React.useCallback(
    async (
      entries: Array<Record<string, unknown>>,
      strategy: "inspect" | "skip" | "replace" | "rename",
    ): Promise<ImportCommandsResponse> => {
      if (isAuthenticated && authStatus.user) {
        const res = await api.importCommandsJson(entries, strategy);
        setCommands(res.commands);
        setSummary(computeUsageSummary(res.commands));
        return res;
      }
      const res = importGuestCommands(entries, strategy);
      reloadGuestLibrary();
      return res;
    },
    [isAuthenticated, authStatus.user, reloadGuestLibrary],
  );

  const importGuestCommandsToCloud = React.useCallback(
    async (strategy: "inspect" | "skip" | "replace" | "rename") => {
      const payload = guestImportCandidates.map((c) => ({
        name: c.name,
        description: c.description,
        instructions: c.instructions,
        category: c.category,
        configuration: c.configuration,
        is_favorite: c.is_favorite,
        action_type: c.action_type,
      }));
      const res = await importCommands(payload, strategy);
      if (!res.requires_confirmation) {
        setGuestImportCandidates([]);
      }
      return res;
    },
    [guestImportCandidates, importCommands],
  );

  const markCommandExecutedLocal = React.useCallback(
    (cmd: SlashCommandItem) => {
      if (isAuthenticated) {
        // Optimistic bump in UI; authoritative increment already recorded in Supabase on backend!
        const now = new Date().toISOString();
        setCommands((prev) => {
          const next = prev.map((c) =>
            c.id === cmd.id
              ? { ...c, usage_count: (c.usage_count || 0) + 1, last_used_at: now }
              : c,
          );
          setSummary(computeUsageSummary(next));
          return next;
        });
      } else {
        recordGuestExecution(cmd.id);
        reloadGuestLibrary();
      }
    },
    [isAuthenticated, reloadGuestLibrary],
  );

  return {
    commands,
    summary,
    recentCommands,
    isLoading,
    error,
    storageMode,
    supabaseConfigured: authStatus.configured,
    supabaseConfigReason: authStatus.reason ?? null,
    user: authStatus.user ?? null,
    isAuthenticated,
    guestImportCandidates,
    dismissGuestImport: () => setGuestImportCandidates([]),
    importGuestCommandsToCloud,
    refreshCommands,
    login,
    signup,
    logout,
    createCommand,
    updateCommand,
    deleteCommand,
    duplicateCommand,
    toggleFavorite,
    previewCommand,
    exportCommands,
    importCommands,
    markCommandExecutedLocal,
  };
}
