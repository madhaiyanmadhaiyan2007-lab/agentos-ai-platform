"""Professional OpenPyXL Excel workbook generator with formula-injection protection."""

import asyncio
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import pandas as pd
from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.formatting.rule import DataBarRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from pydantic import BaseModel, Field

from services.storage import get_output_root, get_upload_root, resolve_safe_path

FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
MAX_EXCEL_DATASET_ROWS = 5000


class ExcelReportInput(BaseModel):
    task_id: str
    report_id: str = ""
    title: str
    objective: str
    category: str
    summary: str
    recommendations: List[str] = Field(default_factory=list)
    sources: List[Dict[str, Any]] = Field(default_factory=list)
    analysis_data: Optional[Dict[str, Any]] = None
    stored_csv_filename: Optional[str] = None
    verification_status: str = "Verified"
    verification_score: Optional[int] = None
    verification_summary: str = ""
    model_name: str = ""


class ExcelReportOutput(BaseModel):
    ok: bool
    report_id: str = ""
    file_name: str = ""
    size_bytes: int = 0
    worksheets: List[str] = Field(default_factory=list)
    error: Optional[str] = None


def sanitize_excel_value(val: Any) -> Any:
    """Neutralize untrusted string cells starting with formula triggers to prevent Excel injection."""
    if val is None:
        return ""
    if isinstance(val, bool):
        return str(val)
    if isinstance(val, (int, float)):
        return val
    s = str(val)
    if s.startswith(FORMULA_PREFIXES) or s.lstrip().startswith(FORMULA_PREFIXES):
        return f"'{s}"
    return s


def _style_header_row(ws: Any, row_idx: int, col_count: int) -> None:
    fill = PatternFill(start_color="4C1D95", end_color="4C1D95", fill_type="solid")
    font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    thin = Side(border_style="thin", color="CBD5E1")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    for col in range(1, col_count + 1):
        cell = ws.cell(row=row_idx, column=col)
        cell.fill = fill
        cell.font = font
        cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
        cell.border = border


def _autofit_columns(ws: Any, min_w: int = 12, max_w: int = 48) -> None:
    for col_cells in ws.columns:
        col_letter = get_column_letter(col_cells[0].column)
        longest = max((len(str(c.value or "")) for c in col_cells), default=min_w)
        ws.column_dimensions[col_letter].width = max(min_w, min(max_w, longest + 4))


