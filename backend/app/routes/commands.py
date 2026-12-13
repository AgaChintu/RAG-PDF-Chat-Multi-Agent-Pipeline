"""Custom Slash Command Management, Import/Export & Preview Routes (Supabase PostgreSQL + RLS)."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response

from ..commands import (
    AuthUserInfo,
    CommandListResponse,
    CommandPreviewRequest,
    CommandPreviewResponse,
    CommandsExportBundle,
    CreateCommandRequest,
    DuplicateCommandRequest,
    ExportableCommandPayload,
    ImportCommandItemResult,
    ImportCommandsRequest,
    ImportCommandsResponse,
    SlashCommandItem,
    SupabaseAuthError,
    SupabaseCommandConflictError,
    SupabaseCommandRepository,
    SupabaseConfigError,
    SupabaseUpstreamError,
    UpdateCommandRequest,
    normalize_and_validate_command_name,
    preview_command,
    validate_import_entry,
)

router = APIRouter(tags=["Commands"])


def _extract_bearer(authorization: str | None) -> str:
    raw = (authorization or "").strip()
    if raw.lower().startswith("bearer "):
        return raw[7:].strip()
    return ""


def _repo() -> SupabaseCommandRepository:
    return SupabaseCommandRepository()


def require_supabase_auth(
    authorization: Annotated[str | None, Header()] = None,
) -> tuple[AuthUserInfo, str]:
    """Server-side JWT verification deriving immutable ``user.id`` from Supabase Auth."""
    token = _extract_bearer(authorization)
    if not token:
        raise HTTPException(
            status_code=401,
            detail="Sign in with Supabase Auth to access cloud slash commands.",
        )
    try:
        user = _repo().verify_user(token)
        return user, token
    except SupabaseConfigError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except SupabaseAuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except SupabaseUpstreamError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/commands/preview", response_model=CommandPreviewResponse)
@router.post("/api/commands/preview", response_model=CommandPreviewResponse)
async def preview_command_prompt(payload: CommandPreviewRequest) -> CommandPreviewResponse:
    """Safely preview assembled command structure (works for both Cloud & Guest mode)."""
    try:
        return preview_command(payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/commands/export")
@router.get("/api/commands/export")
async def export_commands_json(
    auth: Annotated[tuple[AuthUserInfo, str], Depends(require_supabase_auth)],
) -> Response:
    """Export authenticated user's Supabase command library as downloadable JSON."""
    user, token = auth
    try:
        items, _ = _repo().list_commands(access_token=token, user_id=user.id)
    except SupabaseConfigError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except SupabaseAuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except SupabaseUpstreamError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    bundle = CommandsExportBundle(
        exported_at=datetime.now(timezone.utc).isoformat(),
        commands=[
            ExportableCommandPayload(
                name=item.name,
                description=item.description,
                instructions=item.instructions,
                category=item.category,
                configuration=item.configuration,
                is_favorite=item.is_favorite,
                action_type=item.action_type,
            )
            for item in items
        ],
    )
    payload_bytes = json.dumps(bundle.model_dump(), indent=2, ensure_ascii=False).encode("utf-8")
    return Response(
        content=payload_bytes,
        media_type="application/json",
        headers={
            "Content-Disposition": 'attachment; filename="custom-slash-commands.json"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )


@router.post("/commands/import", response_model=ImportCommandsResponse)
@router.post("/api/commands/import", response_model=ImportCommandsResponse)
async def import_commands_json(
    payload: ImportCommandsRequest,
    auth: Annotated[tuple[AuthUserInfo, str], Depends(require_supabase_auth)],
) -> ImportCommandsResponse:
    """Validate and import multiple JSON commands into Supabase with conflict handling."""
    user, token = auth
    repo = _repo()
    try:
        existing_items, _ = repo.list_commands(access_token=token, user_id=user.id)
    except SupabaseConfigError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except SupabaseAuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except SupabaseUpstreamError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    existing_by_name = {c.name.lower(): c for c in existing_items}
    parsed_valid: list[ExportableCommandPayload] = []
    results: list[ImportCommandItemResult] = []
    conflicts: list[str] = []
    invalid_count = 0

    for raw in payload.commands:
        raw_name = str(raw.get("name") or "(unnamed)") if isinstance(raw, dict) else "(invalid)"
        try:
            validated = validate_import_entry(raw)
        except ValueError as exc:
            invalid_count += 1
            results.append(
                ImportCommandItemResult(name=raw_name, status="invalid", reason=str(exc))
            )
            continue

        if validated.name.lower() in existing_by_name:
            conflicts.append(validated.name)
            if payload.duplicate_strategy == "inspect":
                results.append(
                    ImportCommandItemResult(
                        name=validated.name,
                        status="duplicate_conflict",
                        reason="Command name already exists in cloud library.",
                    )
                )
                continue
        parsed_valid.append(validated)

    if payload.duplicate_strategy == "inspect" and conflicts:
        return ImportCommandsResponse(
            requires_confirmation=True,
            total_submitted=len(payload.commands),
            conflict_names=list(dict.fromkeys(conflicts)),
            invalid_count=invalid_count,
            results=results,
            commands=existing_items,
        )

    created_count = replaced_count = renamed_count = skipped_count = 0
    for item in parsed_valid:
        key = item.name.lower()
        existing_cmd = existing_by_name.get(key)
        try:
            if existing_cmd is not None:
                if payload.duplicate_strategy == "skip":
                    skipped_count += 1
                    results.append(
                        ImportCommandItemResult(
                            name=item.name,
                            status="skipped",
                            reason="Skipped duplicate command.",
                        )
                    )
                    continue
                if payload.duplicate_strategy == "replace":
                    updated = repo.update_command(
                        access_token=token,
                        user_id=user.id,
                        command_id=existing_cmd.id,
                        description=item.description,
                        instructions=item.instructions,
                        category=item.category,
                        configuration=item.configuration,
                        is_favorite=item.is_favorite,
                    )
                    if updated:
                        existing_by_name[key] = updated
                    replaced_count += 1
                    results.append(
                        ImportCommandItemResult(
                            name=item.name,
                            final_name=item.name,
                            status="replaced",
                        )
                    )
                    continue
                # rename strategy
                suffix = 1
                candidate = f"{item.name}-imported"
                while candidate.lower() in existing_by_name:
                    suffix += 1
                    candidate = f"{item.name}-imported-{suffix}"
                created = repo.create_command(
                    access_token=token,
                    user_id=user.id,
                    name=candidate,
                    description=item.description,
                    instructions=item.instructions,
                    category=item.category,
                    configuration=item.configuration,
                    is_favorite=item.is_favorite,
                    action_type=item.action_type,
                )
                existing_by_name[created.name.lower()] = created
                renamed_count += 1
                results.append(
                    ImportCommandItemResult(
                        name=item.name,
                        final_name=created.name,
                        status="renamed",
                    )
                )
                continue

            created = repo.create_command(
                access_token=token,
                user_id=user.id,
                name=item.name,
                description=item.description,
                instructions=item.instructions,
                category=item.category,
                configuration=item.configuration,
                is_favorite=item.is_favorite,
                action_type=item.action_type,
            )
            existing_by_name[created.name.lower()] = created
            created_count += 1
            results.append(
                ImportCommandItemResult(name=item.name, final_name=item.name, status="created")
            )
        except Exception as exc:
            invalid_count += 1
            results.append(
                ImportCommandItemResult(name=item.name, status="invalid", reason=str(exc))
            )

    refreshed, _ = repo.list_commands(access_token=token, user_id=user.id)
    return ImportCommandsResponse(
        requires_confirmation=False,
        total_submitted=len(payload.commands),
        created_count=created_count,
        replaced_count=replaced_count,
        renamed_count=renamed_count,
        skipped_count=skipped_count,
        conflict_names=list(dict.fromkeys(conflicts)),
        invalid_count=invalid_count,
        results=results,
        commands=refreshed,
    )


@router.post("/commands/seed-defaults", response_model=CommandListResponse)
@router.post("/api/commands/seed-defaults", response_model=CommandListResponse)
async def seed_default_commands(
    auth: Annotated[tuple[AuthUserInfo, str], Depends(require_supabase_auth)],
) -> CommandListResponse:
    """Idempotently seed editable built-in commands into user's Supabase library."""
    user, token = auth
    repo = _repo()
    try:
        repo.seed_defaults_if_empty(token, user.id)
        cmds, summary = repo.list_commands(access_token=token, user_id=user.id)
        return CommandListResponse(commands=cmds, summary=summary)
    except SupabaseConfigError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except SupabaseAuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except SupabaseUpstreamError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.get("/commands", response_model=CommandListResponse)
@router.get("/api/commands", response_model=CommandListResponse)
async def list_commands(
    auth: Annotated[tuple[AuthUserInfo, str], Depends(require_supabase_auth)],
    q: str | None = Query(default=None),
    category: str | None = Query(default=None),
    favorites_only: bool = Query(default=False),
    seed_if_empty: bool = Query(default=False),
) -> CommandListResponse:
    """List authenticated user's Supabase custom slash commands + analytics."""
    user, token = auth
    try:
        cmds, summary = _repo().list_commands(
            access_token=token,
            user_id=user.id,
            q=q,
            category=category,
            favorites_only=favorites_only,
            seed_if_empty=seed_if_empty,
        )
        return CommandListResponse(commands=cmds, summary=summary)
    except SupabaseConfigError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except SupabaseAuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except SupabaseUpstreamError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/commands", response_model=SlashCommandItem)
@router.post("/api/commands", response_model=SlashCommandItem)
async def create_command(
    payload: CreateCommandRequest,
    auth: Annotated[tuple[AuthUserInfo, str], Depends(require_supabase_auth)],
) -> SlashCommandItem:
    """Create and persist a new custom slash command in Supabase PostgreSQL."""
    user, token = auth
    try:
        return _repo().create_command(
            access_token=token,
            user_id=user.id,
            name=payload.name,
            description=payload.description,
            instructions=payload.instructions,
            category=payload.category,
            configuration=payload.configuration,
            is_favorite=payload.is_favorite,
        )
    except SupabaseCommandConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except SupabaseConfigError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except SupabaseAuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except SupabaseUpstreamError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.put("/commands/{command_id}", response_model=SlashCommandItem)
@router.put("/api/commands/{command_id}", response_model=SlashCommandItem)
async def update_command(
    command_id: str,
    payload: UpdateCommandRequest,
    auth: Annotated[tuple[AuthUserInfo, str], Depends(require_supabase_auth)],
) -> SlashCommandItem:
    """Update an existing custom slash command owned by the authenticated user."""
    user, token = auth
    try:
        updated = _repo().update_command(
            access_token=token,
            user_id=user.id,
            command_id=command_id,
            name=payload.name,
            description=payload.description,
            instructions=payload.instructions,
            category=payload.category,
            configuration=payload.configuration,
            is_favorite=payload.is_favorite,
        )
    except SupabaseCommandConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except SupabaseConfigError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except SupabaseAuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except SupabaseUpstreamError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    if updated is None:
        raise HTTPException(status_code=404, detail="Command not found or not owned by user.")
    return updated


@router.delete("/commands/{command_id}")
@router.delete("/api/commands/{command_id}")
async def delete_command(
    command_id: str,
    auth: Annotated[tuple[AuthUserInfo, str], Depends(require_supabase_auth)],
) -> dict[str, str | bool]:
    """Delete a custom slash command permanently from Supabase PostgreSQL."""
    user, token = auth
    try:
        deleted = _repo().delete_command(access_token=token, user_id=user.id, command_id=command_id)
    except SupabaseConfigError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except SupabaseAuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except SupabaseUpstreamError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    if not deleted:
        raise HTTPException(status_code=404, detail="Command not found or not owned by user.")
    return {"deleted": True, "id": command_id}


@router.post("/commands/{command_id}/duplicate", response_model=SlashCommandItem)
@router.post("/api/commands/{command_id}/duplicate", response_model=SlashCommandItem)
async def duplicate_command(
    command_id: str,
    auth: Annotated[tuple[AuthUserInfo, str], Depends(require_supabase_auth)],
    payload: DuplicateCommandRequest | None = None,
) -> SlashCommandItem:
    """Duplicate an existing command with a safe unique name."""
    user, token = auth
    repo = _repo()
    try:
        existing_list, _ = repo.list_commands(access_token=token, user_id=user.id)
        src = next((c for c in existing_list if c.id == command_id), None)
        if src is None:
            raise HTTPException(status_code=404, detail="Command not found.")

        names_taken = {c.name.lower() for c in existing_list}
        if payload and payload.new_name:
            target_name = normalize_and_validate_command_name(payload.new_name)
            if target_name.lower() in names_taken:
                raise HTTPException(status_code=409, detail=f"Command '{target_name}' already exists.")
        else:
            target_name = f"{src.name}-copy"
            suffix = 1
            while target_name.lower() in names_taken:
                suffix += 1
                target_name = f"{src.name}-copy-{suffix}"

        return repo.create_command(
            access_token=token,
            user_id=user.id,
            name=target_name,
            description=src.description,
            instructions=src.instructions,
            category=src.category,
            configuration=src.configuration,
            is_favorite=False,
            action_type=src.action_type,
        )
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except SupabaseCommandConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except SupabaseConfigError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except SupabaseAuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except SupabaseUpstreamError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/commands/{command_id}/favorite", response_model=SlashCommandItem)
@router.post("/api/commands/{command_id}/favorite", response_model=SlashCommandItem)
async def toggle_command_favorite(
    command_id: str,
    auth: Annotated[tuple[AuthUserInfo, str], Depends(require_supabase_auth)],
) -> SlashCommandItem:
    """Toggle favorite status for an authenticated user's command."""
    user, token = auth
    repo = _repo()
    try:
        cur = repo.get_by_id(access_token=token, user_id=user.id, command_id=command_id)
        if cur is None:
            raise HTTPException(status_code=404, detail="Command not found.")
        updated = repo.update_command(
            access_token=token,
            user_id=user.id,
            command_id=command_id,
            is_favorite=not cur.is_favorite,
        )
        if updated is None:
            raise HTTPException(status_code=404, detail="Command not found.")
        return updated
    except HTTPException:
        raise
    except SupabaseConfigError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except SupabaseAuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except SupabaseUpstreamError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
