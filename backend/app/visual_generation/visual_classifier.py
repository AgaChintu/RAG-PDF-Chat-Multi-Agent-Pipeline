"""Deterministic Answer Classifier & Numerical Extractor (no extra LLM calls).

Inspects the ACTUAL final answer produced by Pipeline 1 or Pipeline 2 and
decides whether it should produce:
- A: data_oriented -> accurate chart from explicitly present numbers
- B: text_oriented -> FLUX conceptual / infographic / diagram image
- C: mixed         -> accurate chart + FLUX conceptual illustration
- D: not_suitable  -> skip visual generation (simple facts / empty / error text)
"""

from __future__ import annotations

import math
import re
from typing import Any

from .schemas import ChartDataPoint, VisualClassificationResult, VisualGenerationMode, VisualType

_PAGE_CITATION_RE = re.compile(r"\[(?:Page|Pages?)\s*\d+(?:\s*,\s*\d+)*\]", re.IGNORECASE)
_INABILITY_PHRASES = (
    "i cannot find this information in the document",
    "not enough information",
    "unable to find",
    "no pdf has been loaded",
    "unable to generate a response",
)

# Matches explicit "Label: $12.5M" / "- Python Experience: 92%" / "Latency: 0.9 s" patterns
_LABELED_METRIC_RE = re.compile(
    r"(?:^|[\n•\-\*])\s*"
    r"([A-Za-z][A-Za-z0-9 /&(),'\-]{1,42}?)\s*:\s*"
    r"(\$?\s*-?\d+(?:,\d{3})*(?:\.\d+)?)\s*(%|ms|s|sec|seconds|km|kg|gb|mb|bn|mn|k|m|b|x|points?|pts?)?"
    r"(?=$|[\s,;\)\n]|\.(?=\s|$))",
    re.MULTILINE | re.IGNORECASE,
)

# Matches inline parenthetical / phrasing like "precision of 88%" or "revenue of $4.2M"
_INLINE_METRIC_RE = re.compile(
    r"\b([A-Za-z][A-Za-z0-9 \-]{2,28})\s+(?:of|at|was|is|=)\s+"
    r"(\$?\s*-?\d+(?:,\d{3})*(?:\.\d+)?)\s*(%|ms|s|sec|seconds|gb|mb|bn|mn|k|m|b|pts?)?"
    r"(?=$|[\s,;\)\n]|\.(?=\s|$))",
    re.IGNORECASE,
)

_TEMPORAL_LABEL_RE = re.compile(
    r"^(?:19\d\d|20\d\d|q[1-4](?:\s*20\d\d)?|jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec|month\s*\d+|week\s*\d+|year\s*\d+)$",
    re.IGNORECASE,
)

_ARCH_KEYWORDS = {
    "architecture", "pipeline", "microservice", "fastapi", "react", "faiss",
    "database", "vector", "embedding", "endpoint", "backend", "frontend",
    "component", "system design", "server", "api", "layer",
}
_PROCESS_KEYWORDS = {
    "step", "workflow", "stage", "phase", "sequence", "first", "then",
    "finally", "process", "flow", "execution", "pipeline steps",
}
_SKILL_KEYWORDS = {
    "skills", "competencies", "technologies", "tech stack", "frameworks",
    "languages", "proficiency", "strengths", "experience", "resume", "candidate",
}
_EVAL_KEYWORDS = {
    "strengths", "weaknesses", "gaps", "gap", "lacks", "missing",
    "recommendation", "comparison", "pros", "cons", "assessment",
    "summary", "overview", "advantages", "limitations", "however",
    "whereas", "findings", "takeaways", "candidate", "resume",
}
_SIMPLE_FACT_PREFIXES = (
    "the candidate's name is",
    "candidate name:",
    "name:",
    "roll number:",
    "document date:",
    "the date is",
    "email:",
    "phone:",
)


def strip_citation_markers(text: str) -> str:
    return _PAGE_CITATION_RE.sub("", text).strip()


def _parse_numeric_token(raw_num: str, suffix: str | None) -> tuple[float | None, str | None]:
    cleaned = raw_num.replace(",", "").strip()
    is_currency = cleaned.startswith("$")
    if is_currency:
        cleaned = cleaned[1:].strip()
    try:
        val = float(cleaned)
    except ValueError:
        return None, None
    if not math.isfinite(val):
        return None, None
    unit = "$" if is_currency else None
    if suffix:
        s = suffix.strip()
        if s == "%":
            unit = "%"
        elif is_currency and s.lower() in {"k", "m", "b"}:
            unit = f"${s.upper()}"
        else:
            unit = f"${s}" if is_currency else s
    return val, unit