def _build_excel_sync(input_data: ExcelReportInput) -> ExcelReportOutput:
    report_id = (input_data.report_id or "").strip() or f"rpt_{uuid.uuid4().hex[:12]}"
    file_name = f"{report_id}.xlsx"
    target_path = resolve_safe_path(get_output_root(), file_name)

    wb = Workbook()

    # 1. Executive Summary Worksheet
    ws_exec = wb.active
    ws_exec.title = "Executive Summary"
    ws_exec["A1"] = "AgentOS — Autonomous Multi-Agent Workbook"
    ws_exec["A1"].font = Font(name="Calibri", size=16, bold=True, color="4C1D95")
    ws_exec["A2"] = sanitize_excel_value(input_data.title)
    ws_exec["A2"].font = Font(name="Calibri", size=13, bold=True, color="0F172A")

    meta_rows = [
        ("Task ID", input_data.task_id),
        ("Category", input_data.category),
        ("Generated At", datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")),
        ("Verification Status", sanitize_excel_value(input_data.verification_status)),
        (
            "Verification Score",
            f"{input_data.verification_score}/100" if input_data.verification_score is not None else "—",
        ),
        (
            "Verification Summary",
            sanitize_excel_value(input_data.verification_summary or "Pending final verification."),
        ),
        ("AI Model", input_data.model_name or "Deterministic Pandas"),
        ("Objective", sanitize_excel_value(input_data.objective)),
        ("Executive Summary", sanitize_excel_value(input_data.summary)),
    ]
    ws_exec["A4"] = "Field"
    ws_exec["B4"] = "Value"
    _style_header_row(ws_exec, 4, 2)
    for idx, (k, v) in enumerate(meta_rows, start=5):
        ws_exec.cell(row=idx, column=1, value=k).font = Font(bold=True)
        c = ws_exec.cell(row=idx, column=2, value=v)
        c.alignment = Alignment(wrap_text=True, vertical="top")

    analysis = input_data.analysis_data or {}
    bm = analysis.get("business_metrics") or {}
    if analysis.get("ok"):
        start_kpi = len(meta_rows) + 7
        ws_exec.cell(row=start_kpi, column=1, value="Key Computed Metric").font = Font(bold=True)
        ws_exec.cell(row=start_kpi, column=2, value="Value").font = Font(bold=True)
        _style_header_row(ws_exec, start_kpi, 2)

        kpis: List[tuple[str, Any]] = [
            ("Total Rows", analysis.get("row_count", 0)),
            ("Total Columns", analysis.get("column_count", 0)),
            ("Duplicate Rows", analysis.get("duplicate_rows", 0)),
        ]
        if bm.get("primary_metric"):
            kpis.append((f"Total {bm['primary_metric']}", bm.get("primary_metric_total", 0)))
            kpis.append((f"Average {bm['primary_metric']}", bm.get("primary_metric_average", 0)))
            kpis.append((f"Max {bm['primary_metric']}", bm.get("primary_metric_max", 0)))
        for offset, (k, v) in enumerate(kpis, start=1):
            ws_exec.cell(row=start_kpi + offset, column=1, value=sanitize_excel_value(k))
            val_cell = ws_exec.cell(row=start_kpi + offset, column=2, value=v)
            if isinstance(v, float):
                val_cell.number_format = "#,##0.00"
            elif isinstance(v, int):
                val_cell.number_format = "#,##0"

    ws_exec.column_dimensions["A"].width = 26
    ws_exec.column_dimensions["B"].width = 76

    # 2. Dataset Worksheet (when CSV uploaded)
    dataset_row_count = 0
    dataset_col_map: Dict[str, int] = {}
    if input_data.stored_csv_filename:
        csv_path = resolve_safe_path(get_upload_root(), input_data.stored_csv_filename)
        if csv_path.exists():
            df = None
            for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
                try:
                    df = pd.read_csv(csv_path, encoding=enc, nrows=MAX_EXCEL_DATASET_ROWS)
                    break
                except UnicodeDecodeError:
                    continue
            if df is not None and not df.empty:
                ws_data = wb.create_sheet("Dataset")
                headers = [str(c).strip() or f"col_{i}" for i, c in enumerate(df.columns)]
                for col_idx, col_name in enumerate(headers, start=1):
                    dataset_col_map[col_name] = col_idx
                    ws_data.cell(row=1, column=col_idx, value=sanitize_excel_value(col_name))
                _style_header_row(ws_data, 1, len(headers))

                for r_idx, (_, row) in enumerate(df.iterrows(), start=2):
                    for col_idx, col_name in enumerate(df.columns, start=1):
                        raw = row[col_name]
                        if pd.isna(raw):
                            ws_data.cell(row=r_idx, column=col_idx, value="")
                        elif isinstance(raw, (int,)) and not isinstance(raw, bool):
                            c = ws_data.cell(row=r_idx, column=col_idx, value=int(raw))
                            c.number_format = "#,##0"
                        elif isinstance(raw, (float,)):
                            c = ws_data.cell(row=r_idx, column=col_idx, value=round(float(raw), 4))
                            c.number_format = "#,##0.00"
                        else:
                            ws_data.cell(row=r_idx, column=col_idx, value=sanitize_excel_value(raw))
                dataset_row_count = len(df)
                ws_data.freeze_panes = "A2"
                last_col_letter = get_column_letter(len(headers))
                ws_data.auto_filter.ref = f"A1:{last_col_letter}{dataset_row_count + 1}"
                _autofit_columns(ws_data)

    # 3. Statistical Analysis Worksheet (with real Excel formulas referencing Dataset!)
    ws_stats = wb.create_sheet("Statistical Analysis")
    stat_headers = [
        "Column",
        "Pandas Count",
        "Pandas Sum",
        "Pandas Mean",
        "Pandas Min",
        "Pandas Max",
        "Outliers (IQR)",
        "Excel SUM Formula",
        "Excel AVG Formula",
    ]
    for c_i, h in enumerate(stat_headers, start=1):
        ws_stats.cell(row=1, column=c_i, value=h)
    _style_header_row(ws_stats, 1, len(stat_headers))
    ws_stats.freeze_panes = "A2"

    num_stats = analysis.get("numeric_summaries") or []
    for r_i, ns in enumerate(num_stats, start=2):
        col_name = ns["column"]
        ws_stats.cell(row=r_i, column=1, value=sanitize_excel_value(col_name))
        ws_stats.cell(row=r_i, column=2, value=ns["count"]).number_format = "#,##0"
        ws_stats.cell(row=r_i, column=3, value=ns["sum"]).number_format = "#,##0.00"
        ws_stats.cell(row=r_i, column=4, value=ns["mean"]).number_format = "#,##0.00"
        ws_stats.cell(row=r_i, column=5, value=ns["min"]).number_format = "#,##0.00"
        ws_stats.cell(row=r_i, column=6, value=ns["max"]).number_format = "#,##0.00"
        ws_stats.cell(row=r_i, column=7, value=ns["outlier_count"]).number_format = "#,##0"

        if dataset_row_count > 0 and col_name in dataset_col_map:
            col_letter = get_column_letter(dataset_col_map[col_name])
            rng = f"Dataset!${col_letter}$2:${col_letter}${dataset_row_count + 1}"
            sum_cell = ws_stats.cell(row=r_i, column=8, value=f"=SUM({rng})")
            avg_cell = ws_stats.cell(row=r_i, column=9, value=f"=AVERAGE({rng})")
            sum_cell.number_format = "#,##0.00"
            avg_cell.number_format = "#,##0.00"
        else:
            ws_stats.cell(row=r_i, column=8, value="N/A")
            ws_stats.cell(row=r_i, column=9, value="N/A")
    _autofit_columns(ws_stats)

    # 4. Key Insights & Grouped Aggregations Worksheet
    ws_insights = wb.create_sheet("Key Insights")
    grouped = analysis.get("grouped_aggregations") or []
    cur_row = 1
    first_chart_range: Optional[tuple[int, int, str]] = None

    if grouped:
        for grp in grouped[:3]:
            ws_insights.cell(
                row=cur_row,
                column=1,
                value=sanitize_excel_value(f"{grp['metric_column']} by {grp['group_column']}"),
            ).font = Font(size=12, bold=True, color="4C1D95")
            cur_row += 1
            hdrs = ["Group", "Record Count", f"Total {grp['metric_column']}", f"Average {grp['metric_column']}", "Max"]
            for c_i, h in enumerate(hdrs, start=1):
                ws_insights.cell(row=cur_row, column=c_i, value=sanitize_excel_value(h))
            _style_header_row(ws_insights, cur_row, len(hdrs))
            data_start = cur_row + 1
            for row_item in grp.get("rows") or []:
                cur_row += 1
                ws_insights.cell(row=cur_row, column=1, value=sanitize_excel_value(row_item["group"]))
                ws_insights.cell(row=cur_row, column=2, value=row_item["count"]).number_format = "#,##0"
                ws_insights.cell(row=cur_row, column=3, value=row_item["sum"]).number_format = "#,##0.00"
                ws_insights.cell(row=cur_row, column=4, value=row_item["mean"]).number_format = "#,##0.00"
                ws_insights.cell(row=cur_row, column=5, value=row_item["max"]).number_format = "#,##0.00"
            data_end = cur_row
            if data_end >= data_start:
                ws_insights.conditional_formatting.add(
                    f"C{data_start}:C{data_end}",
                    DataBarRule(start_type="min", end_type="max", color="8B5CF6"),
                )
                if first_chart_range is None:
                    first_chart_range = (data_start - 1, data_end, f"{grp['metric_column']} by {grp['group_column']}")
            cur_row += 2

    ws_insights.cell(row=cur_row, column=1, value="Actionable Recommendations").font = Font(
        size=12, bold=True, color="4C1D95"
    )
    cur_row += 1
    for idx, rec in enumerate(input_data.recommendations or ["No recommendations generated."], start=1):
        ws_insights.cell(row=cur_row, column=1, value=f"{idx}. {sanitize_excel_value(rec)}")
        cur_row += 1
    _autofit_columns(ws_insights)

    # 5. Charts Worksheet (Native OpenPyXL BarChart)
    ws_charts = wb.create_sheet("Charts")
    ws_charts["A1"] = "AgentOS Native Excel Charts"
    ws_charts["A1"].font = Font(size=14, bold=True, color="4C1D95")
    if first_chart_range is not None:
        hdr_r, end_r, chart_title = first_chart_range
        chart = BarChart()
        chart.type = "col"
        chart.style = 10
        chart.title = chart_title
        chart.y_axis.title = "Total"
        chart.x_axis.title = "Group"
        data_ref = Reference(ws_insights, min_col=3, min_row=hdr_r, max_row=end_r)
        cats_ref = Reference(ws_insights, min_col=1, min_row=hdr_r + 1, max_row=end_r)
        chart.add_data(data_ref, titles_from_data=True)
        chart.set_categories(cats_ref)
        chart.width = 18
        chart.height = 10
        ws_charts.add_chart(chart, "A3")
    else:
        ws_charts["A3"] = "No tabular grouped dataset series available for native Excel charting."

    # 6. Sources Worksheet (when web search sources exist)
    if input_data.sources:
        ws_src = wb.create_sheet("Sources")
        src_hdrs = ["#", "Title", "URL", "Domain", "Published Date", "Snippet"]
        for c_i, h in enumerate(src_hdrs, start=1):
            ws_src.cell(row=1, column=c_i, value=h)
        _style_header_row(ws_src, 1, len(src_hdrs))
        ws_src.freeze_panes = "A2"
        for idx, src in enumerate(input_data.sources, start=1):
            r = idx + 1
            ws_src.cell(row=r, column=1, value=idx)
            ws_src.cell(row=r, column=2, value=sanitize_excel_value(src.get("title")))
            ws_src.cell(row=r, column=3, value=sanitize_excel_value(src.get("url")))
            ws_src.cell(row=r, column=4, value=sanitize_excel_value(src.get("domain")))
            ws_src.cell(row=r, column=5, value=sanitize_excel_value(src.get("published_date") or ""))
            ws_src.cell(row=r, column=6, value=sanitize_excel_value(src.get("snippet")))
        _autofit_columns(ws_src)

    wb.save(target_path)
    return ExcelReportOutput(
        ok=True,
        report_id=report_id,
        file_name=file_name,
        size_bytes=target_path.stat().st_size,
        worksheets=wb.sheetnames,
    )


async def run_excel_report_generator(input_data: ExcelReportInput) -> ExcelReportOutput:
    """Generate a formatted OpenPyXL Excel workbook asynchronously."""
    try:
        return await asyncio.to_thread(_build_excel_sync, input_data)
    except Exception as exc:
        return ExcelReportOutput(ok=False, error=f"Excel generation failed: {exc}")
