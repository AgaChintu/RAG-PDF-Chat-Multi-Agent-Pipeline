"""Pydantic schemas for the Custom Slash Command System & Supabase Auth."""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

COMMAND_CATEGORIES = (
    "General",
    "RAG",
    "Document Analysis",
    "Programming",
    "Research",
    "Writing",
    "Data Analysis",
    "Education",
    "Custom",
)

CommandCategory = Literal[
    "General",
    "RAG",
    "Document Analysis",
    "Programming",
    "Research",
    "Writing",
    "Data Analysis",
    "Education",
    "Custom",
]

COMMAND_NAME_RE = re.compile(r"^/[a-z0-9]+(?:-[a-z0-9]+)*$")
RESERVED_COMMAND_NAMES = {"/new", "/manage"}
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def normalize_and_validate_command_name(raw_name: str, *, allow_reserved: bool = False) -> str:
    """Normalize and validate slash command name rules strictly."""
    name = (raw_name or "").strip().lower()
    if not name.startswith("/"):
        raise ValueError("Command name must start with '/'.")
    if " " in name or "\t" in name or "\n" in name:
        raise ValueError("Command name must not contain spaces.")
    if len(name) < 2 or len(name) > 48:
        raise ValueError("Command name must be between 2 and 48 characters.")
    if not COMMAND_NAME_RE.match(name):
        raise ValueError(
            "Command name may only contain lowercase letters, numbers, and single hyphens after '/' (e.g. '/code-review')."
        )
    if not allow_reserved and name in RESERVED_COMMAND_NAMES:
        raise ValueError(f"'{name}' is a reserved system shortcut and cannot be overwritten.")
    return name


def sanitize_text_field(value: str, max_len: int) -> str:
    cleaned = _CONTROL_CHARS_RE.sub("", value or "").strip()
    if len(cleaned) > max_len:
        cleaned = cleaned[:max_len]
    return cleaned


class CommandConfiguration(BaseModel):
    """Optional behavioral settings for a custom slash command."""

    include_uploaded_docs: bool = True
    use_conversation_history: bool = True
    include_citations: bool = True
    enable_web_search: bool = False
    structured_output: bool = False
    preferred_language: str | None = Field(default=None, max_length=64)
    preferred_format: str | None = Field(default=None, max_length=64)
    required_variables: list[str] = Field(default_factory=list)
    optional_variables: list[str] = Field(default_factory=list)

    @field_validator("preferred_language", "preferred_format", mode="before")
    @classmethod
    def _clean_optional_str(cls, v: Any) -> str | None:
        if v is None:
            return None
        s = sanitize_text_field(str(v), 64)
        return s or None

    @field_validator("required_variables", "optional_variables", mode="before")
    @classmethod
    def _clean_var_list(cls, v: Any) -> list[str]:
        if not v:
            return []
        if isinstance(v, str):
            v = [p.strip() for p in v.split(",")]
        out: list[str] = []
        seen: set[str] = set()
        for item in v:
            var = re.sub(r"[^a-zA-Z0-9_]", "", str(item).strip())
            if var and var.lower() not in seen:
                seen.add(var.lower())
                out.append(var)
        return out[:12]


class SlashCommandItem(BaseModel):
    """Persistent slash command entity stored in Supabase PostgreSQL ``custom_commands``."""

    id: str
    user_id: str
    name: str
    description: str
    instructions: str
    category: CommandCategory = "Custom"
    configuration: CommandConfiguration = Field(default_factory=CommandConfiguration)
    is_builtin: bool = False
    action_type: Literal["prompt", "export_chat"] = "prompt"
    created_at: str
    updated_at: str
    usage_count: int = 0
    last_used_at: str | None = None
    is_favorite: bool = False


class CreateCommandRequest(BaseModel):
    """Payload to create a new custom slash command."""

    name: str = Field(..., min_length=2, max_length=48)
    description: str = Field(..., min_length=3, max_length=280)
    instructions: str = Field(..., min_length=5, max_length=8000)
    category: CommandCategory = "Custom"
    configuration: CommandConfiguration = Field(default_factory=CommandConfiguration)
    is_favorite: bool = False

    @field_validator("name")
    @classmethod
    def _validate_name(cls, v: str) -> str:
        return normalize_and_validate_command_name(v)

    @field_validator("description")
    @classmethod
    def _validate_desc(cls, v: str) -> str:
        cleaned = sanitize_text_field(v, 280)
        if len(cleaned) < 3:
            raise ValueError("Command description must be at least 3 characters.")
        return cleaned

    @field_validator("instructions")
    @classmethod
    def _validate_instr(cls, v: str) -> str:
        cleaned = sanitize_text_field(v, 8000)
        if len(cleaned) < 5:
            raise ValueError("Command instructions must be at least 5 characters.")
        return cleaned