def _extract_from_structured(structured_data: dict[str, Any] | list[Any] | None) -> list[ChartDataPoint]:
    points: list[ChartDataPoint] = []
    if not structured_data:
        return points
    rows: list[Any] = []
    if isinstance(structured_data, list):
        rows = structured_data
    elif isinstance(structured_data, dict):
        for key in ("items", "metrics", "data", "points", "scores"):
            if isinstance(structured_data.get(key), list):
                rows = structured_data[key]
                break
        if not rows:
            for k, v in structured_data.items():
                if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v)):
                    points.append(ChartDataPoint(label=str(k)[:80], value=float(v)))
    for row in rows:
        if not isinstance(row, dict):
            continue
        label = row.get("label") or row.get("name") or row.get("category")
        val = row.get("value") if row.get("value") is not None else row.get("score")
        if label and isinstance(val, (int, float)) and not isinstance(val, bool):
            fval = float(val)
            if math.isfinite(fval):
                points.append(
                    ChartDataPoint(
                        label=str(label).strip()[:80],
                        value=fval,
                        unit=str(row["unit"])[:16] if row.get("unit") else None,
                    )
                )
    return points[:12]


def extract_verified_numeric_points(
    final_answer: str,
    structured_data: dict[str, Any] | list[Any] | None = None,
) -> list[ChartDataPoint]:
    """Extract ONLY explicit, coherent numerical facts directly stated in the answer/structured data."""
    structured_pts = _extract_from_structured(structured_data)
    if len(structured_pts) >= 2:
        return structured_pts

    cleaned = strip_citation_markers(final_answer)
    seen_labels: set[str] = set()
    candidates: list[ChartDataPoint] = []

    ignore_labels = {"page", "pages", "step", "steps", "phase", "section", "version", "item", "point"}

    for match in _LABELED_METRIC_RE.finditer(cleaned):
        raw_label = re.sub(r"\s+", " ", match.group(1)).strip(" -*•:")
        if not raw_label or raw_label.lower() in ignore_labels:
            continue
        if len(raw_label.split()) > 6:
            continue
        val, unit = _parse_numeric_token(match.group(2), match.group(3))
        if val is None:
            continue
        # Reject standalone un-suffixed years used as bullet keys if value looks like bare year without unit
        if not unit and 1900 <= val <= 2100 and raw_label.lower() in {"year", "date", "born"}:
            continue
        key = raw_label.lower()
        if key not in seen_labels:
            seen_labels.add(key)
            candidates.append(ChartDataPoint(label=raw_label, value=val, unit=unit))

    if len(candidates) < 2:
        for match in _INLINE_METRIC_RE.finditer(cleaned):
            raw_label = re.sub(r"\s+", " ", match.group(1)).strip(" -*•:")
            low = raw_label.lower()
            if not raw_label or low in ignore_labels or low in seen_labels:
                continue
            if any(bad in low for bad in ("page", "chunk", "section", "version", "figure", "table")):
                continue
            # Inline matches require an explicit unit or clear metric noun to avoid accidental prose numbers
            val, unit = _parse_numeric_token(match.group(2), match.group(3))
            if val is None:
                continue
            if unit is None and not any(
                noun in low for noun in ("score", "rate", "count", "total", "latency", "revenue", "cost", "accuracy", "precision", "recall")
            ):
                continue
            seen_labels.add(low)
            candidates.append(ChartDataPoint(label=raw_label, value=val, unit=unit))

    # Reject mixed-unit datasets with incompatible scales (e.g. mixing % and $ unless normalized)
    if len(candidates) >= 2:
        units = {c.unit or "" for c in candidates}
        if len(units) > 1 and "" not in units:
            # Keep majority unit group if >=2 share the same unit
            by_unit: dict[str, list[ChartDataPoint]] = {}
            for pt in candidates:
                by_unit.setdefault(pt.unit or "", []).append(pt)
            best_group = max(by_unit.values(), key=len)
            candidates = best_group if len(best_group) >= 2 else []

    return candidates[:10] if len(candidates) >= 2 else []


def _choose_chart_type(points: list[ChartDataPoint], answer_lower: str) -> VisualType:
    if len(points) >= 2:
        temporal_hits = sum(1 for p in points if _TEMPORAL_LABEL_RE.match(p.label.strip()))
        if temporal_hits >= max(2, len(points) // 2) or any(
            k in answer_lower for k in ("trend", "over time", "quarter", "annual", "monthly", "timeline")
        ):
            return "line_chart"
        pct_like = all((p.unit == "%") for p in points) and all(p.value >= 0 for p in points)
        if pct_like and 2 <= len(points) <= 7 and 94.0 <= sum(p.value for p in points) <= 106.0:
            return "pie_chart"
        if any(k in answer_lower for k in ("compare", "comparison", "versus", "vs", "baseline", "between")):
            return "comparison_chart"
    return "bar_chart"


def _kw_hits(text: str, keywords: set[str]) -> int:
    return sum(1 for kw in keywords if re.search(rf"\b{re.escape(kw)}\b", text))


