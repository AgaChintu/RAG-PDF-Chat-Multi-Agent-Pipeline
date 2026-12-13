"""Secure Image & Chart Resolver for Chat Export (PDF & DOCX).

Retrieves AI-generated visuals and charts strictly through ``VisualImageStorage``
using validated ``session_id`` ownership and ``visual_id`` identifiers.
Never fetches arbitrary client URLs or unvalidated filesystem paths.
"""

from __future__ import annotations

import io
import logging
import math
import os
import re
from dataclasses import dataclass, field
from typing import Any

from PIL import Image, ImageDraw, ImageFont, ImageOps

from ..config import Settings, get_settings
from ..visual_generation.image_storage import VisualImageStorage, validate_visual_id
from ..visual_generation.schemas import ChartSeriesSpec
from .schemas import ExportVisualRef

logger = logging.getLogger(__name__)

_VISUAL_URL_ID_RE = re.compile(r"/visuals/generated/([A-Za-z0-9_-]{8,96})(?:\b|[/?#]|$)")
_PALETTE = [
    (37, 99, 235),    # blue
    (16, 185, 129),   # emerald
    (124, 58, 237),   # violet
    (245, 158, 11),   # amber
    (225, 29, 72),    # rose
    (13, 148, 136),   # teal
    (79, 70, 229),    # indigo
    (234, 88, 12),    # orange
]


@dataclass
class ResolvedExportImage:
    """Normalized raster image ready to embed into PDF or DOCX."""

    image_bytes: bytes
    width: int
    height: int
    mime_type: str = "image/png"
    caption: str | None = None
    takeaway: str | None = None
    citations: list[str] = field(default_factory=list)


@dataclass
class VisualResolutionOutcome:
    """Resolved images plus graceful warnings for missing/unavailable assets."""

    images: list[ResolvedExportImage] = field(default_factory=list)
    unavailable_notes: list[str] = field(default_factory=list)


def _extract_visual_id_from_url(url: str | None) -> str | None:
    if not url:
        return None
    m = _VISUAL_URL_ID_RE.search(url.strip())
    if not m:
        return None
    try:
        return validate_visual_id(m.group(1))
    except ValueError:
        return None


