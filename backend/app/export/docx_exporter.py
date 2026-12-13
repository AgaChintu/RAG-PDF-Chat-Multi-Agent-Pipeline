"""Editable Microsoft Word (DOCX) exporter for Chat Conversations."""

from __future__ import annotations

import io
from datetime import datetime, timezone

import docx
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Mm, Pt, RGBColor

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
from .schemas import ChatExportRequest, ExportCompareSide, ExportVisualRef

_COLOR_PRIMARY = RGBColor(0x25, 0x63, 0xEB)
_COLOR_TEXT = RGBColor(0x11, 0x18, 0x27)
_COLOR_MUTED = RGBColor(0x4B, 0x55, 0x63)
_COLOR_LINK = RGBColor(0x1D, 0x4E, 0xD8)
_COLOR_CODE_FG = RGBColor(0x0F, 0x17, 0x2A)
_COLOR_MATH_FG = RGBColor(0x1E, 0x40, 0xAF)


def _set_cell_shading(cell, hex_fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_fill)
    tc_pr.append(shd)


def _set_cell_margins(cell, *, top: int = 100, bottom: int = 100, left: int = 140, right: int = 140) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_mar = OxmlElement("w:tcMar")
    for side, val in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
        node = OxmlElement(f"w:{side}")
        node.set(qn("w:w"), str(val))
        node.set(qn("w:type"), "dxa")
        tc_mar.append(node)
    tc_pr.append(tc_mar)


def _set_cell_borders(
    cell,
    *,
    color: str = "CBD5E1",
    sz: str = "4",
    left_color: str | None = None,
    left_sz: str | None = None,
) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    borders = OxmlElement("w:tcBorders")
    for side in ("top", "left", "bottom", "right"):
        b = OxmlElement(f"w:{side}")
        b.set(qn("w:val"), "single")
        b.set(qn("w:sz"), left_sz if (side == "left" and left_sz) else sz)
        b.set(qn("w:space"), "0")
        b.set(qn("w:color"), left_color if (side == "left" and left_color) else color)
        borders.append(b)
    tc_pr.append(borders)


def _set_row_header_and_no_split(row, *, is_header: bool) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    cant_split = OxmlElement("w:cantSplit")
    tr_pr.append(cant_split)
    if is_header:
        tbl_header = OxmlElement("w:tblHeader")
        tr_pr.append(tbl_header)


def _add_field_run(paragraph, field_name: str) -> None:
    run = paragraph.add_run()
    run.font.size = Pt(8.5)
    run.font.color.rgb = _COLOR_MUTED
    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = f" {field_name} "
    fld_sep = OxmlElement("w:fldChar")
    fld_sep.set(qn("w:fldCharType"), "separate")
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")
    run._r.append(fld_begin)
    run._r.append(instr)
    run._r.append(fld_sep)
    run._r.append(fld_end)


def _add_hyperlink(paragraph, url: str, text: str, *, bold: bool = False, italic: bool = False) -> None:
    part = paragraph.part
    rel_id = part.relate_to(
        url,
        docx.opc.constants.RELATIONSHIP_TYPE.HYPERLINK,
        is_external=True,
    )
    hyperlink = OxmlElement("w:hyperlink")
    hyperlink.set(qn("r:id"), rel_id)

    new_run = OxmlElement("w:r")
    r_pr = OxmlElement("w:rPr")
    color = OxmlElement("w:color")
    color.set(qn("w:val"), "1D4ED8")
    r_pr.append(color)
    u = OxmlElement("w:u")
    u.set(qn("w:val"), "single")
    r_pr.append(u)
    if bold:
        r_pr.append(OxmlElement("w:b"))
    if italic:
        r_pr.append(OxmlElement("w:i"))
    new_run.append(r_pr)

    t = OxmlElement("w:t")
    t.set(qn("xml:space"), "preserve")
    t.text = text
    new_run.append(t)
    hyperlink.append(new_run)
    paragraph._p.append(hyperlink)


