"""Deterministic Answer-to-Image Prompt Builder (Zero extra LLM calls).

Transforms the ACTUAL FINAL RAG ANSWER into a concise, visually descriptive,
factually grounded prompt for Cloudflare Workers AI FLUX.1 Schnell, plus
verified factual overlay metadata so rendered text is never hallucinated.
"""

from __future__ import annotations

import re
from typing import Any

from .schemas import VisualClassificationResult, VisualOverlayMetadata, VisualType
from .visual_classifier import strip_citation_markers

_PAGE_REF_NUM_RE = re.compile(r"\[(?:Page|Pages?)\s*([0-9,\s]+)\]", re.IGNORECASE)
_GAP_CUES = (
    "however",
    "does not establish",
    "does not demonstrate",
    "does not show",
    "missing",
    "lack of",
    "lacks",
    "weakness",
    "limitation",
    "gap",
    "requires further",
    "limited experience",
    "no evidence of",
)
_STRENGTH_CUES = (
    "demonstrates",
    "strong",
    "proficient",
    "includes",
    "built",
    "implemented",
    "experience",
    "achieved",
    "highlights",
    "supports",
)

_TECH_WORDS = (
    "Python", "FastAPI", "React", "FAISS", "TypeScript", "PyTorch", "TensorFlow",
    "Docker", "Kubernetes", "LangChain", "PostgreSQL", "SQL", "Redis", "AWS",
    "Machine Learning", "Deep Learning", "RAG", "LLM", "NLP", "Cloudflare",
    "OpenRouter", "Groq", "Vector Database", "Microservices",
)

_STYLE_TEMPLATES: dict[VisualType, str] = {
    "infographic": (
        "modern executive educational infographic with clear multi-section visual cards, "
        "crisp geometric icons, structured two-column hierarchy, clean white and pale-slate canvas, "
        "navy blue and emerald-teal accents, balanced spacing"
    ),
    "architecture_diagram": (
        "clean technical system architecture diagram on a crisp light blueprint background, "
        "distinct modular component blocks connected by clean directional arrows, cloud and database iconography, "
        "navy, indigo, and cyan accents, high-contrast minimalist aesthetic"
    ),
    "process_diagram": (
        "structured horizontal step-by-step workflow illustration with numbered milestone nodes, "
        "smooth connecting flow paths, distinct symbolic icons per stage, clean light studio backdrop, "
        "navy and teal color palette"
    ),
    "skill_map": (
        "radial competency and technology ecosystem mind-map diagram with central core node, "
        "linked skill clusters, clean flat vector icons, white canvas with navy, teal, and subtle amber accents"
    ),
    "conceptual_illustration": (
        "polished editorial conceptual illustration representing interconnected ideas and analytical insights, "
        "clean isometric vector aesthetic, crisp light background, navy, teal, and slate palette"
    ),
}


def _split_sentences(cleaned_text: str) -> list[str]:
    normalized = re.sub(r"\s+", " ", cleaned_text).strip()
    parts = [s.strip() for s in re.split(r"(?<=[.!?])\s+", normalized) if len(s.strip()) > 5]
    if not parts and normalized:
        return [normalized]
    return parts


def _extract_verified_citations(raw_answer: str, extra_citations: list[str] | None = None) -> list[str]:
    refs: list[str] = []
    for match in _PAGE_REF_NUM_RE.finditer(raw_answer or ""):
        for num in match.group(1).split(","):
            n = num.strip()
            if n and f"Page {n}" not in refs:
                refs.append(f"Page {n}")
    for c in extra_citations or []:
        c_str = str(c).strip()
        if c_str:
            label = f"Page {int(c_str) + 1}" if c_str.isdigit() else c_str
            if label not in refs:
                refs.append(label)
    return refs[:8]


def _extract_technologies(text: str) -> list[str]:
    low = text.lower()
    found: list[str] = []
    for tech in _TECH_WORDS:
        if re.search(rf"\b{re.escape(tech.lower())}\b", low):
            found.append(tech)
    return found[:8]


def _summarize_clause(clause: str, max_len: int = 160) -> str:
    s = re.sub(r"^[\-\*\•\s]+", "", clause).strip()
    if len(s) <= max_len:
        return s
    cut = s[: max_len - 1].rsplit(" ", 1)[0]
    return f"{cut}..."


