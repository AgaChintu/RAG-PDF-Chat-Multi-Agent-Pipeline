"""Professional A4 PDF exporter for Chat Conversations using ReportLab."""

from __future__ import annotations

import html
import io
import os
import textwrap
from datetime import datetime, timezone
from functools import lru_cache
from typing import Any

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    HRFlowable,
    Image as RLImage,
    KeepTogether,
    Paragraph,
    Preformatted,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from .image_resolver import ExportImageResolver, ResolvedExportImage
from .markdown_parser import (
    BlockQuoteBlock,
    CodeBlock,
    HeadingBlock,
    ImageRefBlock,
    InlineSpan,
    ListBlock,
    MarkdownBlock,
    ParagraphBlock,
    TableBlock,
    ThematicBreakBlock,
    parse_markdown_blocks,
)
from .schemas import ChatExportRequest, ExportCompareSide, ExportExchangeItem, ExportVisualRef

_CONTENT_WIDTH = A4[0] - 92.0  # ~503pt printable width on A4 with 46pt L/R margins
_COLOR_PRIMARY = colors.HexColor("#2563EB")
_COLOR_TEXT = colors.HexColor("#111827")
_COLOR_MUTED = colors.HexColor("#4B5563")
_COLOR_BORDER = colors.HexColor("#CBD5E1")
_COLOR_Q_BG = colors.HexColor("#EFF6FF")
_COLOR_CODE_BG = colors.HexColor("#F1F5F9")
_COLOR_QUOTE_BG = colors.HexColor("#F8FAFC")
_COLOR_TBL_HEAD = colors.HexColor("#1E293B")
_COLOR_TBL_ALT = colors.HexColor("#F8FAFC")


@lru_cache(maxsize=1)
def _register_fonts() -> tuple[str, str, bool]:
    """Register Unicode TTF fonts if present on OS; return ``(body_family, mono_family, unicode_ready)``."""
    sans_candidates = [
        (
            r"C:\Windows\Fonts\arial.ttf",
            r"C:\Windows\Fonts\arialbd.ttf",
            r"C:\Windows\Fonts\ariali.ttf",
            r"C:\Windows\Fonts\arialbi.ttf",
        ),
        (
            r"C:\Windows\Fonts\segoeui.ttf",
            r"C:\Windows\Fonts\segoeuib.ttf",
            r"C:\Windows\Fonts\segoeuii.ttf",
            r"C:\Windows\Fonts\segoeuiz.ttf",
        ),
        (
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Oblique.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-BoldOblique.ttf",
        ),
    ]
    mono_candidates = [
        (r"C:\Windows\Fonts\consola.ttf", r"C:\Windows\Fonts\consolab.ttf"),
        (
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
        ),
    ]

    body_family = "Helvetica"
    unicode_ready = False
    for reg, bold, ital, bi in sans_candidates:
        if os.path.isfile(reg) and os.path.isfile(bold):
            try:
                pdfmetrics.registerFont(TTFont("ExportSans", reg))
                pdfmetrics.registerFont(TTFont("ExportSans-Bold", bold))
                pdfmetrics.registerFont(
                    TTFont("ExportSans-Italic", ital if os.path.isfile(ital) else reg)
                )
                pdfmetrics.registerFont(
                    TTFont("ExportSans-BoldItalic", bi if os.path.isfile(bi) else bold)
                )
                pdfmetrics.registerFontFamily(
                    "ExportSans",
                    normal="ExportSans",
                    bold="ExportSans-Bold",
                    italic="ExportSans-Italic",
                    boldItalic="ExportSans-BoldItalic",
                )
                body_family = "ExportSans"
                unicode_ready = True
                break
            except Exception:
                continue

    mono_family = "Courier"
    for reg, bold in mono_candidates:
        if os.path.isfile(reg):
            try:
                pdfmetrics.registerFont(TTFont("ExportMono", reg))
                pdfmetrics.registerFont(
                    TTFont("ExportMono-Bold", bold if os.path.isfile(bold) else reg)
                )
                pdfmetrics.registerFontFamily(
                    "ExportMono",
                    normal="ExportMono",
                    bold="ExportMono-Bold",
                    italic="ExportMono",
                    boldItalic="ExportMono-Bold",
                )
                mono_family = "ExportMono"
                break
            except Exception:
                continue

    return body_family, mono_family, unicode_ready


