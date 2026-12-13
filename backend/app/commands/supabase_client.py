"""Supabase Auth (GoTrue) + PostgreSQL PostgREST client for Custom Slash Commands.

All database operations forward the caller's verified Supabase JWT Bearer token
alongside ``apikey: SUPABASE_ANON_KEY``, ensuring PostgreSQL Row Level Security
(``auth.uid() = user_id``) enforces ownership inside the database engine.
Never sends or exposes ``SUPABASE_SERVICE_ROLE_KEY`` to browser responses.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

import httpx

from ..config import Settings, get_settings
from .defaults import BUILTIN_DEFAULT_COMMANDS
from .schemas import (
    AuthSessionResponse,
    AuthUserInfo,
    CommandConfiguration,
    CommandUsageSummary,
    SlashCommandItem,
)

logger = logging.getLogger(__name__)


class SupabaseConfigError(RuntimeError):
    """Raised when SUPABASE_URL or SUPABASE_ANON_KEY is missing."""


class SupabaseAuthError(RuntimeError):
    """Raised when Supabase Auth rejects credentials or an expired/invalid JWT."""


class SupabaseCommandConflictError(ValueError):
    """Raised when a duplicate command name exists for the user (SQLSTATE 23505)."""


class SupabaseUpstreamError(RuntimeError):
    """Raised on transient network or PostgREST errors."""


def validate_supabase_config(settings: Settings | None = None) -> tuple[bool, str | None]:
    cfg = settings or get_settings()
    url = (cfg.supabase_url or "").strip()
    anon = (cfg.supabase_anon_key or "").strip()
    if not url or not anon:
        return (
            False,
            "Supabase is not configured. Set SUPABASE_URL and SUPABASE_ANON_KEY in backend/.env "
            "and run supabase/migrations/001_create_custom_commands.sql.",
        )
    if not url.startswith(("https://", "http://")):
        return False, "SUPABASE_URL must start with https:// or http://."
    return True, None


class SupabaseCommandRepository:
    """Async/sync REST wrapper over Supabase GoTrue Auth + PostgREST ``custom_commands``."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def _base_config(self) -> tuple[str, str]:
        ok, reason = validate_supabase_config(self.settings)
        if not ok:
            raise SupabaseConfigError(reason or "Supabase is not configured.")
        return (
            str(self.settings.supabase_url).rstrip("/"),
            str(self.settings.supabase_anon_key).strip(),
        )

    @staticmethod
    def _parse_err_msg(resp: httpx.Response) -> str:
        try:
            data = resp.json()
            if isinstance(data, dict):
                return str(
                    data.get("error_description")
                    or data.get("msg")
                    or data.get("message")
                    or data.get("error")
                    or resp.text
                ).strip()
        except Exception:
            pass
        return resp.text.strip() or f"HTTP {resp.status_code}"

    def _auth_headers(self, access_token: str | None = None) -> dict[str, str]:
        _, anon = self._base_config()
        hdrs = {
            "apikey": anon,
            "Content-Type": "application/json",
        }
        if access_token:
            hdrs["Authorization"] = f"Bearer {access_token}"
        return hdrs

    def _rest_headers(
        self,
        access_token: str,
        *,
        prefer: str | None = None,
    ) -> dict[str, str]:
        _, anon = self._base_config()
        hdrs = {
            "apikey": anon,
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        if prefer:
            hdrs["Prefer"] = prefer
        return hdrs

    @staticmethod
    def _row_to_item(row: dict[str, Any]) -> SlashCommandItem:
        cfg_raw = row.get("configuration")
        if not isinstance(cfg_raw, dict):
            cfg_raw = {}
        return SlashCommandItem(
            id=str(row["id"]),
            user_id=str(row["user_id"]),
            name=str(row["name"]),
            description=str(row.get("description") or ""),
            instructions=str(row.get("instructions") or ""),
            category=row.get("category") or "Custom",
            configuration=CommandConfiguration.model_validate(cfg_raw),
            is_builtin=bool(row.get("is_builtin", False)),
            action_type=row.get("action_type") if row.get("action_type") in ("prompt", "export_chat") else "prompt",
            created_at=str(row.get("created_at") or ""),
            updated_at=str(row.get("updated_at") or ""),
            usage_count=int(row.get("usage_count") or 0),
            last_used_at=row.get("last_used_at"),
            is_favorite=bool(row.get("is_favorite", False)),
        )

    # ------------------------------------------------------------------
    # Authentication (GoTrue /auth/v1)
    # ------------------------------------------------------------------

    def sign_up(self, email: str, password: str) -> AuthSessionResponse:
        base_url, _ = self._base_config()
        try:
            with httpx.Client(timeout=15.0) as client:
                resp = client.post(
                    f"{base_url}/auth/v1/signup",
                    headers=self._auth_headers(),
                    json={"email": email, "password": password},
                )
        except httpx.HTTPError as exc:
            raise SupabaseUpstreamError("Unable to reach Supabase authentication service.") from exc

        if resp.status_code >= 400:
            msg = self._parse_err_msg(resp)
            if resp.status_code in (400, 401, 422):
                raise SupabaseAuthError(msg)
            raise SupabaseUpstreamError(f"Supabase signup error: {msg}")

        data = resp.json()
        user_raw = data.get("user") or data
        uid = str(user_raw.get("id") or "")
        if not uid:
            raise SupabaseAuthError("Supabase signup did not return a valid user identifier.")
        access_token = data.get("access_token")
        refresh_token = data.get("refresh_token")
        user_info = AuthUserInfo(id=uid, email=user_raw.get("email") or email)

        if access_token:
            # Best-effort seed default commands on first signup
            try:
                self.seed_defaults_if_empty(access_token, uid)
            except Exception as exc:
                logger.warning("Default command seeding after signup failed cleanly: %s", exc)
            return AuthSessionResponse(
                user=user_info,
                access_token=access_token,
                refresh_token=refresh_token,
                expires_in=data.get("expires_in"),
                email_confirmation_required=False,
                message="Account created and signed in with Supabase cloud sync.",
            )

        return AuthSessionResponse(
            user=user_info,
            access_token=None,
            refresh_token=None,
            email_confirmation_required=True,
            message="Account created. Please check your email to confirm before signing in.",
        )

    def sign_in(self, email: str, password: str) -> AuthSessionResponse:
        base_url, _ = self._base_config()
        try:
            with httpx.Client(timeout=15.0) as client:
                resp = client.post(
                    f"{base_url}/auth/v1/token?grant_type=password",
                    headers=self._auth_headers(),
                    json={"email": email, "password": password},
                )
        except httpx.HTTPError as exc:
            raise SupabaseUpstreamError("Unable to reach Supabase authentication service.") from exc

        if resp.status_code >= 400:
            msg = self._parse_err_msg(resp)
            if resp.status_code in (400, 401, 403, 422):
                raise SupabaseAuthError(msg or "Invalid email or password.")
            raise SupabaseUpstreamError(f"Supabase login error: {msg}")

        data = resp.json()
        user_raw = data.get("user") or {}
        uid = str(user_raw.get("id") or "")
        access_token = data.get("access_token")
        if not uid or not access_token:
            raise SupabaseAuthError("Supabase login response missing session token.")

        return AuthSessionResponse(
            user=AuthUserInfo(id=uid, email=user_raw.get("email") or email),
            access_token=access_token,
            refresh_token=data.get("refresh_token"),
            expires_in=data.get("expires_in"),
            message="Signed in to Supabase cloud sync.",
        )

    def refresh_session(self, refresh_token: str) -> AuthSessionResponse:
        base_url, _ = self._base_config()
        try:
            with httpx.Client(timeout=15.0) as client:
                resp = client.post(
                    f"{base_url}/auth/v1/token?grant_type=refresh_token",
                    headers=self._auth_headers(),
                    json={"refresh_token": refresh_token},
                )
        except httpx.HTTPError as exc:
            raise SupabaseUpstreamError("Unable to refresh Supabase session.") from exc

        if resp.status_code >= 400:
            raise SupabaseAuthError(self._parse_err_msg(resp) or "Session expired. Please sign in again.")

        data = resp.json()
        user_raw = data.get("user") or {}
        uid = str(user_raw.get("id") or "")
        access_token = data.get("access_token")
        if not uid or not access_token:
            raise SupabaseAuthError("Session refresh failed. Please sign in again.")
        return AuthSessionResponse(
            user=AuthUserInfo(id=uid, email=user_raw.get("email")),
            access_token=access_token,
            refresh_token=data.get("refresh_token") or refresh_token,
            expires_in=data.get("expires_in"),
            message="Session refreshed.",
        )

    def sign_out(self, access_token: str) -> None:
        base_url, _ = self._base_config()
        try:
            with httpx.Client(timeout=10.0) as client:
                client.post(
                    f"{base_url}/auth/v1/logout",
                    headers=self._auth_headers(access_token),
                )
        except httpx.HTTPError:
            pass

    def verify_user(self, access_token: str) -> AuthUserInfo:
        """Server-verified identity check against Supabase Auth ``/auth/v1/user``."""
        base_url, _ = self._base_config()
        token = (access_token or "").strip()
        if not token:
            raise SupabaseAuthError("Missing authorization token.")
        try:
            with httpx.Client(timeout=12.0) as client:
                resp = client.get(
                    f"{base_url}/auth/v1/user",
                    headers=self._auth_headers(token),
                )
        except httpx.HTTPError as exc:
            raise SupabaseUpstreamError("Unable to verify Supabase user token.") from exc

        if resp.status_code >= 400:
            raise SupabaseAuthError("Authentication expired or invalid. Please sign in again.")
        data = resp.json()
        uid = str(data.get("id") or "")
        if not uid:
            raise SupabaseAuthError("Invalid Supabase user payload.")
        return AuthUserInfo(id=uid, email=data.get("email"))

    # ------------------------------------------------------------------
    # CRUD on PostgreSQL `public.custom_commands` via PostgREST + RLS
    # ------------------------------------------------------------------

    def _raise_for_postgrest(self, resp: httpx.Response, context: str) -> None:
        if resp.status_code < 400:
            return
        msg = self._parse_err_msg(resp)
        if resp.status_code in (401, 403):
            raise SupabaseAuthError("Authentication expired or unauthorized access.")
        if resp.status_code == 409 or "duplicate key" in msg.lower() or "23505" in msg:
            raise SupabaseCommandConflictError("A command with this name already exists.")
        raise SupabaseUpstreamError(f"Supabase {context} failed ({resp.status_code}): {msg}")

    def list_commands(
        self,
        *,
        access_token: str,
        user_id: str,
        q: str | None = None,
        category: str | None = None,
        favorites_only: bool = False,
        seed_if_empty: bool = False,
    ) -> tuple[list[SlashCommandItem], CommandUsageSummary]:
        base_url, _ = self._base_config()
        params = {
            "select": "*",
            "user_id": f"eq.{user_id}",
            "order": "is_favorite.desc,usage_count.desc,name.asc",
        }
        try:
            with httpx.Client(timeout=15.0) as client:
                resp = client.get(
                    f"{base_url}/rest/v1/custom_commands",
                    headers=self._rest_headers(access_token),
                    params=params,
                )
        except httpx.HTTPError as exc:
            raise SupabaseUpstreamError("Failed to connect to Supabase database.") from exc

        self._raise_for_postgrest(resp, "list_commands")
        rows = resp.json()
        if not isinstance(rows, list):
            rows = []

        if seed_if_empty and len(rows) == 0:
            rows = self.seed_defaults_if_empty(access_token, user_id)

        all_items = [self._row_to_item(r) for r in rows]
        recent_sorted = sorted(
            [c for c in all_items if c.last_used_at],
            key=lambda c: c.last_used_at or "",
            reverse=True,
        )
        most_sorted = sorted(
            [c for c in all_items if c.usage_count > 0],
            key=lambda c: (-c.usage_count, c.name),
        )
        summary = CommandUsageSummary(
            total_commands=len(all_items),
            total_executions=sum(c.usage_count for c in all_items),
            favorite_count=sum(1 for c in all_items if c.is_favorite),
            recently_used_ids=[c.id for c in recent_sorted[:6]],
            most_used_ids=[c.id for c in most_sorted[:6]],
        )

        filtered = all_items
        if favorites_only:
            filtered = [c for c in filtered if c.is_favorite]
        if category and category.strip() and category.strip().lower() != "all":
            cat_l = category.strip().lower()
            filtered = [c for c in filtered if c.category.lower() == cat_l]
        if q and q.strip():
            ql = q.strip().lower()
            filtered = [
                c
                for c in filtered
                if ql in c.name.lower() or ql in c.description.lower() or ql in c.category.lower()
            ]
        return filtered, summary

    def seed_defaults_if_empty(
        self, access_token: str, user_id: str
    ) -> list[dict[str, Any]]:
        base_url, _ = self._base_config()
        payload = [
            {
                "user_id": user_id,
                "name": item["name"],
                "description": item["description"],
                "instructions": item["instructions"],
                "category": item["category"],
                "configuration": item["configuration"],
                "is_builtin": bool(item.get("is_builtin", True)),
                "action_type": item.get("action_type", "prompt"),
                "is_favorite": False,
                "usage_count": 0,
            }
            for item in BUILTIN_DEFAULT_COMMANDS
        ]
        try:
            with httpx.Client(timeout=15.0) as client:
                resp = client.post(
                    f"{base_url}/rest/v1/custom_commands?on_conflict=user_id,name",
                    headers=self._rest_headers(
                        access_token,
                        prefer="resolution=ignore-duplicates,return=representation",
                    ),
                    json=payload,
                )
        except httpx.HTTPError as exc:
            raise SupabaseUpstreamError("Failed seeding default commands in Supabase.") from exc

        self._raise_for_postgrest(resp, "seed_defaults")
        rows = resp.json()
        return rows if isinstance(rows, list) else []

    def get_by_id(self, *, access_token: str, user_id: str, command_id: str) -> SlashCommandItem | None:
        base_url, _ = self._base_config()
        try:
            with httpx.Client(timeout=12.0) as client:
                resp = client.get(
                    f"{base_url}/rest/v1/custom_commands",
                    headers=self._rest_headers(access_token),
                    params={"select": "*", "user_id": f"eq.{user_id}", "id": f"eq.{command_id}", "limit": "1"},
                )
        except httpx.HTTPError as exc:
            raise SupabaseUpstreamError("Failed querying command in Supabase.") from exc
        self._raise_for_postgrest(resp, "get_by_id")
        rows = resp.json()
        if isinstance(rows, list) and rows:
            return self._row_to_item(rows[0])
        return None

    def get_by_name(self, *, access_token: str, user_id: str, name: str) -> SlashCommandItem | None:
        base_url, _ = self._base_config()
        try:
            with httpx.Client(timeout=12.0) as client:
                resp = client.get(
                    f"{base_url}/rest/v1/custom_commands",
                    headers=self._rest_headers(access_token),
                    params={
                        "select": "*",
                        "user_id": f"eq.{user_id}",
                        "name": f"eq.{name.strip().lower()}",
                        "limit": "1",
                    },
                )
        except httpx.HTTPError as exc:
            raise SupabaseUpstreamError("Failed querying command by name in Supabase.") from exc
        self._raise_for_postgrest(resp, "get_by_name")
        rows = resp.json()
        if isinstance(rows, list) and rows:
            return self._row_to_item(rows[0])
        return None

    def create_command(
        self,
        *,
        access_token: str,
        user_id: str,
        name: str,
        description: str,
        instructions: str,
        category: str,
        configuration: CommandConfiguration,
        is_favorite: bool = False,
        action_type: str = "prompt",
    ) -> SlashCommandItem:
        base_url, _ = self._base_config()
        row_payload = {
            "user_id": user_id,
            "name": name.lower(),
            "description": description,
            "instructions": instructions,
            "category": category,
            "configuration": configuration.model_dump(),
            "is_favorite": bool(is_favorite),
            "is_builtin": False,
            "action_type": action_type,
        }
        try:
            with httpx.Client(timeout=15.0) as client:
                resp = client.post(
                    f"{base_url}/rest/v1/custom_commands",
                    headers=self._rest_headers(access_token, prefer="return=representation"),
                    json=row_payload,
                )
        except httpx.HTTPError as exc:
            raise SupabaseUpstreamError("Failed creating command in Supabase.") from exc
        self._raise_for_postgrest(resp, "create_command")
        rows = resp.json()
        if not isinstance(rows, list) or not rows:
            raise SupabaseUpstreamError("Supabase create_command returned an empty result.")
        return self._row_to_item(rows[0])

    def update_command(
        self,
        *,
        access_token: str,
        user_id: str,
        command_id: str,
        name: str | None = None,
        description: str | None = None,
        instructions: str | None = None,
        category: str | None = None,
        configuration: CommandConfiguration | None = None,
        is_favorite: bool | None = None,
    ) -> SlashCommandItem | None:
        base_url, _ = self._base_config()
        patch_data: dict[str, Any] = {}
        if name is not None:
            patch_data["name"] = name.lower()
        if description is not None:
            patch_data["description"] = description
        if instructions is not None:
            patch_data["instructions"] = instructions
        if category is not None:
            patch_data["category"] = category
        if configuration is not None:
            patch_data["configuration"] = configuration.model_dump()
        if is_favorite is not None:
            patch_data["is_favorite"] = bool(is_favorite)

        if not patch_data:
            return self.get_by_id(access_token=access_token, user_id=user_id, command_id=command_id)

        try:
            with httpx.Client(timeout=15.0) as client:
                resp = client.patch(
                    f"{base_url}/rest/v1/custom_commands",
                    headers=self._rest_headers(access_token, prefer="return=representation"),
                    params={"user_id": f"eq.{user_id}", "id": f"eq.{command_id}"},
                    json=patch_data,
                )
        except httpx.HTTPError as exc:
            raise SupabaseUpstreamError("Failed updating command in Supabase.") from exc
        self._raise_for_postgrest(resp, "update_command")
        rows = resp.json()
        if isinstance(rows, list) and rows:
            return self._row_to_item(rows[0])
        return None

    def delete_command(self, *, access_token: str, user_id: str, command_id: str) -> bool:
        base_url, _ = self._base_config()
        try:
            with httpx.Client(timeout=15.0) as client:
                resp = client.delete(
                    f"{base_url}/rest/v1/custom_commands",
                    headers=self._rest_headers(access_token, prefer="return=representation"),
                    params={"user_id": f"eq.{user_id}", "id": f"eq.{command_id}"},
                )
        except httpx.HTTPError as exc:
            raise SupabaseUpstreamError("Failed deleting command in Supabase.") from exc
        self._raise_for_postgrest(resp, "delete_command")
        rows = resp.json()
        return isinstance(rows, list) and len(rows) > 0

    def record_execution(self, *, access_token: str, user_id: str, command_id: str) -> SlashCommandItem | None:
        current = self.get_by_id(access_token=access_token, user_id=user_id, command_id=command_id)
        if current is None:
            return None
        base_url, _ = self._base_config()
        now = datetime.now(timezone.utc).isoformat()
        try:
            with httpx.Client(timeout=12.0) as client:
                resp = client.patch(
                    f"{base_url}/rest/v1/custom_commands",
                    headers=self._rest_headers(access_token, prefer="return=representation"),
                    params={"user_id": f"eq.{user_id}", "id": f"eq.{command_id}"},
                    json={
                        "usage_count": current.usage_count + 1,
                        "last_used_at": now,
                    },
                )
        except httpx.HTTPError as exc:
            logger.debug("Usage update skipped cleanly on transient error: %s", exc)
            return current
        if resp.status_code >= 400:
            return current
        rows = resp.json()
        if isinstance(rows, list) and rows:
            return self._row_to_item(rows[0])
        return current