def build_prompt_and_overlay(
    *,
    final_answer: str,
    classification: VisualClassificationResult,
    citations: list[str] | None = None,
    document_metadata: dict[str, Any] | None = None,
    visual_brief: dict[str, Any] | None = None,
    max_prompt_length: int = 2048,
) -> tuple[str, VisualOverlayMetadata]:
    """
    Build a concise, factually grounded FLUX.1 Schnell prompt and verified factual overlay
    strictly from ``final_answer`` (or an optional pre-attached ``visual_brief``).
    """
    cleaned = strip_citation_markers(final_answer or "")
    sentences = _split_sentences(cleaned)
    verified_cites = _extract_verified_citations(final_answer or "", citations)

    main_conclusion = _summarize_clause(sentences[0], max_len=200) if sentences else "Document analysis summary."
    strengths: list[str] = []
    gaps: list[str] = []
    takeaways: list[str] = []

    for sent in sentences:
        low = sent.lower()
        if any(cue in low for cue in _GAP_CUES):
            gaps.append(_summarize_clause(sent, 150))
        elif any(cue in low for cue in _STRENGTH_CUES):
            strengths.append(_summarize_clause(sent, 150))
        elif sent != sentences[0]:
            takeaways.append(_summarize_clause(sent, 150))

    technologies = _extract_technologies(cleaned)
    concepts = list(
        dict.fromkeys(
            (visual_brief.get("concepts", []) if isinstance(visual_brief, dict) else [])
            + classification.key_concepts
            + technologies
        )
    )[:8]

    metrics_labels = [
        f"{p.label}: {p.value:g}{p.unit or ''}" for p in classification.numeric_points[:6]
    ]

    # Title derived cleanly from subject/meta or opening concept
    doc_subject = None
    if isinstance(visual_brief, dict) and visual_brief.get("title"):
        doc_subject = str(visual_brief["title"])[:80]
    elif isinstance(document_metadata, dict) and document_metadata.get("main_subject"):
        doc_subject = str(document_metadata["main_subject"])[:80]
    elif concepts:
        doc_subject = " & ".join(concepts[:2])
    else:
        doc_subject = "RAG Analysis Summary"

    overlay_title = f"{doc_subject} — {classification.visual_type.replace('_', ' ').title()}"
    overlay = VisualOverlayMetadata(
        title=overlay_title[:120],
        key_takeaway=main_conclusion,
        verified_labels=concepts[:6],
        verified_metrics=metrics_labels,
        citations=verified_cites,
        note=(
            "Generated directly from the verified RAG final answer; no external facts added."
        ),
    )

    style_desc = _STYLE_TEMPLATES.get(
        classification.visual_type,
        _STYLE_TEMPLATES["infographic"],
    )

    sections: list[str] = [
        f"Create a clean, professional 16:9 {style_desc}.",
        f"Core subject and conclusion derived directly from analysis: {main_conclusion}",
    ]
    if technologies:
        sections.append(f"Visual symbolic icons representing technologies: {', '.join(technologies[:6])}.")
    elif concepts:
        sections.append(f"Core conceptual themes to illustrate visually: {', '.join(concepts[:6])}.")

    if strengths:
        sections.append(f"Established strengths or capabilities zone (positive teal/green indicators): {' '.join(strengths[:2])}")
    if gaps:
        sections.append(f"Gaps, limitations, or unverified requirements zone (distinct muted amber/outline indicators): {' '.join(gaps[:2])}")
    if takeaways and not strengths and not gaps:
        sections.append(f"Key analytical takeaways: {' '.join(takeaways[:2])}")

    if metrics_labels:
        sections.append(f"Conceptual quantitative callouts reflecting verified figures only: {'; '.join(metrics_labels[:4])}.")

    sections.append(
        "Composition rules: crisp hierarchy, balanced whitespace, clean geometric connectors and symbolic illustrations, "
        "avoid dense paragraphs or tiny distorted text inside artwork, do not invent scores, percentages, dates, or unverified credentials."
    )

    prompt = " ".join(s.strip() for s in sections if s and s.strip())
    prompt = re.sub(r"\s+", " ", prompt).strip()

    limit = max(128, min(2048, int(max_prompt_length)))
    if len(prompt) > limit:
        prompt = prompt[: limit - 3].rsplit(" ", 1)[0].rstrip(" ,.;:") + "..."

    return prompt, overlay
