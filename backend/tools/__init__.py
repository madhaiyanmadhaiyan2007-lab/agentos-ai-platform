"""Allowlisted tools registration with risk levels, categories, and MCP exposure."""

from tools.chart_generator import ChartGeneratorInput, ChartGeneratorOutput, run_chart_generator
from tools.csv_analyzer import CSVAnalysisInput, CSVAnalysisOutput, run_csv_analysis
from tools.excel_generator import ExcelReportInput, ExcelReportOutput, run_excel_report_generator
from tools.pdf_generator import PDFReportInput, PDFReportOutput, run_pdf_report_generator
from tools.registry import RegisteredTool, tool_registry
from tools.web_search import WebSearchInput, WebSearchOutput, run_web_search


def register_builtin_tools() -> None:
    """Register all allowlisted AgentOS tools idempotently with risk classifications."""
    tools = [
        RegisteredTool(
            name="web_search",
            description="Search public web sources using DuckDuckGo, Tavily, or Serper with SSRF protection.",
            category="research",
            risk_level="medium",
            requires_approval=False,
            mcp_exposed=True,
            input_schema=WebSearchInput,
            output_schema=WebSearchOutput,
            timeout_seconds=25.0,
            permissions=["network:public_search"],
            handler=run_web_search,
        ),
        RegisteredTool(
            name="csv_analyzer",
            description="Deterministic Pandas & NumPy dataset profiling, aggregations, correlations, trends, and outlier detection.",
            category="analytics",
            risk_level="low",
            requires_approval=False,
            mcp_exposed=True,
            input_schema=CSVAnalysisInput,
            output_schema=CSVAnalysisOutput,
            timeout_seconds=20.0,
            permissions=["filesystem:uploads_read"],
            handler=run_csv_analysis,
        ),
        RegisteredTool(
            name="chart_generator",
            description="Render Matplotlib PNG visualizations and structured Recharts datasets from Pandas analysis.",
            category="visualization",
            risk_level="low",
            requires_approval=False,
            mcp_exposed=True,
            input_schema=ChartGeneratorInput,
            output_schema=ChartGeneratorOutput,
            timeout_seconds=20.0,
            permissions=["filesystem:outputs_write"],
            handler=run_chart_generator,
        ),
        RegisteredTool(
            name="pdf_report_generator",
            description="Generate branded ReportLab PDF reports with tables, charts, citations, and page numbers.",
            category="reporting",
            risk_level="medium",
            requires_approval=False,
            mcp_exposed=True,
            input_schema=PDFReportInput,
            output_schema=PDFReportOutput,
            timeout_seconds=25.0,
            permissions=["filesystem:outputs_write"],
            handler=run_pdf_report_generator,
        ),
        RegisteredTool(
            name="excel_report_generator",
            description="Generate multi-sheet OpenPyXL Excel workbooks with formulas, filters, conditional formatting, and charts.",
            category="reporting",
            risk_level="medium",
            requires_approval=False,
            mcp_exposed=True,
            input_schema=ExcelReportInput,
            output_schema=ExcelReportOutput,
            timeout_seconds=25.0,
            permissions=["filesystem:outputs_write"],
            handler=run_excel_report_generator,
        ),
    ]
    for tool in tools:
        tool_registry.register(tool)


register_builtin_tools()

__all__ = ["tool_registry", "register_builtin_tools"]