def _append_inline_runs(
    paragraph,
    spans: list[InlineSpan],
    *,
    force_color: RGBColor | None = None,
    force_bold: bool = False,
) -> None:
    for sp in spans:
        if sp.href and sp.href.startswith(("http://", "https://", "mailto:")):
            _add_hyperlink(
                paragraph,
                sp.href,
                sp.text,
                bold=sp.bold or force_bold,
                italic=sp.italic,
            )
            continue

        run = paragraph.add_run(sp.text)
        run.bold = sp.bold or force_bold
        run.italic = sp.italic or sp.is_math
        run.underline = sp.underline
        run.font.strike = sp.strike
        if sp.code:
            run.font.name = "Consolas"
            run.font.size = Pt(9.5)
            run.font.color.rgb = _COLOR_CODE_FG
            shd = OxmlElement("w:shd")
            shd.set(qn("w:val"), "clear")
            shd.set(qn("w:color"), "auto")
            shd.set(qn("w:fill"), "F1F5F9")
            run._r.get_or_add_rPr().append(shd)
        elif sp.is_math:
            run.font.color.rgb = force_color or _COLOR_MATH_FG
        elif force_color is not None:
            run.font.color.rgb = force_color


def _add_image_to_doc(doc: docx.document.Document, img: ResolvedExportImage) -> None:
    max_w_in = 6.3
    max_h_in = 4.6
    aspect = float(img.height) / float(max(1, img.width))
    width_in = min(max_w_in, max(2.8, float(img.width) / 140.0))
    height_in = width_in * aspect
    if height_in > max_h_in:
        height_in = max_h_in
        width_in = height_in / max(aspect, 0.01)

    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(6)
    p.paragraph_format.space_after = Pt(2)
    run = p.add_run()
    run.add_picture(io.BytesIO(img.image_bytes), width=Inches(width_in), height=Inches(height_in))

    cap_parts: list[str] = []
    if img.caption:
        cap_parts.append(img.caption)
    if img.takeaway:
        cap_parts.append(img.takeaway)
    if img.citations:
        cap_parts.append(f"Visual sources: {', '.join(img.citations[:5])}")
    if cap_parts:
        cp = doc.add_paragraph()
        cp.paragraph_format.space_after = Pt(6)
        r = cp.add_run(" — ".join(cap_parts))
        r.italic = True
        r.font.size = Pt(9)
        r.font.color.rgb = _COLOR_MUTED