def _load_pil_font(size: int, *, bold: bool = False) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    candidates = (
        [
            r"C:\Windows\Fonts\segoeuib.ttf",
            r"C:\Windows\Fonts\arialbd.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ]
        if bold
        else [
            r"C:\Windows\Fonts\segoeui.ttf",
            r"C:\Windows\Fonts\arial.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ]
    )
    for path in candidates:
        if os.path.isfile(path):
            try:
                return ImageFont.truetype(path, size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def _fmt_chart_value(val: float, unit: str | None) -> str:
    txt = f"{int(val)}" if float(val).is_integer() else f"{val:.2f}".rstrip("0").rstrip(".")
    if not unit:
        return txt
    if unit.startswith("$"):
        return f"${txt}{unit[1:]}"
    if unit == "%":
        return f"{txt}%"
    return f"{txt} {unit}"


def render_chart_spec_png(spec: ChartSeriesSpec) -> tuple[bytes, int, int]:
    """Render a ``ChartSeriesSpec`` deterministically to a crisp 1400x760 PNG."""
    w, h = 1400, 760
    img = Image.new("RGB", (w, h), (255, 255, 255))
    draw = ImageDraw.Draw(img)

    font_title = _load_pil_font(30, bold=True)
    font_sub = _load_pil_font(20, bold=False)
    font_label = _load_pil_font(20, bold=False)
    font_val = _load_pil_font(20, bold=True)
    font_foot = _load_pil_font(17, bold=False)

    # Subtle rounded border frame
    draw.rounded_rectangle([8, 8, w - 9, h - 9], radius=16, outline=(209, 213, 219), width=2, fill=(248, 250, 252))
    draw.text((42, 32), spec.title[:80], fill=(17, 24, 39), font=font_title)
    if spec.subtitle:
        draw.text((42, 72), spec.subtitle[:96], fill=(75, 85, 99), font=font_sub)

    items = spec.items[:10]
    plot_left, plot_top, plot_right, plot_bottom = 60, 128, w - 60, h - 82

    if spec.chart_type == "pie" and items:
        total = sum(max(0.0, p.value) for p in items) or 1.0
        cx, cy, radius = 340, (plot_top + plot_bottom) // 2, 195
        bbox = [cx - radius, cy - radius, cx + radius, cy + radius]
        angle = -90.0
        for idx, pt in enumerate(items):
            frac = max(0.0, pt.value) / total
            sweep = frac * 360.0
            color = _PALETTE[idx % len(_PALETTE)]
            if sweep > 0.2:
                draw.pieslice(bbox, start=angle, end=angle + sweep, fill=color, outline=(255, 255, 255), width=3)
            angle += sweep
            # Legend entry on right side
            ly = 160 + idx * 46
            lx = 640
            draw.rounded_rectangle([lx, ly + 4, lx + 24, ly + 28], radius=4, fill=color)
            lbl = pt.label[:38]
            val_txt = f"{_fmt_chart_value(pt.value, pt.unit or spec.unit)} ({frac * 100:.1f}%)"
            draw.text((lx + 38, ly + 4), f"{lbl}: {val_txt}", fill=(17, 24, 39), font=font_label)
    elif spec.chart_type == "line" and items:
        vals = [p.value for p in items]
        min_v = min(0.0, min(vals))
        max_v = max(vals)
        span = (max_v - min_v) or 1.0
        chart_l, chart_r = 120, plot_right - 40
        chart_t, chart_b = plot_top + 25, plot_bottom - 55
        # Grid lines
        for step in range(5):
            gy = int(chart_b - (step / 4.0) * (chart_b - chart_t))
            draw.line([(chart_l, gy), (chart_r, gy)], fill=(226, 232, 240), width=2)
            tick = min_v + (step / 4.0) * span
            draw.text((34, gy - 12), f"{tick:.0f}", fill=(75, 85, 99), font=font_foot)
        coords: list[tuple[int, int]] = []
        n = max(1, len(items) - 1)
        for idx, pt in enumerate(items):
            px = int(chart_l + (idx / n) * (chart_r - chart_l)) if len(items) > 1 else (chart_l + chart_r) // 2
            py = int(chart_b - ((pt.value - min_v) / span) * (chart_b - chart_t))
            coords.append((px, py))
        if len(coords) >= 2:
            draw.line(coords, fill=(37, 99, 235), width=5)
        for idx, (px, py) in enumerate(coords):
            draw.ellipse([px - 9, py - 9, px + 9, py + 9], fill=(37, 99, 235), outline=(255, 255, 255), width=3)
            val_s = _fmt_chart_value(items[idx].value, items[idx].unit or spec.unit)
            draw.text((px - 22, py - 34), val_s, fill=(17, 24, 39), font=font_val)
            lbl = items[idx].label[:14]
            draw.text((px - 42, chart_b + 14), lbl, fill=(55, 65, 81), font=font_foot)
    elif items:
        # Horizontal bar / comparison chart: readable even for long labels
        max_v = max((abs(p.value) for p in items), default=1.0) or 1.0
        row_count = len(items)
        avail_h = plot_bottom - plot_top - 10
        row_h = max(38, min(68, avail_h // max(1, row_count)))
        bar_left = 410
        bar_max_w = plot_right - bar_left - 160
        for idx, pt in enumerate(items):
            ry = plot_top + idx * row_h + 6
            lbl = pt.label[:30] + ("…" if len(pt.label) > 30 else "")
            draw.text((48, ry + 8), lbl, fill=(17, 24, 39), font=font_label)
            bar_w = max(8, int((max(0.0, pt.value) / max_v) * bar_max_w))
            color = _PALETTE[idx % len(_PALETTE)]
            bar_h = min(34, row_h - 14)
            draw.rounded_rectangle([bar_left, ry + 6, bar_left + bar_max_w, ry + 6 + bar_h], radius=6, fill=(229, 231, 235))
            draw.rounded_rectangle([bar_left, ry + 6, bar_left + bar_w, ry + 6 + bar_h], radius=6, fill=color)
            val_txt = _fmt_chart_value(pt.value, pt.unit or spec.unit)
            draw.text((bar_left + bar_max_w + 18, ry + 8), val_txt, fill=(17, 24, 39), font=font_val)

    cite_text = (
        "Sources: " + ", ".join(spec.source_citations[:4])
        if spec.source_citations
        else "Generated from verified numbers in RAG final answer"
    )
    draw.text((42, h - 48), cite_text[:115], fill=(75, 85, 99), font=font_foot)

    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue(), w, h


class ExportImageResolver:
    """Session-scoped image & chart loader with per-request deduplication cache."""

    def __init__(self, session_id: str, settings: Settings | None = None) -> None:
        self.session_id = session_id
        self.settings = settings or get_settings()
        self.storage = VisualImageStorage(self.settings)
        self._cache: dict[str, ResolvedExportImage | None] = {}

    def _normalize_raster_bytes(self, raw_bytes: bytes) -> tuple[bytes, int, int, str]:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            img = ImageOps.exif_transpose(img)
            width, height = img.size
            if img.mode in ("RGBA", "LA", "P"):
                bg = Image.new("RGB", img.size, (255, 255, 255))
                if img.mode == "P":
                    img = img.convert("RGBA")
                bg.paste(img, mask=img.split()[-1] if img.mode in ("RGBA", "LA") else None)
                img = bg
            elif img.mode != "RGB":
                img = img.convert("RGB")
            out = io.BytesIO()
            img.save(out, format="PNG", optimize=True)
            return out.getvalue(), max(1, width), max(1, height), "image/png"

    def resolve_visual_id(
        self,
        visual_id: str,
        *,
        fallback_chart_spec: ChartSeriesSpec | None = None,
        caption: str | None = None,
        takeaway: str | None = None,
        citations: list[str] | None = None,
    ) -> ResolvedExportImage | None:
        cache_key = f"vid:{visual_id}"
        if cache_key in self._cache:
            return self._cache[cache_key]

        rec_pair = None
        try:
            rec_pair = self.storage.get_visual_record(
                session_id=self.session_id,
                visual_id=visual_id,
            )
        except Exception as exc:
            logger.warning("Visual lookup failed for %s: %s", visual_id, exc)
            rec_pair = None

        if rec_pair is None:
            if fallback_chart_spec is not None and len(fallback_chart_spec.items) >= 2:
                png_bytes, w, h = render_chart_spec_png(fallback_chart_spec)
                resolved = ResolvedExportImage(
                    image_bytes=png_bytes,
                    width=w,
                    height=h,
                    mime_type="image/png",
                    caption=caption or fallback_chart_spec.title,
                    takeaway=takeaway,
                    citations=list(citations or fallback_chart_spec.source_citations),
                )
                self._cache[cache_key] = resolved
                return resolved
            self._cache[cache_key] = None
            return None

        rec, file_path = rec_pair
        mime = str(rec.get("mime_type") or "").lower()
        meta = rec.get("metadata") if isinstance(rec.get("metadata"), dict) else {}
        overlay_meta = meta.get("overlay") if isinstance(meta.get("overlay"), dict) else {}
        eff_caption = caption or overlay_meta.get("title")
        eff_takeaway = takeaway or overlay_meta.get("key_takeaway")
        eff_citations = list(citations or overlay_meta.get("citations") or [])

        if mime == "image/svg+xml" or file_path.suffix.lower() == ".svg":
            spec = fallback_chart_spec
            if spec is None and isinstance(meta.get("chart_spec"), dict):
                try:
                    spec = ChartSeriesSpec.model_validate(meta["chart_spec"])
                except Exception:
                    spec = None
            if spec is not None and len(spec.items) >= 2:
                png_bytes, w, h = render_chart_spec_png(spec)
                resolved = ResolvedExportImage(
                    image_bytes=png_bytes,
                    width=w,
                    height=h,
                    mime_type="image/png",
                    caption=eff_caption or spec.title,
                    takeaway=eff_takeaway,
                    citations=eff_citations or list(spec.source_citations),
                )
                self._cache[cache_key] = resolved
                return resolved
            self._cache[cache_key] = None
            return None

        try:
            raw_bytes = file_path.read_bytes()
            png_bytes, w, h, norm_mime = self._normalize_raster_bytes(raw_bytes)
            resolved = ResolvedExportImage(
                image_bytes=png_bytes,
                width=w,
                height=h,
                mime_type=norm_mime,
                caption=eff_caption,
                takeaway=eff_takeaway,
                citations=eff_citations,
            )
            self._cache[cache_key] = resolved
            return resolved
        except Exception as exc:
            logger.warning("Failed reading/decoding raster visual %s: %s", visual_id, exc)
            self._cache[cache_key] = None
            return None

    def resolve_visual_ref(self, visual: ExportVisualRef | None) -> VisualResolutionOutcome:
        """Resolve all generated images & charts associated with an answer."""
        outcome = VisualResolutionOutcome()
        if visual is None:
            return outcome

        status = (visual.visual_status or "").lower()
        if status in ("skipped", "off", "pending", "processing"):
            return outcome

        caption = visual.overlay.title if visual.overlay else None
        takeaway = visual.overlay.key_takeaway if visual.overlay else None
        citations = list(visual.overlay.citations) if visual.overlay else []

        chart_id = _extract_visual_id_from_url(visual.chart_url)
        img_id = _extract_visual_id_from_url(visual.image_url) or (
            visual.visual_id.strip() if visual.visual_id else None
        )

        # Preserve order: chart first (if mixed/data), then FLUX artwork
        seen_ids: set[str] = set()
        if chart_id:
            seen_ids.add(chart_id)
            img = self.resolve_visual_id(
                chart_id,
                fallback_chart_spec=visual.chart_spec,
                caption=visual.chart_spec.title if visual.chart_spec else caption,
                takeaway=takeaway,
                citations=citations,
            )
            if img is not None:
                outcome.images.append(img)
            else:
                outcome.unavailable_notes.append(f"Chart visual '{chart_id}' could not be loaded from session storage.")
        elif visual.chart_spec is not None and len(visual.chart_spec.items) >= 2:
            png_bytes, w, h = render_chart_spec_png(visual.chart_spec)
            outcome.images.append(
                ResolvedExportImage(
                    image_bytes=png_bytes,
                    width=w,
                    height=h,
                    mime_type="image/png",
                    caption=visual.chart_spec.title,
                    takeaway=takeaway,
                    citations=citations or list(visual.chart_spec.source_citations),
                )
            )

        if img_id and img_id not in seen_ids:
            try:
                safe_vid = validate_visual_id(img_id)
                img = self.resolve_visual_id(
                    safe_vid,
                    fallback_chart_spec=visual.chart_spec if not chart_id else None,
                    caption=caption,
                    takeaway=takeaway,
                    citations=citations,
                )
                if img is not None:
                    outcome.images.append(img)
                elif status == "completed" or visual.image_url:
                    outcome.unavailable_notes.append(
                        f"Generated image '{safe_vid}' is unavailable in this session storage."
                    )
            except ValueError:
                outcome.unavailable_notes.append("Referenced generated image identifier is invalid.")
        elif not outcome.images and status == "completed" and (visual.image_url or visual.chart_url):
            outcome.unavailable_notes.append("Referenced image could not be resolved.")

        return outcome

    def resolve_markdown_image_src(self, src: str, alt: str) -> ResolvedExportImage | None:
        """Resolve an inline markdown image ONLY if it references a valid session visual."""
        vid = _extract_visual_id_from_url(src)
        if not vid:
            return None
        return self.resolve_visual_id(vid, caption=alt or None)
