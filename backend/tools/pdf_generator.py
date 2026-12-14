"""Professional ReportLab PDF report generator for AgentOS deliverables."""

import asyncio
import re
import textwrap
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
from xml.sax.saxutils import escape

from pydantic import BaseModel, Field
from reportlab.lib import colors
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    Image as RLImage,
    KeepTogether,
    PageBreak,
    Paragraph,
    Preformatted,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from services.storage import get_output_root, resolve_safe_path


class PDFReportInput(BaseModel):
    task_id: str
    report_id: str = ""
    title: str
    objective: str
    category: str
    summary: str
    sections: List[Dict[str, str]] = Field(default_factory=list)
    recommendations: List[str] = Field(default_factory=list)
    sources: List[Dict[str, Any]] = Field(default_factory=list)
    analysis_data: Optional[Dict[str, Any]] = None
    charts: List[Dict[str, Any]] = Field(default_factory=list)
    verification_status: str = "Verified"
    verification_notes: List[str] = Field(default_factory=list)
    model_name: str = ""
    include_cover_page: bool = True


class PDFReportOutput(BaseModel):
    ok: bool
    report_id: str = ""
    file_name: str = ""
    size_bytes: int = 0
    error: Optional[str] = None


BRAND_NAVY = colors.HexColor("#0F172A")
BRAND_PURPLE = colors.HexColor("#6D28D9")
BRAND_BLUE = colors.HexColor("#0284C7")
SURFACE_LIGHT = colors.HexColor("#F8FAFC")
ROW_ALT = colors.HexColor("#F1F5F9")
BORDER_GRAY = colors.HexColor("#CBD5E1")
TEXT_DARK = colors.HexColor("#0F172A")
TEXT_MUTED = colors.HexColor("#475569")


def _safe_p(text: Any) -> str:
    return escape(str(text or "")).replace("\n", "<br/>")


_CODE_FENCE_RE = re.compile(r"```([a-zA-Z0-9_+-]*)[ \t]*\r?\n([\s\S]*?)```")
_INLINE_CODE_SPLIT_RE = re.compile(r"(`[^`\n]+`)")
_BOLD_RE = re.compile(r"\*\*([^*\n]+)\*\*")


def _inline_rich_p(text: Any) -> str:
    """Safely render inline Markdown (`code` and **bold**) into XML-escaped ReportLab markup."""
    parts = _INLINE_CODE_SPLIT_RE.split(str(text or ""))
    rendered: List[str] = []
    for part in parts:
        if not part:
            continue
        if len(part) >= 2 and part.startswith("`") and part.endswith("`"):
            inner = escape(part[1:-1])
            rendered.append(f"<font name='Courier' size='9' color='#4338CA'>{inner}</font>")
        else:
            escaped = escape(part)
            escaped = _BOLD_RE.sub(r"<b>\1</b>", escaped)
            rendered.append(escaped)
    return "".join(rendered)


def _wrap_code_lines(raw_code: str, width: int = 86) -> List[str]:
    """Expand tabs and wrap overly long lines without corrupting indentation."""
    wrapped: List[str] = []
    for line in raw_code.replace("\t", "    ").rstrip("\r\n").splitlines():
        if len(line) <= width:
            wrapped.append(line)
        else:
            indent_len = len(line) - len(line.lstrip(" "))
            sub_indent = " " * min(indent_len + 4, 16)
            chunks = textwrap.wrap(
                line,
                width=width,
                subsequent_indent=sub_indent,
                break_long_words=True,
                break_on_hyphens=False,
            )
            wrapped.extend(chunks or [""])
    return wrapped or [""]


def _render_code_card(
    code_text: str,
    lang: str,
    *,
    code_style: ParagraphStyle,
    hdr_style: ParagraphStyle,
) -> List[Any]:
    """Render a fenced code block inside a styled monospace card that splits cleanly across pages."""
    lines = _wrap_code_lines(code_text, width=84)
    label = f"{lang.upper()} CODE" if lang else "CODE EXAMPLE"
    rows: List[List[Any]] = [[Paragraph(f"<b>{escape(label)}</b>", hdr_style)]]
    chunk_size = 28
    for idx in range(0, len(lines), chunk_size):
        chunk_text = "\n".join(lines[idx : idx + chunk_size])
        rows.append([Preformatted(chunk_text, code_style)])

    tbl = Table(rows, colWidths=[7.1 * inch], repeatRows=1)
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), BRAND_NAVY),
                ("BACKGROUND", (0, 1), (-1, -1), SURFACE_LIGHT),
                ("BOX", (0, 0), (-1, -1), 0.75, BORDER_GRAY),
                ("LINEBEFORE", (0, 1), (0, -1), 2.5, BRAND_PURPLE),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                ("TOPPADDING", (0, 0), (-1, 0), 5),
                ("BOTTOMPADDING", (0, 0), (-1, 0), 5),
                ("TOPPADDING", (0, 1), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 1), (-1, -1), 7),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    return [Spacer(1, 4), tbl, Spacer(1, 8)]