def _render_blocks_docx(
    doc: docx.document.Document,
    blocks: list[MarkdownBlock],
    *,
    resolver: ExportImageResolver,
    list_depth: int = 0,
    in_quote: bool = False,
) -> None:
    for blk in blocks:
        if isinstance(blk, HeadingBlock):
            word_level = min(max(blk.level + 1, 2), 4)
            p = doc.add_heading("", level=word_level)
            _append_inline_runs(p, blk.spans, force_bold=True, force_color=_COLOR_TEXT)

        elif isinstance(blk, ParagraphBlock):
            p = doc.add_paragraph()
            p.paragraph_format.space_after = Pt(5)
            if in_quote:
                p.paragraph_format.left_indent = Inches(0.25)
                p_pr = p._p.get_or_add_pPr()
                p_bdr = OxmlElement("w:pBdr")
                left_b = OxmlElement("w:left")
                left_b.set(qn("w:val"), "single")
                left_b.set(qn("w:sz"), "16")
                left_b.set(qn("w:space"), "10")
                left_b.set(qn("w:color"), "94A3B8")
                p_bdr.append(left_b)
                p_pr.append(p_bdr)
                shd = OxmlElement("w:shd")
                shd.set(qn("w:val"), "clear")
                shd.set(qn("w:color"), "auto")
                shd.set(qn("w:fill"), "F8FAFC")
                p_pr.append(shd)
            _append_inline_runs(p, blk.spans, force_color=_COLOR_MUTED if in_quote else None)

        elif isinstance(blk, CodeBlock):
            tbl = doc.add_table(rows=1, cols=1)
            tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
            cell = tbl.cell(0, 0)
            cell.width = Inches(6.5)
            _set_cell_shading(cell, "F1F5F9")
            _set_cell_borders(cell, color="CBD5E1", sz="6")
            _set_cell_margins(cell, top=110, bottom=110, left=140, right=140)
            cp = cell.paragraphs[0]
            cp.paragraph_format.space_before = Pt(0)
            cp.paragraph_format.space_after = Pt(0)
            if blk.language:
                lang_r = cp.add_run(f"[{blk.language.upper()}]\n")
                lang_r.bold = True
                lang_r.font.size = Pt(8.5)
                lang_r.font.color.rgb = _COLOR_MUTED
            code_r = cp.add_run(blk.code or " ")
            code_r.font.name = "Consolas"
            code_r.font.size = Pt(9)
            code_r.font.color.rgb = _COLOR_CODE_FG
            sp = doc.add_paragraph()
            sp.paragraph_format.space_before = Pt(0)
            sp.paragraph_format.space_after = Pt(4)

        elif isinstance(blk, BlockQuoteBlock):
            _render_blocks_docx(
                doc,
                blk.blocks,
                resolver=resolver,
                list_depth=list_depth,
                in_quote=True,
            )

        elif isinstance(blk, ListBlock):
            style_name = "List Number" if blk.ordered else "List Bullet"
            for idx, item in enumerate(blk.items):
                first_handled = False
                for sub in item.blocks:
                    if not first_handled and isinstance(sub, ParagraphBlock):
                        p = doc.add_paragraph(style=style_name)
                        p.paragraph_format.left_indent = Inches(0.28 + list_depth * 0.28)
                        p.paragraph_format.space_after = Pt(2.5)
                        _append_inline_runs(p, sub.spans)
                        first_handled = True
                    elif isinstance(sub, ListBlock):
                        _render_blocks_docx(
                            doc,
                            [sub],
                            resolver=resolver,
                            list_depth=list_depth + 1,
                            in_quote=in_quote,
                        )
                    else:
                        _render_blocks_docx(
                            doc,
                            [sub],
                            resolver=resolver,
                            list_depth=list_depth + 1,
                            in_quote=in_quote,
                        )
                        first_handled = True
                if not item.blocks:
                    p = doc.add_paragraph(style=style_name)
                    p.paragraph_format.left_indent = Inches(0.28 + list_depth * 0.28)
                    if blk.ordered:
                        p.add_run(f"{blk.start + idx}.")

        elif isinstance(blk, TableBlock):
            all_rows: list[list[list[InlineSpan]]] = []
            has_header = bool(blk.headers)
            if blk.headers:
                all_rows.append(blk.headers)
            all_rows.extend(blk.rows)
            if not all_rows:
                continue
            num_cols = max((len(r) for r in all_rows), default=1)
            tbl = doc.add_table(rows=len(all_rows), cols=num_cols)
            tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
            for ri, row_spans in enumerate(all_rows):
                row = tbl.rows[ri]
                is_hdr = ri == 0 and has_header
                _set_row_header_and_no_split(row, is_header=is_hdr)
                for ci in range(num_cols):
                    cell = row.cells[ci]
                    _set_cell_borders(cell, color="CBD5E1", sz="4")
                    _set_cell_margins(cell, top=80, bottom=80, left=100, right=100)
                    if is_hdr:
                        _set_cell_shading(cell, "1E293B")
                    elif ri % 2 == 1:
                        _set_cell_shading(cell, "F8FAFC")
                    p = cell.paragraphs[0]
                    p.paragraph_format.space_after = Pt(0)
                    spans = row_spans[ci] if ci < len(row_spans) else []
                    _append_inline_runs(
                        p,
                        spans,
                        force_color=RGBColor(0xFF, 0xFF, 0xFF) if is_hdr else _COLOR_TEXT,
                        force_bold=is_hdr,
                    )
            sp = doc.add_paragraph()
            sp.paragraph_format.space_before = Pt(0)
            sp.paragraph_format.space_after = Pt(4)

        elif isinstance(blk, ImageRefBlock):
            resolved = resolver.resolve_markdown_image_src(blk.src, blk.alt)
            if resolved is not None:
                _add_image_to_doc(doc, resolved)
            else:
                p = doc.add_paragraph()
                r = p.add_run(f"[Embedded image: {blk.alt or 'Image'}]")
                r.italic = True
                r.font.color.rgb = _COLOR_MUTED

        elif isinstance(blk, ThematicBreakBlock):
            p = doc.add_paragraph()
            p_pr = p._p.get_or_add_pPr()
            p_bdr = OxmlElement("w:pBdr")
            bot = OxmlElement("w:bottom")
            bot.set(qn("w:val"), "single")
            bot.set(qn("w:sz"), "6")
            bot.set(qn("w:color"), "CBD5E1")
            p_bdr.append(bot)
            p_pr.append(p_bdr)


