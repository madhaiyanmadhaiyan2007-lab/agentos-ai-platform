"""Official Model Context Protocol (MCP) Server exposing AgentOS tools via stdio transport."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

# Ensure MCP child process never emits application logs onto the JSON-RPC stdout stream
os.environ["AGENTOS_LOG_STREAM"] = "stderr"
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")

# Ensure backend root is importable when launched via `python -m mcp_server.server`
BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from mcp.server.fastmcp import FastMCP  # noqa: E402

from tools.chart_generator import ChartGeneratorInput, run_chart_generator  # noqa: E402
from tools.csv_analyzer import CSVAnalysisInput, run_csv_analysis  # noqa: E402
from tools.excel_generator import ExcelReportInput, run_excel_report_generator  # noqa: E402
from tools.pdf_generator import PDFReportInput, run_pdf_report_generator  # noqa: E402
from tools.web_search import WebSearchInput, run_web_search  # noqa: E402

mcp = FastMCP(
    name="agentos-mcp-server",
    log_level="WARNING",
    instructions=(
        "AgentOS MCP Server exposing allowlisted web research, CSV analytics, chart generation, "
        "PDF generation, and Excel workbook tools. All file operations are restricted to authorized "
        "upload and output directories."
    ),
)


@mcp.tool(
    name="web_search",
    description="Search public web sources using DuckDuckGo, Tavily, or Serper with SSRF protection.",
)
async def mcp_web_search(queries: List[str], max_results_per_query: int = 5) -> Dict[str, Any]:
    validated = WebSearchInput(queries=queries, max_results_per_query=max_results_per_query)
    result = await run_web_search(validated)
    return result.model_dump()


@mcp.tool(
    name="csv_analyzer",
    description="Deterministic Pandas & NumPy dataset profiling, aggregations, correlations, trends, and outlier detection.",
)
async def mcp_csv_analyzer(
    stored_filename: str,
    objective: str = "",
    group_by_hint: Optional[str] = None,
    metric_hint: Optional[str] = None,
) -> Dict[str, Any]:
    validated = CSVAnalysisInput(
        stored_filename=stored_filename,
        objective=objective,
        group_by_hint=group_by_hint,
        metric_hint=metric_hint,
    )
    result = await run_csv_analysis(validated)
    return result.model_dump()


@mcp.tool(
    name="chart_generator",
    description="Render Matplotlib PNG visualizations and structured Recharts datasets from Pandas analysis.",
)
async def mcp_chart_generator(
    task_id: str,
    analysis_data: Dict[str, Any],
    objective: str = "",
    preferred_types: Optional[List[str]] = None,
) -> Dict[str, Any]:
    validated = ChartGeneratorInput(
        task_id=task_id,
        objective=objective,
        analysis_data=analysis_data,
        preferred_types=preferred_types or [],
    )
    result = await run_chart_generator(validated)
    return result.model_dump()


@mcp.tool(
    name="pdf_report_generator",
    description="Generate branded ReportLab PDF reports with tables, charts, citations, and page numbers.",
)
async def mcp_pdf_report_generator(
    task_id: str,
    title: str,
    objective: str,
    category: str,
    summary: str,
    report_id: str = "",
    sections: Optional[List[Dict[str, str]]] = None,
    recommendations: Optional[List[str]] = None,
    sources: Optional[List[Dict[str, Any]]] = None,
    analysis_data: Optional[Dict[str, Any]] = None,
    charts: Optional[List[Dict[str, Any]]] = None,
    verification_status: str = "Verified",
    verification_notes: Optional[List[str]] = None,
    model_name: str = "",
    include_cover_page: bool = True,
) -> Dict[str, Any]:
    validated = PDFReportInput(
        task_id=task_id,
        report_id=report_id,
        title=title,
        objective=objective,
        category=category,
        summary=summary,
        sections=sections or [],
        recommendations=recommendations or [],
        sources=sources or [],
        analysis_data=analysis_data,
        charts=charts or [],
        verification_status=verification_status,
        verification_notes=verification_notes or [],
        model_name=model_name,
        include_cover_page=include_cover_page,
    )
    result = await run_pdf_report_generator(validated)
    return result.model_dump()


@mcp.tool(
    name="excel_report_generator",
    description="Generate multi-sheet OpenPyXL Excel workbooks with formulas, filters, conditional formatting, and charts.",
)
async def mcp_excel_report_generator(
    task_id: str,
    title: str,
    objective: str,
    category: str,
    summary: str,
    report_id: str = "",
    recommendations: Optional[List[str]] = None,
    sources: Optional[List[Dict[str, Any]]] = None,
    analysis_data: Optional[Dict[str, Any]] = None,
    stored_csv_filename: Optional[str] = None,
    verification_status: str = "Verified",
    verification_score: Optional[int] = None,
    verification_summary: str = "",
    model_name: str = "",
) -> Dict[str, Any]:
    validated = ExcelReportInput(
        task_id=task_id,
        report_id=report_id,
        title=title,
        objective=objective,
        category=category,
        summary=summary,
        recommendations=recommendations or [],
        sources=sources or [],
        analysis_data=analysis_data,
        stored_csv_filename=stored_csv_filename,
        verification_status=verification_status,
        verification_score=verification_score,
        verification_summary=verification_summary,
        model_name=model_name,
    )
    result = await run_excel_report_generator(validated)
    return result.model_dump()


if __name__ == "__main__":
    mcp.run(transport="stdio")
