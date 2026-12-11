"""Accurate SVG Chart Renderer for data-oriented & mixed RAG answers.

Zero external runtime dependencies: renders clean, accessible, XSS-escaped SVG
charts (bar, line, pie, comparison) exclusively using verified numbers extracted
from the RAG final answer. Never fabricates data or extrapolates missing values.
"""

from __future__ import annotations

import html
import math

from .schemas import ChartDataPoint, ChartSeriesSpec

_PALETTE = [
    "#38bdf8",  # sky
    "#34d399",  # emerald
    "#a78bfa",  # purple
    "#f59e0b",  # amber
    "#fb7185",  # rose
    "#2dd4bf",  # teal
    "#60a5fa",  # blue
    "#c084fc",  # violet
]


def _fmt_value(val: float, unit: str | None) -> str:
    txt = f"{int(val)}" if float(val).is_integer() else f"{val:.2f}".rstrip("0").rstrip(".")
    if not unit:
        return txt
    if unit.startswith("$"):
        suffix = unit[1:]
        return f"${txt}{suffix}"
    if unit == "%":
        return f"{txt}%"
    return f"{txt} {unit}"


def build_chart_spec(
    *,
    visual_type: str,
    title: str,
    points: list[ChartDataPoint],
    citations: list[str] | None = None,
) -> ChartSeriesSpec | None:
    """Validate numerical dataset and construct a ChartSeriesSpec (or None if invalid)."""
    clean_pts = [
        p for p in points if math.isfinite(p.value) and len(p.label.strip()) > 0
    ]
    if len(clean_pts) < 2:
        return None

    kind = "bar"
    if visual_type == "line_chart":
        kind = "line"
    elif visual_type == "pie_chart":
        # Double-check pie constraints strictly so pie charts are never misleading
        if (
            all(p.value >= 0 for p in clean_pts)
            and 2 <= len(clean_pts) <= 7
            and 94.0 <= sum(p.value for p in clean_pts) <= 106.0
        ):
            kind = "pie"
        else:
            kind = "bar"
    elif visual_type == "comparison_chart":
        kind = "comparison"

    unit = next((p.unit for p in clean_pts if p.unit), None)
    return ChartSeriesSpec(
        chart_type=kind,  # type: ignore[arg-type]
        title=title[:110],
        subtitle=f"{len(clean_pts)} verified metric(s) extracted from final answer",
        unit=unit,
        items=clean_pts[:10],
        source_citations=list(citations or [])[:6],
    )


