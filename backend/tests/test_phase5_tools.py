"""Phase 5 end-to-end tests: web search, CSV analysis, charts, PDF, Excel, SSE, and security."""

import asyncio
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from pypdf import PdfReader

from config import get_settings
from database.session import configure_database, init_db
from main import app
from services.gemini_client import TokenUsage
from tests.auth_helper import authenticate_test_client
from tools import tool_registry
from tools.chart_generator import ChartGeneratorInput, run_chart_generator
from tools.csv_analyzer import CSVAnalysisInput, run_csv_analysis
from tools.excel_generator import ExcelReportInput, run_excel_report_generator, sanitize_excel_value
from tools.pdf_generator import PDFReportInput, run_pdf_report_generator
from tools.registry import ToolExecutionError
from tools.web_search import SearchSource, WebSearchInput, is_safe_public_url, run_web_search
from workflows.state import (
    AnalysisOutput,
    ExecutorOutput,
    PlannerPlan,
    ReportSection,
    ResearchOutput,
    VerifierOutput,
)

SAMPLE_CSV_PATH = Path(__file__).resolve().parent / "fixtures" / "sample_sales.csv"


@pytest.fixture()
def phase5_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "test_phase5.db"
    upload_dir = tmp_path / "uploads"
    output_dir = tmp_path / "outputs"

    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file.as_posix()}")
    monkeypatch.setenv("UPLOAD_DIR", str(upload_dir))
    monkeypatch.setenv("OUTPUT_DIR", str(output_dir))
    monkeypatch.setenv("DEMO_MODE", "false")
    monkeypatch.setenv("GEMINI_API_KEY", "test-fake-key-phase5")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    monkeypatch.setenv("GEMINI_FALLBACK_MODEL", "")
    monkeypatch.setenv("SEARCH_PROVIDER", "duckduckgo")
    monkeypatch.setenv("MCP_ENABLED", "false")
    get_settings.cache_clear()

    configure_database(f"sqlite:///{db_file.as_posix()}")
    init_db()

    try:
        with TestClient(app) as client:
            authenticate_test_client(client)
            yield client, upload_dir, output_dir
    finally:
        get_settings.cache_clear()