def _render_section_flowables(
    content: str,
    *,
    body_style: ParagraphStyle,
    h2_style: ParagraphStyle,
    bullet_style: ParagraphStyle,
    code_style: ParagraphStyle,
    code_hdr_style: ParagraphStyle,
) -> List[Any]:
    """Parse prose, subheadings, lists, and fenced code blocks into ReportLab flowables."""
    flowables: List[Any] = []
    pos = 0
    raw = str(content or "")

    def _emit_prose(chunk: str) -> None:
        buf: List[str] = []

        def _flush_buf() -> None:
            if buf:
                flowables.append(Paragraph(_inline_rich_p(" ".join(buf)), body_style))
                buf.clear()

        for raw_line in chunk.splitlines():
            line = raw_line.strip()
            if not line:
                _flush_buf()
                continue
            if line.startswith("### ") or line.startswith("## "):
                _flush_buf()
                heading_txt = line.lstrip("#").strip()
                flowables.append(Paragraph(_inline_rich_p(heading_txt), h2_style))
                continue
            if line.startswith(("- ", "* ", "• ")):
                _flush_buf()
                flowables.append(Paragraph(f"&bull;&nbsp; {_inline_rich_p(line[2:].strip())}", bullet_style))
                continue
            num_match = re.match(r"^(\d+)\.\s+(.*)$", line)
            if num_match:
                _flush_buf()
                flowables.append(
                    Paragraph(f"<b>{num_match.group(1)}.</b> {_inline_rich_p(num_match.group(2).strip())}", bullet_style)
                )
                continue
            buf.append(line)
        _flush_buf()

    for match in _CODE_FENCE_RE.finditer(raw):
        if match.start() > pos:
            _emit_prose(raw[pos : match.start()])
        flowables.extend(
            _render_code_card(
                match.group(2),
                match.group(1),
                code_style=code_style,
                hdr_style=code_hdr_style,
            )
        )
        pos = match.end()

    if pos < len(raw):
        _emit_prose(raw[pos:])

    return flowables or [Paragraph(_safe_p(raw), body_style)]


