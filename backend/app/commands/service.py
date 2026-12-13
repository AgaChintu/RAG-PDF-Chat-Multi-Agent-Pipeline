"""Modular Slash Command Parser, Placeholder Resolver & Secure Prompt Assembler."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from .schemas import (
    COMMAND_CATEGORIES,
    CommandConfiguration,
    CommandPreviewRequest,
    CommandPreviewResponse,
    ExportableCommandPayload,
    normalize_and_validate_command_name,
    sanitize_text_field,
)

_SLASH_INPUT_RE = re.compile(r"^\s*(/[a-z0-9]+(?:-[a-z0-9]+)*)(?:\s+([\s\S]*))?$", re.IGNORECASE)
_PLACEHOLDER_RE = re.compile(r"\{([a-zA-Z0-9_]{1,32})\}")
_BUILTIN_RUNTIME_VARS = {"input", "question", "topic", "context", "chat_history", "documents"}


@dataclass
class AssembledCommandExecution:
    """Validated prompt & execution options ready to feed Pipeline 1 or Pipeline 2."""

    command_name: str
    effective_question: str
    custom_instructions: str
    include_uploaded_docs: bool
    use_conversation_history: bool
    include_citations: bool
    enable_web_search: bool
    structured_output: bool
    preferred_language: str | None
    preferred_format: str | None
    detected_variables: list[str] = field(default_factory=list)
    missing_required_variables: list[str] = field(default_factory=list)


def parse_slash_input(raw_message: str) -> tuple[str, str] | None:
    """Detect a leading ``/command`` token and its trailing argument string.

    Ignores URLs (``https://...``), file paths (``foo/bar``), math, and
    mid-sentence slashes because command invocation only applies at message start.
    """
    text = (raw_message or "").strip()
    if not text.startswith("/"):
        return None
    # Ignore double slashes like //comment or filesystem UNC paths
    if text.startswith("//"):
        return None
    m = _SLASH_INPUT_RE.match(text)
    if not m:
        return None
    cmd = m.group(1).lower()
    rest = (m.group(2) or "").strip()
    return cmd, rest


def extract_placeholders(instructions: str) -> list[str]:
    """Return unique ``{variable}`` names appearing in ``instructions`` (outside code fences)."""
    stripped = re.sub(r"```[\s\S]*?```", "", instructions or "")
    seen: set[str] = set()
    out: list[str] = []
    for m in _PLACEHOLDER_RE.finditer(stripped):
        var = m.group(1)
        if var.lower() not in seen:
            seen.add(var.lower())
            out.append(var)
    return out


def _split_multi_var_args(raw_input: str, var_names: list[str]) -> dict[str, str]:
    """Best-effort split of ``React and Vue`` / ``React vs Vue`` for 2-variable templates."""
    if not raw_input or len(var_names) != 2:
        return {}
    parts = re.split(r"\s+(?:vs\.?|versus|and|&|,)\s+", raw_input.strip(), maxsplit=1, flags=re.IGNORECASE)
    if len(parts) == 2 and parts[0].strip() and parts[1].strip():
        return {var_names[0]: parts[0].strip(), var_names[1]: parts[1].strip()}
    return {}


def assemble_command_execution(
    *,
    command_name: str,
    instructions: str,
    configuration: CommandConfiguration,
    raw_input: str = "",
    variable_values: dict[str, str] | None = None,
    recent_history: list[dict[str, str]] | None = None,
    document_names: list[str] | None = None,
    include_documents_summary: bool = True,
) -> AssembledCommandExecution:
    """Safely bind variables and build non-overriding command instructions."""
    clean_instr = sanitize_text_field(instructions, 8000)
    clean_input = sanitize_text_field(raw_input, 2000)
    provided = {
        str(k).strip(): sanitize_text_field(str(v), 1500)
        for k, v in (variable_values or {}).items()
        if v is not None and str(v).strip()
    }

    placeholders = extract_placeholders(clean_instr)
    required_set = list(dict.fromkeys(configuration.required_variables))

    # Map free-form trailing input into common single-value placeholders
    if clean_input:
        for default_key in ("input", "question", "topic", "document"):
            provided.setdefault(default_key, clean_input)
        # If there are custom required vars (e.g. technology1, technology2) split smartly
        custom_req = [v for v in required_set if v.lower() not in _BUILTIN_RUNTIME_VARS]
        if len(custom_req) == 1 and custom_req[0] not in provided:
            provided[custom_req[0]] = clean_input
        elif len(custom_req) == 2 and not all(v in provided for v in custom_req):
            split_map = _split_multi_var_args(clean_input, custom_req)
            for k, v in split_map.items():
                provided.setdefault(k, v)

    # Runtime system context placeholders
    doc_list = [d.strip() for d in (document_names or []) if d and d.strip()]
    doc_summary = ", ".join(doc_list) if doc_list else "(Uploaded session documents)"
    if include_documents_summary:
        provided.setdefault("documents", doc_summary)
        provided.setdefault("context", "Retrieved document context attached below")

    history_text = ""
    if configuration.use_conversation_history and recent_history:
        turns: list[str] = []
        for turn in recent_history[-4:]:
            q = sanitize_text_field(str(turn.get("question") or ""), 240)
            a = sanitize_text_field(str(turn.get("answer") or ""), 320)
            if q:
                turns.append(f"User: {q}" + (f"\nAssistant: {a}" if a else ""))
        history_text = "\n\n".join(turns)
    provided.setdefault("chat_history", history_text or "(No prior conversation turns)")

    missing_required: list[str] = []
    for req_var in required_set:
        val = provided.get(req_var, "").strip()
        if not val:
            missing_required.append(req_var)

    # Pure literal substitution (never eval / exec / format string arbitrary expressions)
    def _sub_match(m: re.Match[str]) -> str:
        key = m.group(1)
        if key in provided and provided[key]:
            return provided[key]
        if key.lower() in ("input", "question", "topic", "document"):
            return clean_input or "(No additional user input provided)"
        return m.group(0)

    rendered_instr = _PLACEHOLDER_RE.sub(_sub_match, clean_instr)

    # Append active optional settings cleanly
    option_lines: list[str] = []
    if configuration.preferred_language:
        option_lines.append(f"- Preferred Response Language: {configuration.preferred_language}")
    if configuration.preferred_format:
        option_lines.append(f"- Preferred Response Format: {configuration.preferred_format}")
    if configuration.structured_output:
        option_lines.append("- Use clean structured sections, headings, or tables where appropriate.")
    if configuration.include_citations and configuration.include_uploaded_docs:
        option_lines.append("- Cite retrieved source documents and page/section locations clearly.")
    if configuration.enable_web_search:
        option_lines.append(
            "- Note: Live external web search is unavailable in this session; rely strictly on available document/session knowledge."
        )

    blocks = [
        f"Command Invoked: {command_name}",
        "<custom_command_instructions>\n" + rendered_instr + "\n</custom_command_instructions>",
    ]
    if option_lines:
        blocks.append("Response Preferences:\n" + "\n".join(option_lines))
    if history_text:
        blocks.append(f"Recent Conversation History:\n<conversation_history>\n{history_text}\n</conversation_history>")

    effective_q = clean_input if clean_input else f"Execute {command_name} per the command instructions."

    return AssembledCommandExecution(
        command_name=command_name,
        effective_question=effective_q,
        custom_instructions="\n\n".join(blocks),
        include_uploaded_docs=configuration.include_uploaded_docs,
        use_conversation_history=configuration.use_conversation_history,
        include_citations=configuration.include_citations,
        enable_web_search=configuration.enable_web_search,
        structured_output=configuration.structured_output,
        preferred_language=configuration.preferred_language,
        preferred_format=configuration.preferred_format,
        detected_variables=placeholders,
        missing_required_variables=missing_required,
    )


def preview_command(req: CommandPreviewRequest) -> CommandPreviewResponse:
    """Build a safe prompt preview without exposing internal system prompts or secrets."""
    norm_name = normalize_and_validate_command_name(req.name, allow_reserved=True)
    assembled = assemble_command_execution(
        command_name=norm_name,
        instructions=req.instructions,
        configuration=req.configuration,
        raw_input=req.sample_input,
        variable_values=req.variable_values,
        document_names=req.document_names,
    )
    cfg = req.configuration
    cfg_summary = [
        f"Uploaded docs context: {'On' if cfg.include_uploaded_docs else 'Off'}",
        f"Conversation history: {'On' if cfg.use_conversation_history else 'Off'}",
        f"Include citations: {'On' if cfg.include_citations else 'Off'}",
        f"Structured output: {'On' if cfg.structured_output else 'Off'}",
    ]
    if cfg.preferred_language:
        cfg_summary.append(f"Language: {cfg.preferred_language}")
    if cfg.preferred_format:
        cfg_summary.append(f"Format: {cfg.preferred_format}")

    preview_text = (
        f"[User Question]\n{assembled.effective_question}\n\n"
        f"[Applied Command Template]\n{assembled.custom_instructions}\n\n"
        f"[Safety Guarantee]\nProtected system instructions, API keys, and retrieved document boundaries remain enforced."
    )
    return CommandPreviewResponse(
        command_name=norm_name,
        description=sanitize_text_field(req.description, 280),
        category=req.category,
        detected_variables=assembled.detected_variables,
        missing_required_variables=assembled.missing_required_variables,
        configuration_summary=cfg_summary,
        assembled_prompt=preview_text,
    )


def validate_import_entry(raw: dict[str, Any]) -> ExportableCommandPayload:
    """Validate and sanitize one imported command JSON entry strictly."""
    if not isinstance(raw, dict):
        raise ValueError("Each command entry must be a JSON object.")
    name = normalize_and_validate_command_name(str(raw.get("name") or ""))
    desc = sanitize_text_field(str(raw.get("description") or ""), 280)
    if len(desc) < 3:
        raise ValueError(f"{name}: Description must be at least 3 characters.")
    instr = sanitize_text_field(str(raw.get("instructions") or ""), 8000)
    if len(instr) < 5:
        raise ValueError(f"{name}: Instructions must be at least 5 characters.")

    raw_cat = str(raw.get("category") or "Custom").strip()
    matched_cat = next((c for c in COMMAND_CATEGORIES if c.lower() == raw_cat.lower()), "Custom")
    cfg = CommandConfiguration.model_validate(raw.get("configuration") or {})
    act = raw.get("action_type")
    action_type = "export_chat" if act == "export_chat" else "prompt"

    return ExportableCommandPayload(
        name=name,
        description=desc,
        instructions=instr,
        category=matched_cat,  # type: ignore[arg-type]
        configuration=cfg,
        is_favorite=bool(raw.get("is_favorite", False)),
        action_type=action_type,
    )