def _wait_for_terminal(client: TestClient, task_id: str, timeout: float = 6.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        res = client.get(f"/api/tasks/{task_id}")
        assert res.status_code == 200
        data = res.json()
        if data["status"] in {"completed", "failed", "cancelled"}:
            return data
        time.sleep(0.05)
    raise AssertionError(f"Task {task_id} did not finish within {timeout}s")


def test_tool_registry_allowlist_and_ssrf_guards() -> None:
    tools = tool_registry.list_tools()
    names = {t["name"] for t in tools}
    assert names == {
        "web_search",
        "csv_analyzer",
        "chart_generator",
        "pdf_report_generator",
        "excel_report_generator",
    }

    with pytest.raises(ToolExecutionError):
        asyncio.run(tool_registry.invoke("arbitrary_shell_exec", {}))

    assert is_safe_public_url("https://docs.python.org/3/") is True
    assert is_safe_public_url("http://127.0.0.1:8000/secret") is False
    assert is_safe_public_url("http://169.254.169.254/latest/meta-data/") is False
    assert is_safe_public_url("http://localhost/admin") is False
    assert is_safe_public_url("http://192.168.1.10/") is False
    assert is_safe_public_url("file:///etc/passwd") is False


def test_web_search_deduplication_and_failure_handling(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test A & G: deduplicated public sources and graceful handling when provider fails."""
    mock_hits = [
        SearchSource(
            title="<b>LangGraph Multi-Agent Docs</b>",
            url="https://langchain-ai.github.io/langgraph/",
            snippet="Stateful multi-agent orchestration framework.",
            published_date="2026-01-10",
            provider="duckduckgo",
            domain="langchain-ai.github.io",
        ),
        SearchSource(
            title="<b>LangGraph Multi-Agent Docs</b>",
            url="https://langchain-ai.github.io/langgraph",  # duplicate normalized URL
            snippet="Duplicate entry",
            provider="duckduckgo",
            domain="langchain-ai.github.io",
        ),
        SearchSource(
            title="FastAPI Security Guide",
            url="https://fastapi.tiangolo.com/tutorial/security/",
            snippet="Official FastAPI security documentation.",
            provider="duckduckgo",
            domain="fastapi.tiangolo.com",
        ),
    ]
    monkeypatch.setattr("tools.web_search._search_duckduckgo_sync", lambda q, n: mock_hits)
    out = asyncio.run(run_web_search(WebSearchInput(queries=["langgraph multi-agent"])))
    assert out.ok is True
    assert len(out.sources) == 2
    assert out.sources[0].title == "LangGraph Multi-Agent Docs"

    # Simulate provider outage (never fabricates URLs)
    def fail_search(q, n):
        raise ConnectionError("DuckDuckGo temporarily unreachable")

    async def fail_fallback(q, n, timeout):
        raise ConnectionError("Fallback temporarily unreachable")

    async def fail_ddg_ia(q, n, timeout):
        raise ConnectionError("DDG IA temporarily unreachable")

    async def noop_sleep(_s: float) -> None:
        return None

    monkeypatch.setattr("tools.web_search._search_duckduckgo_sync", fail_search)
    monkeypatch.setattr("tools.web_search._search_wikipedia_fallback", fail_fallback)
    monkeypatch.setattr("tools.web_search._search_ddg_instant_fallback", fail_ddg_ia)
    monkeypatch.setattr("tools.web_search.asyncio.sleep", noop_sleep)
    err_out = asyncio.run(run_web_search(WebSearchInput(queries=["ai trends"])))
    assert err_out.ok is False
    assert err_out.sources == []
    assert "unavailable" in (err_out.error or "").lower()


def test_csv_analysis_charts_pdf_and_excel_integrity(phase5_client) -> None:
    """Tests B, C, D, E & G: CSV upload, exact revenue math, charts, PDF, Excel formulas & injection guard."""
    client, upload_dir, output_dir = phase5_client

    # 1. Upload sample_sales.csv
    csv_bytes = SAMPLE_CSV_PATH.read_bytes()
    upl_res = client.post(
        "/api/uploads",
        files={"file": ("sample_sales.csv", csv_bytes, "text/csv")},
    )
    assert upl_res.status_code == 201
    stored_name = f"{upl_res.json()['id']}.csv"

    # Test B: Deterministic Pandas calculations on sample_sales.csv
    analysis = asyncio.run(run_csv_analysis(CSVAnalysisInput(stored_filename=stored_name, objective="Revenue analysis")))
    assert analysis.ok is True
    assert analysis.row_count == 10
    assert analysis.column_count == 7
    assert analysis.business_metrics["primary_metric"] == "Revenue"
    # Exact sum: 3000+2400+3000+1800+2400+3500+1800+1800+900+2400 = 23000.00
    assert analysis.business_metrics["primary_metric_total"] == 23000.0
    assert analysis.business_metrics["primary_metric_average"] == 2300.0
    cat_map = {r["group"]: r["sum"] for r in analysis.business_metrics["category_breakdown"]}
    assert cat_map["AI Software"] == 10700.0
    assert cat_map["Cloud Compute"] == 7800.0
    assert cat_map["Data Tools"] == 4500.0
    top_prod = analysis.business_metrics["top_products"][0]
    assert top_prod["group"] == "AgentOS Pro"
    assert top_prod["sum"] == 6500.0

    # Test C: Automatic Matplotlib chart generation
    charts_out = asyncio.run(
        run_chart_generator(
            ChartGeneratorInput(
                task_id="AGT-TEST-01",
                objective="Revenue trends and category correlations",
                analysis_data=analysis.model_dump(),
            )
        )
    )
    assert charts_out.ok is True
    assert len(charts_out.charts) >= 3
    chart_types = {c.chart_type for c in charts_out.charts}
    assert {"bar", "pie", "line"}.issubset(chart_types)
    for ch in charts_out.charts:
        img_res = client.get(ch.image_url)
        assert img_res.status_code == 200
        assert img_res.headers["content-type"] == "image/png"

    # Test D: ReportLab PDF Generation & readability
    sources = [
        {
            "title": "Enterprise AI Analytics Report",
            "url": "https://example.com/ai-analytics",
            "snippet": "Benchmark insights <script>alert(1)</script> & metrics.",
            "domain": "example.com",
        }
    ]
    pdf_out = asyncio.run(
        run_pdf_report_generator(
            PDFReportInput(
                task_id="AGT-TEST-01",
                title="Q1 Sales & Revenue Intelligence Report",
                objective="Analyze sample_sales.csv revenue and product leaders.",
                category="Data Analysis",
                summary="Total revenue reached $23,000.00 led by AI Software ($10,700.00).",
                sections=[ReportSection(heading="Key Findings", content="AgentOS Pro led product revenue at $6,500.00.").model_dump()],
                recommendations=["Expand AgentOS Pro North America pipeline."],
                sources=sources,
                analysis_data=analysis.model_dump(),
                charts=[c.model_dump() for c in charts_out.charts],
                verification_status="Verified (100/100)",
                verification_notes=["All numbers match deterministic Pandas output."],
                model_name="gemini-3.5-flash-lite",
            )
        )
    )
    assert pdf_out.ok is True
    pdf_path = output_dir / pdf_out.file_name
    assert pdf_path.exists() and pdf_out.size_bytes > 1000
    reader = PdfReader(str(pdf_path))
    assert len(reader.pages) >= 2
    extracted_text = "\n".join(page.extract_text() or "" for page in reader.pages)
    assert "Q1 Sales" in extracted_text
    assert "23,000.00" in extracted_text

    # Test E: Excel Generation + Formula Injection Defense
    assert sanitize_excel_value("=CMD|'/C calc'!A0") == "'=CMD|'/C calc'!A0"
    assert sanitize_excel_value("+SUM(A1:A2)") == "'+SUM(A1:A2)"

    xlsx_out = asyncio.run(
        run_excel_report_generator(
            ExcelReportInput(
                task_id="AGT-TEST-01",
                title="Q1 Sales Workbook",
                objective="Analyze sample_sales.csv",
                category="Data Analysis",
                summary="Total revenue $23,000.00 across 10 transactions.",
                recommendations=["Double down on AI Software"],
                sources=sources,
                analysis_data=analysis.model_dump(),
                stored_csv_filename=stored_name,
                verification_status="Verified",
                model_name="gemini-3.5-flash-lite",
            )
        )
    )
    assert xlsx_out.ok is True
    xlsx_path = output_dir / xlsx_out.file_name
    wb = load_workbook(str(xlsx_path), data_only=False)
    assert {"Executive Summary", "Dataset", "Statistical Analysis", "Key Insights", "Charts", "Sources"}.issubset(
        set(wb.sheetnames)
    )
    ws_stats = wb["Statistical Analysis"]
    formula_cells = [ws_stats.cell(row=r, column=8).value for r in range(2, 6)]
    assert any(isinstance(v, str) and v.startswith("=SUM(Dataset!") for v in formula_cells)
    assert len(wb["Charts"]._charts) == 1
    wb.close()

    # Test G: Invalid CSV & path traversal guards
    bad_csv_path = upload_dir / "malformed_empty.csv"
    bad_csv_path.write_text("", encoding="utf-8")
    empty_res = asyncio.run(run_csv_analysis(CSVAnalysisInput(stored_filename="malformed_empty.csv")))
    assert empty_res.ok is False
    assert client.get("/api/reports/charts/../../.env").status_code in {400, 404}
    assert client.get("/api/reports/nonexistent-id/download").status_code == 404


def test_combined_autonomous_workflow_sse_db_and_downloads(
    phase5_client,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Test F: Combined CSV + charts + PDF + Excel + SSE events + DB persistence + downloads."""
    client, _upload_dir, _output_dir = phase5_client

    async def fake_generate_structured(*, schema_cls, **kwargs):
        await asyncio.sleep(0.05)  # Yield briefly so SSE subscriber connects cleanly on Planner start
        usage = TokenUsage(prompt_tokens=40, candidates_tokens=30, total_tokens=70)
        if schema_cls is PlannerPlan:
            return (
                PlannerPlan(
                    category="Data Analysis",
                    complexity="complex",
                    objective_summary="Analyze sales dataset and produce PDF & Excel reports",
                    steps=["Profile CSV", "Generate charts", "Create PDF & Excel", "Verify"],
                    selected_agents=["planner", "analysis", "executor", "verifier"],
                    selected_tools=[
                        "csv_analyzer",
                        "chart_generator",
                        "pdf_report_generator",
                        "excel_report_generator",
                    ],
                ),
                usage,
                "gemini-3.5-flash-lite",
            )
        if schema_cls is AnalysisOutput:
            return (
                AnalysisOutput(
                    patterns=["AI Software leads revenue at $10,700.00"],
                    key_insights=["Total revenue is $23,000.00 with an average of $2,300.00 per deal."],
                    conclusions=["AgentOS Pro is the top-performing product ($6,500.00)."],
                ),
                usage,
                "gemini-3.5-flash-lite",
            )
        if schema_cls is ExecutorOutput:
            return (
                ExecutorOutput(
                    title="Q1 Sales Intelligence Report",
                    summary="Total revenue reached $23,000.00 across 10 orders, led by AI Software.",
                    sections=[
                        ReportSection(
                            heading="Category Performance",
                            content="AI Software generated $10,700.00, Cloud Compute $7,800.00, Data Tools $4,500.00.",
                        )
                    ],
                    recommendations=["Scale AgentOS Pro sales campaigns."],
                ),
                usage,
                "gemini-3.5-flash-lite",
            )
        return (
            VerifierOutput(
                passed=True,
                completeness_score=98,
                verification_limitations=["Mocked Gemini narrative check; deterministic Pandas/PDF/XLSX verified."],
                summary="All computed revenue metrics and generated PDF/XLSX files verified.",
            ),
            usage,
            "gemini-3.5-flash-lite",
        )

    monkeypatch.setattr("services.gemini_client.gemini_service.generate_structured", fake_generate_structured)

    upl = client.post(
        "/api/uploads",
        files={"file": ("sample_sales.csv", SAMPLE_CSV_PATH.read_bytes(), "text/csv")},
    )
    assert upl.status_code == 201
    upload_id = upl.json()["id"]

    tools_res = client.get("/api/tools")
    assert tools_res.status_code == 200
    assert tools_res.json()["total"] == 5

    create_res = client.post(
        "/api/tasks",
        json={
            "instruction": "Analyze the uploaded sales CSV and generate PDF and Excel reports with charts.",
            "category": "Data Analysis",
            "upload_id": upload_id,
            "human_approval_required": False,
        },
    )
    assert create_res.status_code == 201
    task_id = create_res.json()["id"]

    seen_events: list[str] = []
    deadline = time.time() + 6.0
    with client.stream("GET", f"/api/tasks/{task_id}/events", timeout=6.0) as s:
        assert s.status_code == 200
        for line in s.iter_lines():
            if time.time() > deadline:
                raise AssertionError("SSE stream timed out")
            if line.startswith("event: "):
                ev = line.split("event: ", 1)[1].strip()
                seen_events.append(ev)
                if ev in {"completed", "failed", "cancelled"}:
                    break

    for expected in (
        "tool_selected",
        "tool_started",
        "tool_completed",
        "dataset_loaded",
        "analysis_completed",
        "chart_generated",
        "report_generated",
        "artifact_verified",
        "completed",
    ):
        assert expected in seen_events, f"Missing SSE event: {expected}"

    detail = client.get(f"/api/tasks/{task_id}").json()
    assert detail["status"] == "completed"
    assert detail["analysis_results"]["business_metrics"]["primary_metric_total"] == 23000.0
    assert len(detail["charts_metadata"]) >= 3
    assert len(detail["tool_executions"]) >= 4
    formats = {r["format"]: r for r in detail["reports"]}
    assert "PDF" in formats and "XLSX" in formats

    pdf_dl = client.get(formats["PDF"]["download_url"])
    assert pdf_dl.status_code == 200
    assert pdf_dl.headers["content-type"] == "application/pdf"
    assert pdf_dl.content.startswith(b"%PDF")

    # Verify final Verifier status & score replaced "Pending Verification" in PDF
    from io import BytesIO

    pdf_reader = PdfReader(BytesIO(pdf_dl.content))
    pdf_text = "\n".join(p.extract_text() or "" for p in pdf_reader.pages)
    assert "Verified (98/100)" in pdf_text
    assert "Pending Verification" not in pdf_text

    xlsx_dl = client.get(formats["XLSX"]["download_url"])
    assert xlsx_dl.status_code == 200
    assert "spreadsheetml.sheet" in xlsx_dl.headers["content-type"]
    assert xlsx_dl.content[:2] == b"PK"

    # Verify final Verifier status & score replaced "Pending Verification" in Excel
    wb_dl = load_workbook(BytesIO(xlsx_dl.content), data_only=False)
    exec_values = [
        str(wb_dl["Executive Summary"].cell(row=r, column=2).value or "")
        for r in range(5, 16)
    ]
    assert "Verified (98/100)" in exec_values
    assert "98/100" in exec_values
    assert "Pending Verification" not in exec_values
    assert len(wb_dl["Charts"]._charts) == 1
    wb_dl.close()