def _render_sources_docx(doc: docx.document.Document, sources: list[str]) -> None:
    clean = [s.strip() for s in sources if s and s.strip()]
    if not clean:
        return
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(6)
    lbl = p.add_run("Cited Sources: ")
    lbl.bold = True
    lbl.font.size = Pt(9.5)
    lbl.font.color.rgb = _COLOR_TEXT

    for idx, src in enumerate(clean):
        if idx > 0:
            sep = p.add_run("  •  ")
            sep.font.size = Pt(9.5)
            sep.font.color.rgb = _COLOR_MUTED
        disp = f"Page {int(src) + 1}" if src.isdigit() else src
        if src.startswith(("http://", "https://")):
            _add_hyperlink(p, src, disp)
        else:
            r = p.add_run(disp)
            r.font.size = Pt(9.5)
            r.font.color.rgb = _COLOR_LINK


def _render_visuals_docx(
    doc: docx.document.Document,
    visual: ExportVisualRef | None,
    *,
    resolver: ExportImageResolver,
) -> None:
    outcome = resolver.resolve_visual_ref(visual)
    for img in outcome.images:
        _add_image_to_doc(doc, img)
    for note in outcome.unavailable_notes:
        p = doc.add_paragraph()
        r = p.add_run(f"[{note}]")
        r.italic = True
        r.font.size = Pt(9.5)
        r.font.color.rgb = _COLOR_MUTED


def _render_compare_side_docx(
    doc: docx.document.Document,
    title: str,
    side: ExportCompareSide,
    *,
    resolver: ExportImageResolver,
) -> None:
    meta_bits = [b for b in [side.provider_used, side.model_used] if b]
    if side.processing_time is not None:
        meta_bits.append(f"{side.processing_time:.2f}s")
    sub = f" ({' · '.join(meta_bits)})" if meta_bits else ""
    doc.add_heading(f"{title}{sub}", level=2)
    blocks = parse_markdown_blocks(side.answer)
    if blocks:
        _render_blocks_docx(doc, blocks, resolver=resolver)
    elif side.answer.strip():
        doc.add_paragraph(side.answer.strip())
    _render_visuals_docx(doc, side.visual, resolver=resolver)
    _render_sources_docx(doc, side.sources)


