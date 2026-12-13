"""Supabase Authentication Routes (Email/Password Sign Up, Login, Refresh, Logout, Status)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Header, HTTPException

from ..commands import (
    AuthCredentialsRequest,
    AuthRefreshRequest,
    AuthSessionResponse,
    AuthStatusResponse,
    AuthUserInfo,
    SupabaseAuthError,
    SupabaseCommandRepository,
    SupabaseConfigError,
    SupabaseUpstreamError,
    validate_supabase_config,
)

router = APIRouter(tags=["Auth"])


def _extract_bearer(authorization: str | None) -> str:
    raw = (authorization or "").strip()
    if raw.lower().startswith("bearer "):
        return raw[7:].strip()
    return ""


def _repo() -> SupabaseCommandRepository:
    return SupabaseCommandRepository()


@router.get("/auth/status", response_model=AuthStatusResponse)
@router.get("/api/auth/status", response_model=AuthStatusResponse)
async def get_auth_status(
    authorization: Annotated[str | None, Header()] = None,
) -> AuthStatusResponse:
    """Return Supabase readiness status and verify current JWT if sent."""
    configured, reason = validate_supabase_config()
    if not configured:
        return AuthStatusResponse(configured=False, reason=reason, authenticated=False, user=None)

    token = _extract_bearer(authorization)
    if not token:
        return AuthStatusResponse(configured=True, reason=None, authenticated=False, user=None)

    try:
        user = _repo().verify_user(token)
        return AuthStatusResponse(configured=True, reason=None, authenticated=True, user=user)
    except SupabaseAuthError:
        return AuthStatusResponse(configured=True, reason=None, authenticated=False, user=None)
    except SupabaseUpstreamError as exc:
        return AuthStatusResponse(configured=True, reason=str(exc), authenticated=False, user=None)


@router.post("/auth/signup", response_model=AuthSessionResponse)
@router.post("/api/auth/signup", response_model=AuthSessionResponse)
async def sign_up(payload: AuthCredentialsRequest) -> AuthSessionResponse:
    """Register a new user in Supabase Auth and seed default commands when active."""
    try:
        return _repo().sign_up(payload.email, payload.password)
    except SupabaseConfigError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except SupabaseAuthError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except SupabaseUpstreamError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/auth/login", response_model=AuthSessionResponse)
@router.post("/api/auth/login", response_model=AuthSessionResponse)
async def login(payload: AuthCredentialsRequest) -> AuthSessionResponse:
    """Authenticate an existing Supabase user via email and password."""
    try:
        return _repo().sign_in(payload.email, payload.password)
    except SupabaseConfigError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except SupabaseAuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except SupabaseUpstreamError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/auth/refresh", response_model=AuthSessionResponse)
@router.post("/api/auth/refresh", response_model=AuthSessionResponse)
async def refresh_session(payload: AuthRefreshRequest) -> AuthSessionResponse:
    """Refresh an active Supabase JWT session."""
    try:
        return _repo().refresh_session(payload.refresh_token)
    except SupabaseConfigError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except SupabaseAuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except SupabaseUpstreamError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/auth/logout")
@router.post("/api/auth/logout")
async def logout(
    authorization: Annotated[str | None, Header()] = None,
) -> dict[str, bool]:
    """Revoke Supabase session when configured."""
    token = _extract_bearer(authorization)
    if token:
        configured, _ = validate_supabase_config()
        if configured:
            _repo().sign_out(token)
    return {"ok": True}


@router.get("/auth/me", response_model=AuthUserInfo)
@router.get("/api/auth/me", response_model=AuthUserInfo)
async def get_current_user(
    authorization: Annotated[str | None, Header()] = None,
) -> AuthUserInfo:
    """Return server-verified authenticated user profile."""
    token = _extract_bearer(authorization)
    if not token:
        raise HTTPException(status_code=401, detail="Authentication required.")
    try:
        return _repo().verify_user(token)
    except SupabaseConfigError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except SupabaseAuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except SupabaseUpstreamError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
