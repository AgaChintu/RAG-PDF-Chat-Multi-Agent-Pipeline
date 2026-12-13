/**
 * Browser-side Supabase Auth token storage (anon + user JWT only — NEVER service-role key).
 */

import type { AuthUserInfo } from "@/types";

const AUTH_STORAGE_KEY = "rag-pdf-chat:supabase-auth-session";

export interface StoredAuthSession {
  accessToken: string;
  refreshToken: string | null;
  user: AuthUserInfo;
}

export function getStoredAuthSession(): StoredAuthSession | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = window.localStorage.getItem(AUTH_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<StoredAuthSession>;
    if (!parsed.accessToken || !parsed.user?.id) return null;
    return {
      accessToken: String(parsed.accessToken),
      refreshToken: parsed.refreshToken ? String(parsed.refreshToken) : null,
      user: parsed.user,
    };
  } catch {
    return null;
  }
}

export function setStoredAuthSession(session: StoredAuthSession): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(AUTH_STORAGE_KEY, JSON.stringify(session));
  } catch {
    /* ignore storage errors */
  }
}

export function clearStoredAuthSession(): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.removeItem(AUTH_STORAGE_KEY);
  } catch {
    /* ignore storage errors */
  }
}

export function getAuthHeaders(): Record<string, string> {
  const s = getStoredAuthSession();
  return s?.accessToken ? { Authorization: `Bearer ${s.accessToken}` } : {};
}