def _safe_text(text: str, *, unicode_ready: bool) -> str:
    if unicode_ready:
        return text
    return text.encode("latin-1", errors="replace").decode("latin-1")


def _spans_to_rl_markup(
    spans: list[InlineSpan],
    *,
    mono_font: str,
    unicode_ready: bool,
) -> str:
    parts: list[str] = []
    for sp in spans:
        txt = html.escape(_safe_text(sp.text, unicode_ready=unicode_ready), quote=False)
        txt = txt.replace("\n", "<br/>")
        if sp.code:
            txt = f'<font name="{mono_font}" backColor="#F1F5F9" color="#0F172A">{txt}</font>'
        elif sp.is_math:
            txt = f'<font name="{mono_font}" color="#1E40AF">{txt}</font>'
        if sp.bold:
            txt = f"<b>{txt}</b>"
        if sp.italic:
            txt = f"<i>{txt}</i>"
        if sp.underline:
            txt = f"<u>{txt}</u>"
        if sp.strike:
            txt = f"<strike>{txt}</strike>"
        if sp.href and sp.href.startswith(("http://", "https://", "mailto:")):
            safe_href = html.escape(sp.href, quote=True)
            txt = f'<link href="{safe_href}" color="#2563EB"><u>{txt}</u></link>'
        parts.append(txt)
    return "".join(parts)


class _NumberedCanvas(canvas.Canvas):
    """Canvas adding crisp Page X of Y footer after all pages are laid out."""

    def __init__(self, *args: Any, export_footer_left: str = "", **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._saved_page_states: list[dict[str, Any]] = []
        self._footer_left = export_footer_left

    def showPage(self) -> None:
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self) -> None:
        num_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self._draw_footer(num_pages)
            super().showPage()
        super().save()

    def _draw_footer(self, total_pages: int) -> None:
        page_num = self._pageNumber
        body_font, _, _ = _register_fonts()
        self.saveState()
        self.setStrokeColor(_COLOR_BORDER)
        self.setLineWidth(0.6)
        self.line(46, 38, A4[0] - 46, 38)
        self.setFont(body_font, 8.5)
        self.setFillColor(_COLOR_MUTED)
        self.drawString(46, 25, self._footer_left[:88])
        self.drawRightString(A4[0] - 46, 25, f"Page {page_num} of {total_pages}")
        self.restoreState()


def _build_styles() -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()
    body_font, mono_font, _ = _register_fonts()
    return {
        "title": ParagraphStyle(
            "ExpTitle",
            parent=base["Title"],
            fontName=body_font,
            fontSize=20,
            leading=24,
            textColor=_COLOR_TEXT,
            alignment=TA_LEFT,
            spaceAfter=4,
        ),
        "meta": ParagraphStyle(
            "ExpMeta",
            fontName=body_font,
            fontSize=9.5,
            leading=13,
            textColor=_COLOR_MUTED,
        ),
        "qa_header": ParagraphStyle(
            "ExpQAHeader",
            fontName=body_font,
            fontSize=12.5,
            leading=16,
            textColor=_COLOR_PRIMARY,
        ),
        "question": ParagraphStyle(
            "ExpQuestion",
            fontName=body_font,
            fontSize=10.5,
            leading=14.5,
            textColor=_COLOR_TEXT,
        ),
        "body": ParagraphStyle(
            "ExpBody",
            fontName=body_font,
            fontSize=10,
            leading=14.5,
            textColor=_COLOR_TEXT,
            spaceAfter=5,
        ),
        "h1": ParagraphStyle(
            "ExpH1",
            fontName=body_font,
            fontSize=14,
            leading=18,
            textColor=_COLOR_TEXT,
            spaceBefore=7,
            spaceAfter=4,
        ),
        "h2": ParagraphStyle(
            "ExpH2",
            fontName=body_font,
            fontSize=12.5,
            leading=16.5,
            textColor=_COLOR_TEXT,
            spaceBefore=6,
            spaceAfter=3,
        ),
        "h3": ParagraphStyle(
            "ExpH3",
            fontName=body_font,
            fontSize=11,
            leading=15,
            textColor=_COLOR_TEXT,
            spaceBefore=5,
            spaceAfter=2.5,
        ),
        "quote": ParagraphStyle(
            "ExpQuote",
            fontName=body_font,
            fontSize=9.8,
            leading=14,
            textColor=colors.HexColor("#334155"),
        ),
        "code": ParagraphStyle(
            "ExpCode",
            fontName=mono_font,
            fontSize=8.3,
            leading=11.5,
            textColor=colors.HexColor("#0F172A"),
        ),
        "table_head": ParagraphStyle(
            "ExpTblHead",
            fontName=body_font,
            fontSize=9,
            leading=12,
            textColor=colors.white,
        ),
        "table_cell": ParagraphStyle(
            "ExpTblCell",
            fontName=body_font,
            fontSize=9,
            leading=12.5,
            textColor=_COLOR_TEXT,
        ),
        "caption": ParagraphStyle(
            "ExpCaption",
            fontName=body_font,
            fontSize=8.8,
            leading=12,
            textColor=_COLOR_MUTED,
        ),
        "source": ParagraphStyle(
            "ExpSource",
            fontName=body_font,
            fontSize=9,
            leading=12.5,
            textColor=colors.HexColor("#1E3A8A"),
        ),
    }


