"""Markdown-to-AST parser for clean, lossless PDF & DOCX export rendering.

Uses ``markdown-it-py`` with GFM tables & strikethrough enabled so bold, italic,
underline, links, headings, nested ordered/unordered lists, blockquotes, fenced
and indented code blocks, inline code, tables, math expressions, special chars,
and Unicode/emojis are parsed structurally instead of stripped heuristically.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Union

from markdown_it import MarkdownIt
from markdown_it.token import Token

_LATEX_SYMBOL_MAP: list[tuple[str, str]] = [
    (r"\\alpha\b", "α"),
    (r"\\beta\b", "β"),
    (r"\\gamma\b", "γ"),
    (r"\\delta\b", "δ"),
    (r"\\epsilon\b", "ε"),
    (r"\\theta\b", "θ"),
    (r"\\lambda\b", "λ"),
    (r"\\mu\b", "μ"),
    (r"\\pi\b", "π"),
    (r"\\sigma\b", "σ"),
    (r"\\phi\b", "φ"),
    (r"\\omega\b", "ω"),
    (r"\\Sigma\b", "Σ"),
    (r"\\Delta\b", "Δ"),
    (r"\\Omega\b", "Ω"),
    (r"\\sum\b", "∑"),
    (r"\\prod\b", "∏"),
    (r"\\int\b", "∫"),
    (r"\\infty\b", "∞"),
    (r"\\approx\b", "≈"),
    (r"\\neq\b", "≠"),
    (r"\\ne\b", "≠"),
    (r"\\leq\b", "≤"),
    (r"\\le\b", "≤"),
    (r"\\geq\b", "≥"),
    (r"\\ge\b", "≥"),
    (r"\\times\b", "×"),
    (r"\\cdot\b", "·"),
    (r"\\pm\b", "±"),
    (r"\\div\b", "÷"),
    (r"\\rightarrow\b", "→"),
    (r"\\to\b", "→"),
    (r"\\leftarrow\b", "←"),
    (r"\\Rightarrow\b", "⇒"),
    (r"\\sqrt\s*\{([^}]+)\}", r"√(\1)"),
    (r"\\frac\s*\{([^}]+)\}\s*\{([^}]+)\}", r"(\1)/(\2)"),
    (r"\\text\s*\{([^}]+)\}", r"\1"),
]


def _humanize_math_expr(expr: str) -> str:
    """Convert common LaTeX math notation inside delimiters into clean Unicode text."""
    out = expr.strip()
    for pat, repl in _LATEX_SYMBOL_MAP:
        out = re.sub(pat, repl, out)
    out = re.sub(r"\s+", " ", out).strip()
    return out


_INLINE_MATH_RE = re.compile(
    r"(?<!\\)(?:\$\$(.+?)\$\$|\\\[(.+?)\\\]|\\\((.+?)\\\)|\$(?!\s)([^$\n]+?)(?<!\s)\$)",
    re.DOTALL,
)


def normalize_markdown_math(text: str) -> tuple[str, dict[str, str]]:
    """Replace explicit math delimiters with placeholders during Markdown lexing.

    Prevents ``_`` or ``*`` inside math formulas like ``x_i * y_j`` from being
    misinterpreted by CommonMark emphasis rules. Code fences and inline code are
    kept completely untouched.
    """
    if not text:
        return "", {}

    placeholders: dict[str, str] = {}
    code_spans: list[str] = []

    def _stash_code(m: re.Match[str]) -> str:
        idx = len(code_spans)
        code_spans.append(m.group(0))
        return f"@@CODE_STASH_{idx}@@"

    # Protect fenced blocks and inline code before scanning for math delimiters
    protected = re.sub(r"```[\s\S]*?```|`[^`\n]+`", _stash_code, text)

    def _replace_math(m: re.Match[str]) -> str:
        raw_expr = m.group(1) or m.group(2) or m.group(3) or m.group(4) or ""
        token = f"MTHPH{len(placeholders)}ENDMTH"
        placeholders[token] = _humanize_math_expr(raw_expr)
        return token

    protected = _INLINE_MATH_RE.sub(_replace_math, protected)

    for idx, orig in enumerate(code_spans):
        protected = protected.replace(f"@@CODE_STASH_{idx}@@", orig)

    return protected, placeholders


@dataclass
class InlineSpan:
    text: str
    bold: bool = False
    italic: bool = False
    underline: bool = False
    strike: bool = False
    code: bool = False
    href: str | None = None
    is_math: bool = False


@dataclass
class HeadingBlock:
    level: int
    spans: list[InlineSpan] = field(default_factory=list)


@dataclass
class ParagraphBlock:
    spans: list[InlineSpan] = field(default_factory=list)


@dataclass
class CodeBlock:
    code: str
    language: str | None = None


@dataclass
class BlockQuoteBlock:
    blocks: list[MarkdownBlock] = field(default_factory=list)


@dataclass
class ListItemBlock:
    blocks: list[MarkdownBlock] = field(default_factory=list)


@dataclass
class ListBlock:
    ordered: bool = False
    start: int = 1
    items: list[ListItemBlock] = field(default_factory=list)


@dataclass
class TableBlock:
    headers: list[list[InlineSpan]] = field(default_factory=list)
    rows: list[list[list[InlineSpan]]] = field(default_factory=list)


@dataclass
class ImageRefBlock:
    alt: str
    src: str


@dataclass
class ThematicBreakBlock:
    pass


MarkdownBlock = Union[
    HeadingBlock,
    ParagraphBlock,
    CodeBlock,
    BlockQuoteBlock,
    ListBlock,
    TableBlock,
    ImageRefBlock,
    ThematicBreakBlock,
]


def _append_span_with_math(
    out: list[InlineSpan],
    text: str,
    *,
    bold: bool,
    italic: bool,
    underline: bool,
    strike: bool,
    code: bool,
    href: str | None,
    math_map: dict[str, str],
) -> None:
    if not text:
        return
    if not math_map or "MTHPH" not in text:
        out.append(
            InlineSpan(
                text=text,
                bold=bold,
                italic=italic,
                underline=underline,
                strike=strike,
                code=code,
                href=href,
            )
        )
        return

    parts = re.split(r"(MTHPH\d+ENDMTH)", text)
    for part in parts:
        if not part:
            continue
        if part in math_map:
            out.append(
                InlineSpan(
                    text=math_map[part],
                    bold=bold,
                    italic=True,
                    underline=underline,
                    strike=strike,
                    code=code,
                    href=href,
                    is_math=True,
                )
            )
        else:
            out.append(
                InlineSpan(
                    text=part,
                    bold=bold,
                    italic=italic,
                    underline=underline,
                    strike=strike,
                    code=code,
                    href=href,
                )
            )


def _parse_inline_tokens(
    children: list[Token] | None,
    math_map: dict[str, str],
) -> list[InlineSpan]:
    if not children:
        return []
    spans: list[InlineSpan] = []
    bold_depth = 0
    italic_depth = 0
    underline_depth = 0
    strike_depth = 0
    href_stack: list[str | None] = []

    for tok in children:
        tt = tok.type
        if tt == "strong_open":
            bold_depth += 1
        elif tt == "strong_close":
            bold_depth = max(0, bold_depth - 1)
        elif tt == "em_open":
            italic_depth += 1
        elif tt == "em_close":
            italic_depth = max(0, italic_depth - 1)
        elif tt == "s_open":
            strike_depth += 1
        elif tt == "s_close":
            strike_depth = max(0, strike_depth - 1)
        elif tt == "link_open":
            href = None
            if tok.attrs:
                raw_href = tok.attrs.get("href")
                if raw_href is not None:
                    href = str(raw_href)
            href_stack.append(href)
        elif tt == "link_close":
            if href_stack:
                href_stack.pop()
        elif tt == "html_inline":
            raw_html = (tok.content or "").strip().lower()
            if raw_html in ("<u>", "<ins>"):
                underline_depth += 1
            elif raw_html in ("</u>", "</ins>"):
                underline_depth = max(0, underline_depth - 1)
            elif raw_html in ("<b>", "<strong>"):
                bold_depth += 1
            elif raw_html in ("</b>", "</strong>"):
                bold_depth = max(0, bold_depth - 1)
            elif raw_html in ("<i>", "<em>"):
                italic_depth += 1
            elif raw_html in ("</i>", "</em>"):
                italic_depth = max(0, italic_depth - 1)
            elif raw_html.startswith("<br"):
                spans.append(InlineSpan(text="\n"))
        elif tt == "code_inline":
            spans.append(
                InlineSpan(
                    text=tok.content,
                    bold=bold_depth > 0,
                    italic=italic_depth > 0,
                    underline=underline_depth > 0,
                    strike=strike_depth > 0,
                    code=True,
                    href=href_stack[-1] if href_stack else None,
                )
            )
        elif tt == "softbreak":
            spans.append(InlineSpan(text=" "))
        elif tt == "hardbreak":
            spans.append(InlineSpan(text="\n"))
        elif tt == "image":
            alt = tok.content or (str((tok.attrs or {}).get("alt") or "Image"))
            src = str((tok.attrs or {}).get("src") or "")
            label = f"[Image: {alt}]" if alt else "[Image]"
            spans.append(
                InlineSpan(
                    text=label,
                    italic=True,
                    href=src if src.startswith(("http://", "https://")) else None,
                )
            )
        elif tt == "text":
            _append_span_with_math(
                spans,
                tok.content,
                bold=bold_depth > 0,
                italic=italic_depth > 0,
                underline=underline_depth > 0,
                strike=strike_depth > 0,
                code=False,
                href=href_stack[-1] if href_stack else None,
                math_map=math_map,
            )

    return spans


_MD = MarkdownIt("commonmark", {"html": True, "breaks": False, "linkify": False}).enable(
    ["table", "strikethrough"]
)


def parse_markdown_blocks(markdown_text: str) -> list[MarkdownBlock]:
    """Parse Markdown text into a structured hierarchy of blocks and inline spans."""
    text = (markdown_text or "").replace("\r\n", "\n").replace("\r", "\n")
    if not text.strip():
        return []

    normalized, math_map = normalize_markdown_math(text)
    tokens = _MD.parse(normalized)
    blocks, _ = _consume_tokens(tokens, 0, math_map=math_map)
    return blocks


def _consume_tokens(
    tokens: list[Token],
    idx: int,
    *,
    stop_type: str | None = None,
    math_map: dict[str, str],
) -> tuple[list[MarkdownBlock], int]:
    out: list[MarkdownBlock] = []
    n = len(tokens)

    while idx < n:
        tok = tokens[idx]
        tt = tok.type
        if stop_type and tt == stop_type:
            return out, idx + 1

        if tt == "heading_open":
            level = int(tok.tag[1:]) if tok.tag.startswith("h") and tok.tag[1:].isdigit() else 2
            inline_tok = tokens[idx + 1] if idx + 1 < n and tokens[idx + 1].type == "inline" else None
            spans = _parse_inline_tokens(inline_tok.children if inline_tok else None, math_map)
            out.append(HeadingBlock(level=level, spans=spans))
            # Skip heading_open, inline, heading_close
            idx += 3 if idx + 2 < n and tokens[idx + 2].type == "heading_close" else 2
            continue

        if tt == "paragraph_open":
            inline_tok = tokens[idx + 1] if idx + 1 < n and tokens[idx + 1].type == "inline" else None
            # Check if paragraph is a standalone markdown image ![alt](src)
            children = (inline_tok.children or []) if inline_tok else []
            non_empty = [c for c in children if not (c.type == "text" and not c.content.strip())]
            if len(non_empty) == 1 and non_empty[0].type == "image":
                img_tok = non_empty[0]
                alt = img_tok.content or str((img_tok.attrs or {}).get("alt") or "Embedded Image")
                src = str((img_tok.attrs or {}).get("src") or "")
                out.append(ImageRefBlock(alt=alt, src=src))
            else:
                spans = _parse_inline_tokens(children, math_map)
                if spans:
                    out.append(ParagraphBlock(spans=spans))
            idx += 3 if idx + 2 < n and tokens[idx + 2].type == "paragraph_close" else 2
            continue

        if tt in ("fence", "code_block"):
            lang = (tok.info or "").strip().split()[0] if tok.info and tok.info.strip() else None
            out.append(CodeBlock(code=tok.content.rstrip("\n"), language=lang))
            idx += 1
            continue

        if tt == "blockquote_open":
            inner, idx = _consume_tokens(tokens, idx + 1, stop_type="blockquote_close", math_map=math_map)
            out.append(BlockQuoteBlock(blocks=inner))
            continue

        if tt in ("bullet_list_open", "ordered_list_open"):
            ordered = tt == "ordered_list_open"
            start = 1
            if ordered and tok.attrs and tok.attrs.get("start") is not None:
                try:
                    start = int(tok.attrs["start"])
                except (TypeError, ValueError):
                    start = 1
            stop = "ordered_list_close" if ordered else "bullet_list_close"
            items: list[ListItemBlock] = []
            idx += 1
            while idx < n and tokens[idx].type != stop:
                if tokens[idx].type == "list_item_open":
                    item_blocks, idx = _consume_tokens(
                        tokens, idx + 1, stop_type="list_item_close", math_map=math_map
                    )
                    items.append(ListItemBlock(blocks=item_blocks))
                else:
                    idx += 1
            out.append(ListBlock(ordered=ordered, start=start, items=items))
            if idx < n and tokens[idx].type == stop:
                idx += 1
            continue

        if tt == "table_open":
            table_block, idx = _consume_table(tokens, idx + 1, math_map=math_map)
            out.append(table_block)
            continue

        if tt == "hr":
            out.append(ThematicBreakBlock())
            idx += 1
            continue

        if tt == "html_block":
            cleaned = re.sub(r"<[^>]+>", " ", tok.content or "").strip()
            if cleaned:
                out.append(ParagraphBlock(spans=[InlineSpan(text=cleaned)]))
            idx += 1
            continue

        idx += 1

    return out, idx


def _consume_table(
    tokens: list[Token],
    idx: int,
    *,
    math_map: dict[str, str],
) -> tuple[TableBlock, int]:
    headers: list[list[InlineSpan]] = []
    rows: list[list[list[InlineSpan]]] = []
    in_head = False
    current_row: list[list[InlineSpan]] = []
    n = len(tokens)

    while idx < n:
        tok = tokens[idx]
        tt = tok.type
        if tt == "table_close":
            idx += 1
            break
        if tt == "thead_open":
            in_head = True
        elif tt == "thead_close":
            in_head = False
        elif tt == "tr_open":
            current_row = []
        elif tt == "tr_close":
            if in_head and not headers:
                headers = current_row
            else:
                rows.append(current_row)
        elif tt in ("th_open", "td_open"):
            inline_tok = tokens[idx + 1] if idx + 1 < n and tokens[idx + 1].type == "inline" else None
            cell_spans = _parse_inline_tokens(inline_tok.children if inline_tok else None, math_map)
            current_row.append(cell_spans)
            idx += 2
            continue
        idx += 1

    return TableBlock(headers=headers, rows=rows), idx