def generate_conversation_docx(
    request: ChatExportRequest,
    *,
    session_id: str,
) -> bytes:
    """Generate a fully editable A4 Microsoft Word (.docx) document for selected Q&A pairs."""
    selected = request.select_ordered_exchanges()
    if not selected:
        raise ValueError("No Q&A exchanges selected for export.")

    resolver = ExportImageResolver(session_id=session_id)
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    conv_title = (request.conversation_title or request.session_name or "").strip()

    doc = docx.Document()
    # A4 Page Setup with 0.75in margins
    section = doc.sections[0]
    section.page_width = Mm(210)
    section.page_height = Mm(297)
    section.top_margin = Inches(0.75)
    section.bottom_margin = Inches(0.75)
    section.left_margin = Inches(0.75)
    section.right_margin = Inches(0.75)

    # Normal style defaults
    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(10.5)
    normal.font.color.rgb = _COLOR_TEXT

    # Document Header & Footer with Word PAGE / NUMPAGES fields
    hdr_p = section.header.paragraphs[0]
    hdr_p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    hdr_run = hdr_p.add_run("RAG PDF Chat — Conversation Export")
    hdr_run.font.size = Pt(8.5)
    hdr_run.font.color.rgb = _COLOR_MUTED

    ftr_p = section.footer.paragraphs[0]
    ftr_p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    r_left = ftr_p.add_run("Page ")
    r_left.font.size = Pt(8.5)
    r_left.font.color.rgb = _COLOR_MUTED
    _add_field_run(ftr_p, "PAGE")
    r_mid = ftr_p.add_run(" of ")
    r_mid.font.size = Pt(8.5)
    r_mid.font.color.rgb = _COLOR_MUTED
    _add_field_run(ftr_p, "NUMPAGES")

    # Document Title & Metadata
    title_p = doc.add_heading("Conversation Export", level=0)
    title_p.paragraph_format.space_after = Pt(4)
    if conv_title:
        cp = doc.add_paragraph()
        cp.paragraph_format.space_after = Pt(2)
        cr_lbl = cp.add_run("Document / Session: ")
        cr_lbl.bold = True
        cr_lbl.font.color.rgb = _COLOR_MUTED
        cr_val = cp.add_run(conv_title)
        cr_val.font.color.rgb = _COLOR_TEXT

    mp = doc.add_paragraph()
    mp.paragraph_format.space_after = Pt(12)
    mr = mp.add_run(f"Exported: {now_str}  •  Selected Q&A Exchanges: {len(selected)}")
    mr.font.size = Pt(9.5)
    mr.font.color.rgb = _COLOR_MUTED

    for idx_pos, item in enumerate(selected, start=1):
        h1 = doc.add_heading(f"Q&A {item.index}", level=1)
        h1.paragraph_format.space_before = Pt(10)
        h1.paragraph_format.space_after = Pt(3)

        meta_parts = [p for p in [item.timestamp, item.pipeline_used, item.provider_used, item.model_used] if p]
        if item.status == "interrupted":
            meta_parts.append("Interrupted")
        if meta_parts:
            sub_p = doc.add_paragraph()
            sub_p.paragraph_format.space_after = Pt(4)
            sub_r = sub_p.add_run(" • ".join(meta_parts))
            sub_r.font.size = Pt(9)
            sub_r.font.color.rgb = _COLOR_MUTED

        # Styled User Question Callout Box (fully editable)
        q_tbl = doc.add_table(rows=1, cols=1)
        q_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        q_cell = q_tbl.cell(0, 0)
        q_cell.width = Inches(6.5)
        _set_cell_shading(q_cell, "EFF6FF")
        _set_cell_borders(q_cell, color="BFDBFE", sz="4", left_color="2563EB", left_sz="18")
        _set_cell_margins(q_cell, top=100, bottom=100, left=140, right=140)
        qp = q_cell.paragraphs[0]
        qp.paragraph_format.space_after = Pt(0)
        ql = qp.add_run("User Question:\n")
        ql.bold = True
        ql.font.color.rgb = _COLOR_PRIMARY
        qt = qp.add_run(item.question.strip())
        qt.font.color.rgb = _COLOR_TEXT

        spacer = doc.add_paragraph()
        spacer.paragraph_format.space_before = Pt(2)
        spacer.paragraph_format.space_after = Pt(2)

        if item.comparison and (item.comparison.existing or item.comparison.intelligent):
            if item.comparison.existing:
                _render_compare_side_docx(
                    doc,
                    "Existing RAG (Baseline)",
                    item.comparison.existing,
                    resolver=resolver,
                )
            if item.comparison.intelligent:
                _render_compare_side_docx(
                    doc,
                    "Intelligent RAG",
                    item.comparison.intelligent,
                    resolver=resolver,
                )
        else:
            ah = doc.add_heading("AI Answer", level=2)
            ah.paragraph_format.space_before = Pt(4)
            ah.paragraph_format.space_after = Pt(4)
            blocks = parse_markdown_blocks(item.answer)
            if blocks:
                _render_blocks_docx(doc, blocks, resolver=resolver)
            elif item.answer.strip():
                doc.add_paragraph(item.answer.strip())
            _render_visuals_docx(doc, item.visual, resolver=resolver)
            _render_sources_docx(doc, item.sources)

        if idx_pos < len(selected):
            div = doc.add_paragraph()
            div.paragraph_format.space_before = Pt(6)
            div.paragraph_format.space_after = Pt(6)
            p_pr = div._p.get_or_add_pPr()
            p_bdr = OxmlElement("w:pBdr")
            bot = OxmlElement("w:bottom")
            bot.set(qn("w:val"), "single")
            bot.set(qn("w:sz"), "6")
            bot.set(qn("w:color"), "D1D5DB")
            p_bdr.append(bot)
            p_pr.append(p_bdr)

    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()