def _wrap_code_lines(code: str, max_cols: int = 88) -> str:
    wrapped: list[str] = []
    for raw_line in (code or "").splitlines():
        if len(raw_line) <= max_cols:
            wrapped.append(raw_line)
        else:
            indent_len = len(raw_line) - len(raw_line.lstrip(" "))
            cont_indent = " " * min(indent_len + 2, 12)
            parts = textwrap.wrap(
                raw_line,
                width=max_cols,
                subsequent_indent=cont_indent,
                break_long_words=True,
                break_on_hyphens=False,
            )
            wrapped.extend(parts or [""])
    return "\n".join(wrapped) if wrapped else " "


def _image_flowables(
    img: ResolvedExportImage,
    *,
    styles: dict[str, ParagraphStyle],
    unicode_ready: bool,
    max_width: float = _CONTENT_WIDTH - 12.0,
    max_height: float = 290.0,
) -> list[Any]:
    aspect = float(img.height) / float(max(1, img.width))
    draw_w = min(max_width, float(img.width) * 0.65)
    draw_w = max(draw_w, min(max_width, 280.0))
    draw_h = draw_w * aspect
    if draw_h > max_height:
        draw_h = max_height
        draw_w = draw_h / max(aspect, 0.01)

    rl_img = RLImage(io.BytesIO(img.image_bytes), width=draw_w, height=draw_h)
    rl_img.hAlign = "LEFT"
    block_items: list[Any] = [rl_img]

    caption_parts: list[str] = []
    if img.caption:
        caption_parts.append(f"<b>{html.escape(_safe_text(img.caption, unicode_ready=unicode_ready))}</b>")
    if img.takeaway:
        caption_parts.append(html.escape(_safe_text(img.takeaway, unicode_ready=unicode_ready)))
    if img.citations:
        cites = ", ".join(html.escape(_safe_text(c, unicode_ready=unicode_ready)) for c in img.citations[:5])
        caption_parts.append(f"<i>Visual sources: {cites}</i>")

    if caption_parts:
        block_items.append(Spacer(1, 3))
        block_items.append(Paragraph(" — ".join(caption_parts), styles["caption"]))

    framed = Table([[item] for item in block_items], colWidths=[_CONTENT_WIDTH])
    framed.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FFFFFF")),
                ("BOX", (0, 0), (-1, -1), 0.7, _COLOR_BORDER),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    return [Spacer(1, 5), framed, Spacer(1, 6)]