def _build_pdf_sync(input_data: PDFReportInput) -> PDFReportOutput:
    report_id = (input_data.report_id or "").strip() or f"rpt_{uuid.uuid4().hex[:12]}"
    file_name = f"{report_id}.pdf"
    target_path = resolve_safe_path(get_output_root(), file_name)
    charts_dir = (get_output_root() / "charts").resolve()

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "AgentOSTitle",
        parent=styles["Title"],
        fontName="Helvetica-Bold",
        fontSize=22,
        leading=28,
        textColor=BRAND_NAVY,
        spaceAfter=10,
    )
    h1_style = ParagraphStyle(
        "AgentOSH1",
        parent=styles["Heading1"],
        fontName="Helvetica-Bold",
        fontSize=14,
        leading=19,
        textColor=BRAND_PURPLE,
        spaceBefore=12,
        spaceAfter=6,
        keepWithNext=True,
    )
    body_style = ParagraphStyle(
        "AgentOSBody",
        parent=styles["BodyText"],
        fontName="Helvetica",
        fontSize=10,
        leading=14.5,
        textColor=TEXT_DARK,
        spaceAfter=6,
    )
    h2_style = ParagraphStyle(
        "AgentOSH2",
        parent=styles["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=11.5,
        leading=15,
        textColor=BRAND_NAVY,
        spaceBefore=8,
        spaceAfter=4,
        keepWithNext=True,
    )
    bullet_style = ParagraphStyle(
        "AgentOSBullet",
        parent=body_style,
        leftIndent=14,
        spaceAfter=4,
    )
    code_style = ParagraphStyle(
        "AgentOSCode",
        parent=styles["Code"],
        fontName="Courier",
        fontSize=8.5,
        leading=11.5,
        textColor=TEXT_DARK,
        leftIndent=0,
        rightIndent=0,
    )
    small_style = ParagraphStyle(
        "AgentOSSmall",
        parent=styles["BodyText"],
        fontName="Helvetica",
        fontSize=8.5,
        leading=12,
        textColor=TEXT_MUTED,
    )
    cell_style = ParagraphStyle(
        "AgentOSCell",
        parent=styles["BodyText"],
        fontName="Helvetica",
        fontSize=8.5,
        leading=11,
        textColor=TEXT_DARK,
    )
    cell_hdr_style = ParagraphStyle(
        "AgentOSCellHdr",
        parent=styles["BodyText"],
        fontName="Helvetica-Bold",
        fontSize=8.5,
        leading=11,
        textColor=colors.white,
    )

    generated_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    def _draw_chrome(canvas: Any, doc: Any) -> None:
        canvas.saveState()
        # Top accent line
        canvas.setStrokeColor(BRAND_PURPLE)
        canvas.setLineWidth(2)
        canvas.line(0.65 * inch, LETTER[1] - 0.55 * inch, LETTER[0] - 0.65 * inch, LETTER[1] - 0.55 * inch)
        canvas.setFont("Helvetica-Bold", 8.5)
        canvas.setFillColor(BRAND_PURPLE)
        canvas.drawString(0.65 * inch, LETTER[1] - 0.48 * inch, "AgentOS · Autonomous Multi-Agent Report")
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(TEXT_MUTED)
        canvas.drawRightString(LETTER[0] - 0.65 * inch, LETTER[1] - 0.48 * inch, f"Task {input_data.task_id}")

        # Footer with page number
        canvas.setStrokeColor(BORDER_GRAY)
        canvas.setLineWidth(0.75)
        canvas.line(0.65 * inch, 0.58 * inch, LETTER[0] - 0.65 * inch, 0.58 * inch)
        canvas.drawString(0.65 * inch, 0.42 * inch, f"Generated {generated_str} · Status: {input_data.verification_status}")
        canvas.drawRightString(LETTER[0] - 0.65 * inch, 0.42 * inch, f"Page {doc.page}")
        canvas.restoreState()

    story: List[Any] = []

    # Title Page / Header Block
    if input_data.include_cover_page:
        banner_tbl = Table(
            [[Paragraph("<font color='#FFFFFF'><b>AgentOS INTELLIGENCE DELIVERABLE</b></font>", body_style)]],
            colWidths=[7.1 * inch],
        )
        banner_tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), BRAND_PURPLE),
                    ("LEFTPADDING", (0, 0), (-1, -1), 12),
                    ("TOPPADDING", (0, 0), (-1, -1), 10),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
                ]
            )
        )
        story.append(banner_tbl)
        story.append(Spacer(1, 16))

    story.append(Paragraph(_safe_p(input_data.title), title_style))
    story.append(
        Paragraph(
            f"<b>Category:</b> {_safe_p(input_data.category)} &nbsp;|&nbsp; "
            f"<b>Date:</b> {generated_str} &nbsp;|&nbsp; "
            f"<b>Verification:</b> {_safe_p(input_data.verification_status)}",
            small_style,
        )
    )
    if input_data.model_name:
        story.append(Paragraph(f"<b>Engine:</b> {_safe_p(input_data.model_name)} + LangGraph", small_style))
    story.append(Spacer(1, 10))

    meta_tbl = Table(
        [
            [Paragraph("<b>Task Objective</b>", cell_hdr_style)],
            [Paragraph(_safe_p(input_data.objective), cell_style)],
        ],
        colWidths=[7.1 * inch],
    )
    meta_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), BRAND_NAVY),
                ("BACKGROUND", (0, 1), (-1, 1), SURFACE_LIGHT),
                ("BOX", (0, 0), (-1, -1), 0.75, BORDER_GRAY),
                ("PADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    story.append(meta_tbl)
    story.append(Spacer(1, 12))

    # Executive Summary
    story.append(Paragraph("Executive Summary", h1_style))
    story.append(Paragraph(_inline_rich_p(input_data.summary), body_style))

    # Structured Narrative Sections (with subheadings, lists, and fenced code cards)
    for sec in input_data.sections:
        heading = sec.get("heading") or "Findings"
        content = sec.get("content") or ""
        story.append(Paragraph(_safe_p(heading), h1_style))
        story.extend(
            _render_section_flowables(
                content,
                body_style=body_style,
                h2_style=h2_style,
                bullet_style=bullet_style,
                code_style=code_style,
                code_hdr_style=cell_hdr_style,
            )
        )

    # Deterministic Dataset Analysis Tables
    analysis = input_data.analysis_data or {}
    if analysis.get("ok"):
        story.append(Paragraph("Quantitative Dataset Summary (Pandas)", h1_style))
        bm = analysis.get("business_metrics") or {}
        summary_rows = [
            [Paragraph("<b>Metric</b>", cell_hdr_style), Paragraph("<b>Value</b>", cell_hdr_style)],
            [Paragraph("Total Rows", cell_style), Paragraph(f"{analysis.get('row_count', 0):,}", cell_style)],
            [Paragraph("Total Columns", cell_style), Paragraph(f"{analysis.get('column_count', 0)}", cell_style)],
            [Paragraph("Duplicate Rows", cell_style), Paragraph(f"{analysis.get('duplicate_rows', 0):,}", cell_style)],
        ]
        if bm.get("primary_metric"):
            summary_rows.append(
                [
                    Paragraph(f"Total {_safe_p(bm['primary_metric'])}", cell_style),
                    Paragraph(f"{bm.get('primary_metric_total', 0):,.2f}", cell_style),
                ]
            )
            summary_rows.append(
                [
                    Paragraph(f"Average {_safe_p(bm['primary_metric'])}", cell_style),
                    Paragraph(f"{bm.get('primary_metric_average', 0):,.2f}", cell_style),
                ]
            )
        t = Table(summary_rows, colWidths=[3.55 * inch, 3.55 * inch])
        t.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), BRAND_NAVY),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, ROW_ALT]),
                    ("GRID", (0, 0), (-1, -1), 0.5, BORDER_GRAY),
                    ("PADDING", (0, 0), (-1, -1), 6),
                ]
            )
        )
        story.append(t)
        story.append(Spacer(1, 10))

        num_stats = analysis.get("numeric_summaries") or []
        if num_stats:
            story.append(Paragraph("Numeric Column Statistics", h1_style))
            stat_rows = [
                [
                    Paragraph("<b>Column</b>", cell_hdr_style),
                    Paragraph("<b>Sum</b>", cell_hdr_style),
                    Paragraph("<b>Mean</b>", cell_hdr_style),
                    Paragraph("<b>Min</b>", cell_hdr_style),
                    Paragraph("<b>Max</b>", cell_hdr_style),
                    Paragraph("<b>Outliers</b>", cell_hdr_style),
                ]
            ]
            for ns in num_stats[:8]:
                stat_rows.append(
                    [
                        Paragraph(_safe_p(ns["column"]), cell_style),
                        Paragraph(f"{ns['sum']:,.2f}", cell_style),
                        Paragraph(f"{ns['mean']:,.2f}", cell_style),
                        Paragraph(f"{ns['min']:,.2f}", cell_style),
                        Paragraph(f"{ns['max']:,.2f}", cell_style),
                        Paragraph(str(ns["outlier_count"]), cell_style),
                    ]
                )
            nt = Table(
                stat_rows,
                colWidths=[1.6 * inch, 1.2 * inch, 1.1 * inch, 1.0 * inch, 1.1 * inch, 1.1 * inch],
            )
            nt.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), BRAND_BLUE),
                        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, ROW_ALT]),
                        ("GRID", (0, 0), (-1, -1), 0.5, BORDER_GRAY),
                        ("PADDING", (0, 0), (-1, -1), 5),
                    ]
                )
            )
            story.append(nt)
            story.append(Spacer(1, 10))

        grouped = analysis.get("grouped_aggregations") or []
        for grp in grouped[:2]:
            rows = grp.get("rows") or []
            if not rows:
                continue
            story.append(Paragraph(f"{_safe_p(grp['metric_column'])} by {_safe_p(grp['group_column'])}", h1_style))
            g_rows = [
                [
                    Paragraph("<b>Group</b>", cell_hdr_style),
                    Paragraph("<b>Count</b>", cell_hdr_style),
                    Paragraph("<b>Total</b>", cell_hdr_style),
                    Paragraph("<b>Average</b>", cell_hdr_style),
                ]
            ]
            for r in rows[:10]:
                g_rows.append(
                    [
                        Paragraph(_safe_p(r["group"]), cell_style),
                        Paragraph(str(r["count"]), cell_style),
                        Paragraph(f"{r['sum']:,.2f}", cell_style),
                        Paragraph(f"{r['mean']:,.2f}", cell_style),
                    ]
                )
            gt = Table(g_rows, colWidths=[2.6 * inch, 1.2 * inch, 1.65 * inch, 1.65 * inch])
            gt.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), BRAND_NAVY),
                        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, ROW_ALT]),
                        ("GRID", (0, 0), (-1, -1), 0.5, BORDER_GRAY),
                        ("PADDING", (0, 0), (-1, -1), 5),
                    ]
                )
            )
            story.append(gt)
            story.append(Spacer(1, 10))

    # Embedded Charts
    valid_charts = []
    for ch in input_data.charts:
        img_name = ch.get("image_file")
        if img_name:
            img_path = resolve_safe_path(charts_dir, img_name)
            if img_path.exists():
                valid_charts.append((ch, img_path))

    if valid_charts:
        story.append(PageBreak())
        section_heading = Paragraph("Generated Visualizations", h1_style)
        for idx, (ch, img_path) in enumerate(valid_charts):
            chart_title = Paragraph(f"<b>{_safe_p(ch.get('title', 'Chart'))}</b>", body_style)
            chart_img = RLImage(str(img_path), width=6.4 * inch, height=3.45 * inch, kind="proportional")
            chart_spacer = Spacer(1, 10)
            if idx == 0:
                story.append(KeepTogether([section_heading, chart_title, chart_img, chart_spacer]))
            else:
                story.append(KeepTogether([chart_title, chart_img, chart_spacer]))

    # Recommendations
    if input_data.recommendations:
        story.append(Paragraph("Actionable Recommendations", h1_style))
        for idx, rec in enumerate(input_data.recommendations, 1):
            story.append(Paragraph(f"{idx}. {_safe_p(rec)}", body_style))

    # Source Citations
    if input_data.sources:
        story.append(Paragraph("Verified Research Sources", h1_style))
        src_rows = [
            [
                Paragraph("<b>#</b>", cell_hdr_style),
                Paragraph("<b>Source Title &amp; Snippet</b>", cell_hdr_style),
                Paragraph("<b>URL</b>", cell_hdr_style),
            ]
        ]
        for idx, src in enumerate(input_data.sources[:10], 1):
            src_rows.append(
                [
                    Paragraph(str(idx), cell_style),
                    Paragraph(
                        f"<b>{_safe_p(src.get('title'))}</b><br/>{_safe_p(src.get('snippet'))}",
                        cell_style,
                    ),
                    Paragraph(_safe_p(src.get("url")), cell_style),
                ]
            )
        st = Table(src_rows, colWidths=[0.4 * inch, 3.7 * inch, 3.0 * inch])
        st.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), BRAND_NAVY),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, ROW_ALT]),
                    ("GRID", (0, 0), (-1, -1), 0.5, BORDER_GRAY),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("PADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        story.append(st)
        story.append(Spacer(1, 10))

    # Verification Status & Limitations
    story.append(Paragraph("Verification Status & Limitations", h1_style))
    story.append(Paragraph(f"<b>Status:</b> {_safe_p(input_data.verification_status)}", body_style))
    for note in input_data.verification_notes:
        story.append(Paragraph(f"• {_safe_p(note)}", small_style))

    doc = SimpleDocTemplate(
        str(target_path),
        pagesize=LETTER,
        leftMargin=0.65 * inch,
        rightMargin=0.65 * inch,
        topMargin=0.75 * inch,
        bottomMargin=0.75 * inch,
        title=input_data.title,
        author="AgentOS",
    )
    doc.build(story, onFirstPage=_draw_chrome, onLaterPages=_draw_chrome)
    return PDFReportOutput(
        ok=True,
        report_id=report_id,
        file_name=file_name,
        size_bytes=target_path.stat().st_size,
    )


async def run_pdf_report_generator(input_data: PDFReportInput) -> PDFReportOutput:
    """Generate a professional ReportLab PDF report asynchronously."""
    try:
        return await asyncio.to_thread(_build_pdf_sync, input_data)
    except Exception as exc:
        return PDFReportOutput(ok=False, error=f"PDF generation failed: {exc}")