def render_chart_svg(spec: ChartSeriesSpec) -> bytes:
    """Render an accurate SVG chart (760x420) returning UTF-8 XML bytes."""
    w, h = 760, 420
    items = spec.items
    esc_title = html.escape(spec.title)
    esc_sub = html.escape(spec.subtitle or "")
    cite_line = (
        "Sources: " + ", ".join(html.escape(c) for c in spec.source_citations)
        if spec.source_citations
        else "Grounded strictly in RAG final answer"
    )

    parts: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" aria-label="{esc_title}">',
        '<rect width="100%" height="100%" rx="14" fill="#0f172a"/>',
        '<rect x="1" y="1" width="758" height="418" rx="13" fill="none" stroke="#334155" stroke-width="1"/>',
        f'<text x="28" y="34" fill="#f8fafc" font-family="Inter, Segoe UI, Arial, sans-serif" font-size="16" font-weight="700">{esc_title}</text>',
        f'<text x="28" y="54" fill="#94a3b8" font-family="Inter, Segoe UI, Arial, sans-serif" font-size="11">{esc_sub}</text>',
    ]

    if spec.chart_type == "pie":
        cx, cy, radius = 230, 225, 112
        total = sum(max(0.0, p.value) for p in items) or 1.0
        angle = -math.pi / 2.0
        for idx, pt in enumerate(items):
            frac = max(0.0, pt.value) / total
            sweep = frac * 2.0 * math.pi
            x1 = cx + radius * math.cos(angle)
            y1 = cy + radius * math.sin(angle)
            x2 = cx + radius * math.cos(angle + sweep)
            y2 = cy + radius * math.sin(angle + sweep)
            large_arc = 1 if sweep > math.pi else 0
            color = _PALETTE[idx % len(_PALETTE)]
            parts.append(
                f'<path d="M {cx} {cy} L {x1:.2f} {y1:.2f} A {radius} {radius} 0 {large_arc} 1 {x2:.2f} {y2:.2f} Z" '
                f'fill="{color}" stroke="#0f172a" stroke-width="2"/>'
            )
            ly = 118 + idx * 32
            parts.append(f'<rect x="400" y="{ly - 10}" width="12" height="12" rx="3" fill="{color}"/>')
            lbl = html.escape(pt.label[:28])
            vtxt = html.escape(_fmt_value(pt.value, pt.unit or spec.unit))
            parts.append(
                f'<text x="420" y="{ly}" fill="#e2e8f0" font-family="Inter, Segoe UI, Arial, sans-serif" font-size="12">{lbl}: <tspan font-weight="700" fill="#ffffff">{vtxt}</tspan></text>'
            )
            angle += sweep
    elif spec.chart_type == "line":
        left, top, plot_w, plot_h = 72, 84, 646, 250
        vals = [p.value for p in items]
        vmin = min(0.0, min(vals))
        vmax = max(vals)
        span = (vmax - vmin) or 1.0

        # Gridlines
        for step in range(5):
            gy = top + plot_h - (step / 4.0) * plot_h
            gval = vmin + (step / 4.0) * span
            parts.append(f'<line x1="{left}" y1="{gy:.1f}" x2="{left + plot_w}" y2="{gy:.1f}" stroke="#1e293b" stroke-width="1"/>')
            parts.append(
                f'<text x="{left - 10}" y="{gy + 4:.1f}" text-anchor="end" fill="#94a3b8" font-family="Inter, Arial, sans-serif" font-size="10">{html.escape(_fmt_value(gval, spec.unit))}</text>'
            )

        coords: list[tuple[float, float, ChartDataPoint]] = []
        n = len(items)
        for idx, pt in enumerate(items):
            px = left + (idx / max(1, n - 1)) * (plot_w - 40) + 20
            py = top + plot_h - ((pt.value - vmin) / span) * plot_h
            coords.append((px, py, pt))

        poly = " ".join(f"{x:.1f},{y:.1f}" for x, y, _ in coords)
        parts.append(f'<polyline fill="none" stroke="#38bdf8" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" points="{poly}"/>')
        for x, y, pt in coords:
            parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="5" fill="#38bdf8" stroke="#0f172a" stroke-width="2"/>')
            parts.append(
                f'<text x="{x:.1f}" y="{y - 10:.1f}" text-anchor="middle" fill="#f8fafc" font-family="Inter, Arial, sans-serif" font-size="11" font-weight="600">{html.escape(_fmt_value(pt.value, pt.unit or spec.unit))}</text>'
            )
            lbl = html.escape(pt.label[:16])
            parts.append(
                f'<text x="{x:.1f}" y="{top + plot_h + 20}" text-anchor="middle" fill="#cbd5e1" font-family="Inter, Arial, sans-serif" font-size="11">{lbl}</text>'
            )
    else:
        # Bar / Comparison chart (horizontal bars preserve long labels cleanly without overlap)
        left, top, bar_area_w = 210, 82, 460
        row_h = min(38, max(24, int(270 / max(1, len(items)))))
        max_abs = max((abs(p.value) for p in items), default=1.0) or 1.0
        for idx, pt in enumerate(items):
            ry = top + idx * (row_h + 8)
            color = _PALETTE[idx % len(_PALETTE)]
            bar_w = max(4.0, (abs(pt.value) / max_abs) * bar_area_w)
            lbl = html.escape(pt.label[:28])
            val_str = html.escape(_fmt_value(pt.value, pt.unit or spec.unit))
            parts.append(
                f'<text x="{left - 12}" y="{ry + row_h * 0.64:.1f}" text-anchor="end" fill="#e2e8f0" font-family="Inter, Arial, sans-serif" font-size="12">{lbl}</text>'
            )
            parts.append(
                f'<rect x="{left}" y="{ry}" width="{bar_w:.1f}" height="{row_h - 4}" rx="6" fill="{color}"/>'
            )
            parts.append(
                f'<text x="{left + bar_w + 8:.1f}" y="{ry + row_h * 0.64:.1f}" fill="#f8fafc" font-family="Inter, Arial, sans-serif" font-size="12" font-weight="600">{val_str}</text>'
            )

    parts.append(
        f'<text x="28" y="{h - 16}" fill="#64748b" font-family="Inter, Arial, sans-serif" font-size="10">{cite_line}</text>'
    )
    parts.append("</svg>")
    return "\n".join(parts).encode("utf-8")