class UpdateCommandRequest(BaseModel):
    """Payload to update an existing slash command."""

    name: str | None = Field(default=None, min_length=2, max_length=48)
    description: str | None = Field(default=None, min_length=3, max_length=280)
    instructions: str | None = Field(default=None, min_length=5, max_length=8000)
    category: CommandCategory | None = None
    configuration: CommandConfiguration | None = None
    is_favorite: bool | None = None

    @field_validator("name")
    @classmethod
    def _validate_name(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return normalize_and_validate_command_name(v)

    @field_validator("description")
    @classmethod
    def _validate_desc(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = sanitize_text_field(v, 280)
        if len(cleaned) < 3:
            raise ValueError("Command description must be at least 3 characters.")
        return cleaned

    @field_validator("instructions")
    @classmethod
    def _validate_instr(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = sanitize_text_field(v, 8000)
        if len(cleaned) < 5:
            raise ValueError("Command instructions must be at least 5 characters.")
        return cleaned


class CommandUsageSummary(BaseModel):
    """Aggregated usage analytics for the command manager."""

    total_commands: int = 0
    total_executions: int = 0
    favorite_count: int = 0
    recently_used_ids: list[str] = Field(default_factory=list)
    most_used_ids: list[str] = Field(default_factory=list)


class CommandListResponse(BaseModel):
    """Response listing saved commands plus usage summary."""

    commands: list[SlashCommandItem] = Field(default_factory=list)
    summary: CommandUsageSummary = Field(default_factory=CommandUsageSummary)


class DuplicateCommandRequest(BaseModel):
    """Optional custom name override when duplicating a command."""

    new_name: str | None = None


class CommandPreviewRequest(BaseModel):
    """Inputs for previewing an assembled command prompt safely."""

    name: str = Field(..., min_length=2, max_length=48)
    description: str = Field(default="", max_length=280)
    instructions: str = Field(..., min_length=1, max_length=8000)
    category: CommandCategory = "Custom"
    configuration: CommandConfiguration = Field(default_factory=CommandConfiguration)
    sample_input: str = Field(default="", max_length=1500)
    variable_values: dict[str, str] = Field(default_factory=dict)
    document_names: list[str] = Field(default_factory=list)


class CommandPreviewResponse(BaseModel):
    """Safe preview showing how custom instructions + inputs combine before execution."""

    command_name: str
    description: str
    category: CommandCategory
    detected_variables: list[str] = Field(default_factory=list)
    missing_required_variables: list[str] = Field(default_factory=list)
    configuration_summary: list[str] = Field(default_factory=list)
    assembled_prompt: str


class ExportableCommandPayload(BaseModel):
    """Portable command definition schema for JSON export/import."""

    name: str
    description: str
    instructions: str
    category: CommandCategory = "Custom"
    configuration: CommandConfiguration = Field(default_factory=CommandConfiguration)
    is_favorite: bool = False
    action_type: Literal["prompt", "export_chat"] = "prompt"


class CommandsExportBundle(BaseModel):
    """JSON export container for user slash commands."""

    schema_version: str = "1.0"
    exported_at: str
    commands: list[ExportableCommandPayload] = Field(default_factory=list)


class ImportCommandsRequest(BaseModel):
    """Import commands JSON with explicit duplicate resolution strategy."""

    commands: list[dict[str, Any]] = Field(..., min_length=1, max_length=100)
    duplicate_strategy: Literal["inspect", "skip", "replace", "rename"] = "inspect"


class ImportCommandItemResult(BaseModel):
    name: str
    final_name: str | None = None
    status: Literal["created", "replaced", "renamed", "skipped", "duplicate_conflict", "invalid"]
    reason: str | None = None


class ImportCommandsResponse(BaseModel):
    """Summary returned from command JSON validation & import."""

    requires_confirmation: bool = False
    total_submitted: int = 0
    created_count: int = 0
    replaced_count: int = 0
    renamed_count: int = 0
    skipped_count: int = 0
    conflict_names: list[str] = Field(default_factory=list)
    invalid_count: int = 0
    results: list[ImportCommandItemResult] = Field(default_factory=list)
    commands: list[SlashCommandItem] = Field(default_factory=list)


# ============================================================================
# Supabase Authentication & Execution Schemas
# ============================================================================


class AuthCredentialsRequest(BaseModel):
    """Email/password credentials for Supabase Auth."""

    email: str = Field(..., min_length=3, max_length=254)
    password: str = Field(..., min_length=6, max_length=256)

    @field_validator("email")
    @classmethod
    def _clean_email(cls, v: str) -> str:
        s = sanitize_text_field(v, 254).lower()
        if "@" not in s or "." not in s.split("@")[-1]:
            raise ValueError("Please enter a valid email address.")
        return s


class AuthRefreshRequest(BaseModel):
    """Refresh token exchange payload."""

    refresh_token: str = Field(..., min_length=10, max_length=2048)


class AuthUserInfo(BaseModel):
    """Verified Supabase authenticated user identity."""

    id: str
    email: str | None = None


class AuthSessionResponse(BaseModel):
    """Authenticated Supabase session returned to frontend (never exposes service-role key)."""

    user: AuthUserInfo
    access_token: str | None = None
    refresh_token: str | None = None
    expires_in: int | None = None
    email_confirmation_required: bool = False
    message: str = "Authenticated"


class AuthStatusResponse(BaseModel):
    """Public secret-free Supabase readiness status."""

    configured: bool
    reason: str | None = None
    authenticated: bool = False
    user: AuthUserInfo | None = None


class GuestCommandExecutionPayload(BaseModel):
    """Transient command template passed by an unauthenticated Guest user for execution."""

    id: str | None = None
    name: str
    description: str = ""
    instructions: str = Field(..., min_length=1, max_length=8000)
    category: CommandCategory = "Custom"
    configuration: CommandConfiguration = Field(default_factory=CommandConfiguration)