def _choose_text_visual_type(answer_lower: str) -> VisualType:
    arch_score = _kw_hits(answer_lower, _ARCH_KEYWORDS)
    proc_score = _kw_hits(answer_lower, _PROCESS_KEYWORDS)
    skill_score = _kw_hits(answer_lower, _SKILL_KEYWORDS)
    eval_score = _kw_hits(answer_lower, _EVAL_KEYWORDS)

    # Candidate evaluations / strengths-vs-gaps summaries belong on structured infographics first
    if eval_score >= 2:
        return "infographic"
    if arch_score >= 2 and arch_score >= proc_score:
        return "architecture_diagram"
    if proc_score >= 2:
        return "process_diagram"
    if skill_score >= 2:
        return "skill_map"
    if eval_score >= 1 or skill_score >= 1:
        return "infographic"
    return "conceptual_illustration"


def _extract_concepts(cleaned_answer: str) -> list[str]:
    concepts: list[str] = []
    # Capitalized multi-word phrases + bullet headings
    for line in cleaned_answer.splitlines():
        s = line.strip(" -*•\t")
        if not s:
            continue
        if ":" in s and len(s.split(":", 1)[0]) <= 45:
            concepts.append(s.split(":", 1)[0].strip())
    for phrase in re.findall(r"\b(?:[A-Z][a-zA-Z0-9\+\.#\-]{1,}(?:\s+[A-Z0-9][a-zA-Z0-9\+\.#\-]{1,}){0,2})\b", cleaned_answer):
        p = phrase.strip()
        if len(p) > 2 and p.lower() not in {"the", "this", "that", "however", "therefore", "overall", "page"}:
            if p not in concepts:
                concepts.append(p)
        if len(concepts) >= 10:
            break
    return concepts[:8]


def classify_answer_for_visual(
    final_answer: str,
    *,
    mode: VisualGenerationMode = "auto",
    structured_data: dict[str, Any] | list[Any] | None = None,
) -> VisualClassificationResult:
    """Classify the actual final RAG answer deterministically."""
    if mode == "off":
        return VisualClassificationResult(
            category="not_suitable",
            visual_type="none",
            should_generate_image=False,
            should_generate_chart=False,
            reason="Visual generation mode is set to 'off'.",
        )

    cleaned = strip_citation_markers(final_answer or "")
    low = cleaned.lower()
    words = re.findall(r"\b\w+\b", cleaned)

    if not cleaned or len(cleaned) < 12 or len(words) < 3:
        return VisualClassificationResult(
            category="not_suitable",
            visual_type="none",
            should_generate_image=False,
            should_generate_chart=False,
            reason="Final answer is empty or too short for visualization.",
        )

    if any(p in low for p in _INABILITY_PHRASES):
        return VisualClassificationResult(
            category="not_suitable",
            visual_type="none",
            should_generate_image=False,
            should_generate_chart=False,
            reason="Answer indicates missing document evidence; skipped visualization.",
        )

    points = extract_verified_numeric_points(cleaned, structured_data=structured_data)
    concepts = _extract_concepts(cleaned)
    sentence_count = len([s for s in re.split(r"[.!?]+", cleaned) if len(s.strip()) > 3])

    # Detect short simple factual Q&A ("What is candidate name / date / roll number?")
    if mode == "auto" and not points:
        is_short_fact = (
            len(cleaned) < 135
            and sentence_count <= 2
            and (
                any(low.startswith(pref) for pref in _SIMPLE_FACT_PREFIXES)
                or len(words) <= 18
            )
        )
        if is_short_fact:
            return VisualClassificationResult(
                category="not_suitable",
                visual_type="none",
                should_generate_image=False,
                should_generate_chart=False,
                reason="Simple factual single-value answer; visual generation skipped.",
                key_concepts=concepts,
            )

    if len(points) >= 2:
        # Check narrative richness outside metrics
        narrative_hits = (
            _kw_hits(low, _EVAL_KEYWORDS)
            + _kw_hits(low, _ARCH_KEYWORDS)
            + _kw_hits(low, _SKILL_KEYWORDS)
        )
        has_rich_narrative = (
            (len(words) >= 48 and (narrative_hits >= 1 or sentence_count >= 3))
            or (len(words) >= 24 and narrative_hits >= 2 and sentence_count >= 2)
        )
        chart_type = _choose_chart_type(points, low)
        if has_rich_narrative:
            return VisualClassificationResult(
                category="mixed",
                visual_type=chart_type,
                should_generate_image=True,
                should_generate_chart=True,
                reason=f"Answer combines {len(points)} verified numerical values with rich conceptual context.",
                key_concepts=concepts,
                numeric_points=points,
            )
        return VisualClassificationResult(
            category="data_oriented",
            visual_type=chart_type,
            should_generate_image=False,
            should_generate_chart=True,
            reason=f"Extracted {len(points)} explicit numerical values suitable for accurate chart rendering.",
            key_concepts=concepts,
            numeric_points=points,
        )

    # Text-oriented descriptive/conceptual/evaluation answer -> FLUX conceptual visual
    text_vtype = _choose_text_visual_type(low)
    return VisualClassificationResult(
        category="text_oriented",
        visual_type=text_vtype,
        should_generate_image=True,
        should_generate_chart=False,
        reason=f"Descriptive answer classified for {text_vtype.replace('_', ' ')} generation.",
        key_concepts=concepts,
        numeric_points=[],
    )