def _blocks_to_flowables(
    blocks: list[MarkdownBlock],
    *,
    styles: dict[str, ParagraphStyle],
    mono_font: str,
    unicode_ready: bool,
    resolver: ExportImageResolver,
    avail_width: float = _CONTENT_WIDTH,
    list_depth: int = 0,
) -> list[Any]:
    flowables: list[Any] = []

    for blk in blocks:
        if isinstance(blk, HeadingBlock):
            style_key = "h1" if blk.level <= 1 else ("h2" if blk.level == 2 else "h3")
            markup = _spans_to_rl_markup(blk.spans, mono_font=mono_font, unicode_ready=unicode_ready)
            if markup.strip():
                flowables.append(Paragraph(f"<b>{markup}</b>", styles[style_key]))

        elif isinstance(blk, ParagraphBlock):
            markup = _spans_to_rl_markup(blk.spans, mono_font=mono_font, unicode_ready=unicode_ready)
            if markup.strip():
                flowables.append(Paragraph(markup, styles["body"]))

        elif isinstance(blk, CodeBlock):
            body_font, _, _ = _register_fonts()
            code_rows: list[list[Any]] = []
            if blk.language:
                lang_lbl = html.escape(_safe_text(blk.language.upper(), unicode_ready=unicode_ready))
                code_rows.append(
                    [
                        Paragraph(
                            f'<font name="{body_font}" size="7.8" color="#475569"><b>{lang_lbl}</b></font>',
                            styles["caption"],
                        )
                    ]
                )
            wrapped_code = _wrap_code_lines(_safe_text(blk.code, unicode_ready=unicode_ready), max_cols=86)
            code_rows.append([Preformatted(wrapped_code, styles["code"])])
            tbl = Table(code_rows, colWidths=[avail_width])
            tbl.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, -1), _COLOR_CODE_BG),
                        ("BOX", (0, 0), (-1, -1), 0.7, _COLOR_BORDER),
                        ("LEFTPADDING", (0, 0), (-1, -1), 8),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                        ("TOPPADDING", (0, 0), (-1, -1), 6),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                    ]
                )
            )
            flowables.extend([Spacer(1, 3), tbl, Spacer(1, 5)])

        elif isinstance(blk, BlockQuoteBlock):
            inner = _blocks_to_flowables(
                blk.blocks,
                styles=styles,
                mono_font=mono_font,
                unicode_ready=unicode_ready,
                resolver=resolver,
                avail_width=max(120.0, avail_width - 18.0),
                list_depth=list_depth,
            )
            if inner:
                q_tbl = Table([[inner]], colWidths=[avail_width])
                q_tbl.setStyle(
                    TableStyle(
                        [
                            ("BACKGROUND", (0, 0), (-1, -1), _COLOR_QUOTE_BG),
                            ("LINEBEFORE", (0, 0), (0, -1), 3.0, colors.HexColor("#94A3B8")),
                            ("LEFTPADDING", (0, 0), (-1, -1), 10),
                            ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                            ("TOPPADDING", (0, 0), (-1, -1), 5),
                            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                        ]
                    )
                )
                flowables.extend([Spacer(1, 3), q_tbl, Spacer(1, 5)])

        elif isinstance(blk, ListBlock):
            indent = 16.0 + (list_depth * 14.0)
            bullet_style = ParagraphStyle(
                f"ExpListItem_{list_depth}",
                parent=styles["body"],
                leftIndent=indent,
                firstLineIndent=-11.0,
                spaceAfter=3,
            )
            for idx, item in enumerate(blk.items):
                marker = f"{blk.start + idx}." if blk.ordered else "•"
                sub_blocks = item.blocks
                first_handled = False
                for sub in sub_blocks:
                    if not first_handled and isinstance(sub, ParagraphBlock):
                        markup = _spans_to_rl_markup(
                            sub.spans, mono_font=mono_font, unicode_ready=unicode_ready
                        )
                        flowables.append(Paragraph(f"<b>{marker}</b> {markup}", bullet_style))
                        first_handled = True
                    elif isinstance(sub, ListBlock):
                        flowables.extend(
                            _blocks_to_flowables(
                                [sub],
                                styles=styles,
                                mono_font=mono_font,
                                unicode_ready=unicode_ready,
                                resolver=resolver,
                                avail_width=avail_width,
                                list_depth=list_depth + 1,
                            )
                        )
                    else:
                        nested = _blocks_to_flowables(
                            [sub],
                            styles=styles,
                            mono_font=mono_font,
                            unicode_ready=unicode_ready,
                            resolver=resolver,
                            avail_width=max(120.0, avail_width - indent),
                            list_depth=list_depth + 1,
                        )
                        flowables.extend(nested)
                        first_handled = True
                if not sub_blocks:
                    flowables.append(Paragraph(f"<b>{marker}</b>", bullet_style))
            flowables.append(Spacer(1, 3))

        elif isinstance(blk, TableBlock):
            all_rows: list[list[list[InlineSpan]]] = []
            has_header = bool(blk.headers)
            if blk.headers:
                all_rows.append(blk.headers)
            all_rows.extend(blk.rows)
            if not all_rows:
                continue
            num_cols = max((len(r) for r in all_rows), default=1)
            # Compute proportional column widths based on max text length per column
            col_scores = [8] * num_cols
            for r in all_rows:
                for ci in range(num_cols):
                    cell = r[ci] if ci < len(r) else []
                    txt_len = sum(len(s.text) for s in cell)
                    col_scores[ci] = max(col_scores[ci], min(txt_len, 60))
            score_sum = float(sum(col_scores) or 1)
            col_widths = [max(48.0, (s / score_sum) * avail_width) for s in col_scores]
            # Normalize strictly to avail_width
            scale = avail_width / sum(col_widths)
            col_widths = [w * scale for w in col_widths]

            table_data: list[list[Paragraph]] = []
            for ri, r in enumerate(all_rows):
                p_style = styles["table_head"] if (ri == 0 and has_header) else styles["table_cell"]
                row_cells: list[Paragraph] = []
                for ci in range(num_cols):
                    spans = r[ci] if ci < len(r) else []
                    markup = _spans_to_rl_markup(
                        spans, mono_font=mono_font, unicode_ready=unicode_ready
                    )
                    if ri == 0 and has_header:
                        markup = f"<b>{markup}</b>"
                    row_cells.append(Paragraph(markup or "&nbsp;", p_style))
                table_data.append(row_cells)

            tbl = Table(table_data, colWidths=col_widths, repeatRows=1 if has_header else 0)
            ts_cmds: list[tuple[Any, ...]] = [
                ("GRID", (0, 0), (-1, -1), 0.5, _COLOR_BORDER),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
            if has_header:
                ts_cmds.append(("BACKGROUND", (0, 0), (-1, 0), _COLOR_TBL_HEAD))
            for ri in range(1 if has_header else 0, len(table_data)):
                if ri % 2 == 1:
                    ts_cmds.append(("BACKGROUND", (0, ri), (-1, ri), _COLOR_TBL_ALT))
            tbl.setStyle(TableStyle(ts_cmds))
            flowables.extend([Spacer(1, 3), tbl, Spacer(1, 6)])

        elif isinstance(blk, ImageRefBlock):
            resolved = resolver.resolve_markdown_image_src(blk.src, blk.alt)
            if resolved is not None:
                flowables.extend(
                    _image_flowables(resolved, styles=styles, unicode_ready=unicode_ready)
                )
            else:
                alt_txt = html.escape(_safe_text(blk.alt or "Image", unicode_ready=unicode_ready))
                flowables.append(Paragraph(f"<i>[Embedded image: {alt_txt}]</i>", styles["caption"]))

        elif isinstance(blk, ThematicBreakBlock):
            flowables.extend([Spacer(1, 4), HRFlowable(width="100%", thickness=0.6, color=_COLOR_BORDER), Spacer(1, 4)])

    return flowables


def _sources_flowable(
    sources: list[str],
    *,
    styles: dict[str, ParagraphStyle],
    unicode_ready: bool,
) -> list[Any]:
    clean = [s.strip() for s in sources if s and s.strip()]
    if not clean:
        return []
    parts: list[str] = ["<b>Cited Sources:</b> "]
    formatted: list[str] = []
    for src in clean:
        disp = f"Page {int(src) + 1}" if src.lstrip("-").isdigit() and src.isdigit() else src
        esc_disp = html.escape(_safe_text(disp, unicode_ready=unicode_ready))
        if src.startswith(("http://", "https://")):
            href = html.escape(src, quote=True)
            formatted.append(f'<link href="{href}" color="#2563EB"><u>{esc_disp}</u></link>')
        else:
            formatted.append(esc_disp)
    parts.append(" &nbsp;•&nbsp; ".join(formatted))
    box = Table([[Paragraph("".join(parts), styles["source"])]], colWidths=[_CONTENT_WIDTH])
    box.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F8FAFC")),
                ("BOX", (0, 0), (-1, -1), 0.5, _COLOR_BORDER),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    return [Spacer(1, 4), box]


def _visual_flowables(
    visual: ExportVisualRef | None,
    *,
    resolver: ExportImageResolver,
    styles: dict[str, ParagraphStyle],
    unicode_ready: bool,
) -> list[Any]:
    outcome = resolver.resolve_visual_ref(visual)
    out: list[Any] = []
    for img in outcome.images:
        out.extend(_image_flowables(img, styles=styles, unicode_ready=unicode_ready))
    for note in outcome.unavailable_notes:
        out.append(
            Paragraph(
                f"<i>[{html.escape(_safe_text(note, unicode_ready=unicode_ready))}]</i>",
                styles["caption"],
            )
        )
    return out


def _render_compare_side(
    label: str,
    side: ExportCompareSide,
    *,
    styles: dict[str, ParagraphStyle],
    mono_font: str,
    unicode_ready: bool,
    resolver: ExportImageResolver,
) -> list[Any]:
    out: list[Any] = []
    meta_bits = [b for b in [side.provider_used, side.model_used] if b]
    if side.processing_time is not None:
        meta_bits.append(f"{side.processing_time:.2f}s")
    sub = f" ({' · '.join(meta_bits)})" if meta_bits else ""
    out.append(
        Paragraph(
            f"<b>{html.escape(label)}</b>{html.escape(_safe_text(sub, unicode_ready=unicode_ready))}",
            styles["h3"],
        )
    )
    blocks = parse_markdown_blocks(side.answer)
    out.extend(
        _blocks_to_flowables(
            blocks,
            styles=styles,
            mono_font=mono_font,
            unicode_ready=unicode_ready,
            resolver=resolver,
        )
    )
    out.extend(_visual_flowables(side.visual, resolver=resolver, styles=styles, unicode_ready=unicode_ready))
    out.extend(_sources_flowable(side.sources, styles=styles, unicode_ready=unicode_ready))
    return out


def generate_conversation_pdf(
    request: ChatExportRequest,
    *,
    session_id: str,
) -> bytes:
    """Render selected conversation Q&A exchanges into a styled A4 PDF document."""
    selected = request.select_ordered_exchanges()
    if not selected:
        raise ValueError("No Q&A exchanges selected for export.")

    body_font, mono_font, unicode_ready = _register_fonts()
    styles = _build_styles()
    resolver = ExportImageResolver(session_id=session_id)

    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    conv_title = (request.conversation_title or request.session_name or "").strip()

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=46,
        rightMargin=46,
        topMargin=48,
        bottomMargin=52,
        title="Conversation Export",
        author="RAG PDF Chat",
    )

    story: list[Any] = []
    # Title Header Banner
    banner_rows: list[list[Any]] = [
        [Paragraph("<b>Conversation Export</b>", styles["title"])]
    ]
    if conv_title:
        banner_rows.append(
            [
                Paragraph(
                    f"<b>Document / Session:</b> {html.escape(_safe_text(conv_title, unicode_ready=unicode_ready))}",
                    styles["meta"],
                )
            ]
        )
    banner_rows.append(
        [
            Paragraph(
                f"Exported: {html.escape(now_str)} &nbsp;&bull;&nbsp; Selected Q&amp;A Pairs: {len(selected)}",
                styles["meta"],
            )
        ]
    )
    banner = Table(banner_rows, colWidths=[_CONTENT_WIDTH])
    banner.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), _COLOR_QUOTE_BG),
                ("BOX", (0, 0), (-1, -1), 0.8, _COLOR_BORDER),
                ("LINEABOVE", (0, 0), (-1, 0), 3.0, _COLOR_PRIMARY),
                ("LEFTPADDING", (0, 0), (-1, -1), 12),
                ("RIGHTPADDING", (0, 0), (-1, -1), 12),
                ("TOPPADDING", (0, 0), (-1, 0), 10),
                ("BOTTOMPADDING", (0, -1), (-1, -1), 10),
                ("TOPPADDING", (0, 1), (-1, -1), 2),
                ("BOTTOMPADDING", (0, 0), (-1, -2), 2),
            ]
        )
    )
    story.extend([banner, Spacer(1, 14)])

    for pos, item in enumerate(selected, start=1):
        meta_parts: list[str] = []
        if item.timestamp:
            meta_parts.append(item.timestamp)
        if item.pipeline_used:
            meta_parts.append("Intelligent RAG" if item.pipeline_used == "intelligent" else "Existing RAG")
        if item.provider_used:
            meta_parts.append(item.provider_used)
        if item.model_used:
            meta_parts.append(item.model_used)
        if item.status == "interrupted":
            meta_parts.append("Interrupted")
        meta_line = " • ".join(meta_parts)

        header_flowables: list[Any] = [
            Paragraph(f"<b>Q&amp;A {item.index}</b>", styles["qa_header"]),
        ]
        if meta_line:
            header_flowables.append(
                Paragraph(html.escape(_safe_text(meta_line, unicode_ready=unicode_ready)), styles["meta"])
            )

        q_html = html.escape(_safe_text(item.question.strip(), unicode_ready=unicode_ready)).replace("\n", "<br/>")
        q_box = Table(
            [[Paragraph(f"<b>User Question:</b><br/>{q_html}", styles["question"])]],
            colWidths=[_CONTENT_WIDTH],
        )
        q_box.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), _COLOR_Q_BG),
                    ("LINEBEFORE", (0, 0), (0, -1), 3.0, _COLOR_PRIMARY),
                    ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#BFDBFE")),
                    ("LEFTPADDING", (0, 0), (-1, -1), 10),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                    ("TOPPADDING", (0, 0), (-1, -1), 7),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
                ]
            )
        )
        story.append(KeepTogether(header_flowables + [Spacer(1, 4), q_box, Spacer(1, 7)]))

        if item.comparison and (item.comparison.existing or item.comparison.intelligent):
            if item.comparison.existing:
                story.extend(
                    _render_compare_side(
                        "Existing RAG (Baseline)",
                        item.comparison.existing,
                        styles=styles,
                        mono_font=mono_font,
                        unicode_ready=unicode_ready,
                        resolver=resolver,
                    )
                )
            if item.comparison.intelligent:
                story.append(Spacer(1, 6))
                story.extend(
                    _render_compare_side(
                        "Intelligent RAG",
                        item.comparison.intelligent,
                        styles=styles,
                        mono_font=mono_font,
                        unicode_ready=unicode_ready,
                        resolver=resolver,
                    )
                )
        else:
            story.append(Paragraph("<b>AI Answer</b>", styles["h3"]))
            blocks = parse_markdown_blocks(item.answer)
            if blocks:
                story.extend(
                    _blocks_to_flowables(
                        blocks,
                        styles=styles,
                        mono_font=mono_font,
                        unicode_ready=unicode_ready,
                        resolver=resolver,
                    )
                )
            elif item.answer.strip():
                plain_html = html.escape(_safe_text(item.answer.strip(), unicode_ready=unicode_ready)).replace("\n", "<br/>")
                story.append(Paragraph(plain_html, styles["body"]))

            story.extend(
                _visual_flowables(item.visual, resolver=resolver, styles=styles, unicode_ready=unicode_ready)
            )
            story.extend(_sources_flowable(item.sources, styles=styles, unicode_ready=unicode_ready))

        if pos < len(selected):
            story.extend(
                [
                    Spacer(1, 10),
                    HRFlowable(width="100%", thickness=0.8, color=_COLOR_BORDER),
                    Spacer(1, 12),
                ]
            )

    footer_text = f"RAG PDF Chat — Conversation Export ({now_str})"
    doc.build(
        story,
        canvasmaker=lambda *args, **kwargs: _NumberedCanvas(
            *args, export_footer_left=footer_text, **kwargs
        ),
    )
    return buf.getvalue()
