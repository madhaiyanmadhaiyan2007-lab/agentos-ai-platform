"""Idempotent bootstrap & isolated synthetic portfolio demo data seeder (no hardcoded passwords)."""

from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timedelta, timezone

from config import get_settings
from database.models import (
    AgentExecution,
    ApprovalRequest,
    AuditLog,
    ExecutionLog,
    GeneratedReport,
    Task,
    TaskAnalyticsSnapshot,
    ToolExecution,
    UploadedFile,
    User,
)
import database.session as db_session
from services.auth import hash_password
from services.logging_config import logger
from services.storage import get_output_root, get_upload_root
from tools.chart_generator import ChartGeneratorInput, run_chart_generator
from tools.csv_analyzer import CSVAnalysisInput, run_csv_analysis
from tools.excel_generator import ExcelReportInput, run_excel_report_generator
from tools.pdf_generator import PDFReportInput, run_pdf_report_generator

SYNTHETIC_SALES_CSV = """Date,Region,Category,Product,Units,Unit_Price,Revenue
2026-01-05,North America,AI Software,AgentOS Pro,10,300,3000
2026-01-12,Europe,Cloud Compute,GPU Pod A10,5,500,2500
2026-01-19,North America,AI Software,AgentOS Pro,12,290,3480
2026-02-02,Asia Pacific,Data Tools,Vector Indexer,9,200,1800
2026-02-11,Europe,AI Software,Workflow Studio,8,300,2400
2026-02-18,North America,Cloud Compute,GPU Pod A10,6,490,2940
2026-03-04,North America,Data Tools,Data Connector,9,200,1800
2026-03-14,Asia Pacific,AI Software,Workflow Studio,6,300,1800
2026-03-22,Europe,Data Tools,Vector Indexer,6,150,900
2026-03-29,North America,Cloud Compute,GPU Pod H100,4,600,2400
"""

DEMO_SALES_TASK_ID = "DEMO-PORTFOLIO-SALES"
DEMO_RESEARCH_TASK_ID = "DEMO-PORTFOLIO-RESEARCH"
DEMO_HITL_TASK_ID = "DEMO-PORTFOLIO-HITL"
DEMO_UPLOAD_ID = "upl_demo_sales_q1"
DEMO_UPLOAD_FILENAME = "demo_portfolio_sales_2026.csv"


def _upsert_admin_bootstrap(db) -> None:
    settings = get_settings()
    email = (settings.admin_bootstrap_email or "").strip().lower()
    password = settings.admin_bootstrap_password or ""
    if not email or len(password) < 8:
        return
    existing = db.query(User).filter(User.email == email).first()
    if existing is None:
        db.add(
            User(
                id=f"usr_{uuid.uuid4().hex[:12]}",
                email=email,
                display_name="Workspace Admin",
                role="admin",
                tenant_id="default",
                password_hash=hash_password(password),
                auth_provider="local",
                is_active=True,
            )
        )
        db.commit()
        logger.info("Bootstrapped admin account for tenant 'default' (%s).", email)


def _ensure_demo_viewer_user(db) -> User | None:
    settings = get_settings()
    if not settings.demo_viewer_enabled:
        return None
    email = (settings.demo_viewer_email or "").strip().lower()
    password = settings.demo_viewer_password or ""
    tenant_id = (settings.demo_viewer_tenant_id or "recruiter-demo").strip() or "recruiter-demo"
    if not email or len(password) < 8:
        logger.warning(
            "DEMO_VIEWER_ENABLED=true skipped: set DEMO_VIEWER_EMAIL and DEMO_VIEWER_PASSWORD (8+ chars)."
        )
        return None

    user = db.query(User).filter(User.email == email).first()
    if user is None:
        user = User(
            id="usr_demo_viewer_ro",
            email=email,
            display_name="Recruiter Demo (Read-Only)",
            role="viewer",
            tenant_id=tenant_id,
            password_hash=hash_password(password),
            auth_provider="local",
            is_active=True,
        )
        db.add(user)
    else:
        user.role = "viewer"
        user.tenant_id = tenant_id
        user.display_name = "Recruiter Demo (Read-Only)"
        user.is_active = True
        user.password_hash = hash_password(password)
    db.commit()
    db.refresh(user)
    return user


def _ensure_demo_csv_upload(db, viewer: User) -> UploadedFile:
    upload_path = get_upload_root() / DEMO_UPLOAD_FILENAME
    raw_bytes = SYNTHETIC_SALES_CSV.encode("utf-8")
    if not upload_path.exists():
        upload_path.write_bytes(raw_bytes)
    sha256 = hashlib.sha256(raw_bytes).hexdigest()

    existing = db.get(UploadedFile, DEMO_UPLOAD_ID)
    if existing is None:
        existing = UploadedFile(
            id=DEMO_UPLOAD_ID,
            owner_id=viewer.id,
            tenant_id=viewer.tenant_id,
            original_filename="sample_sales.csv",
            stored_filename=DEMO_UPLOAD_FILENAME,
            content_type="text/csv",
            extension=".csv",
            size_bytes=len(raw_bytes),
            sha256=sha256,
            preview_lines=SYNTHETIC_SALES_CSV.strip().splitlines()[:5],
        )
        db.add(existing)
        db.commit()
        db.refresh(existing)
    return existing


def _add_agent_steps(db, task_id: str, now: datetime, statuses: dict[str, tuple[str, str, int]]) -> None:
    meta = [
        ("planner", "Planner Agent", 1),
        ("research", "Research Agent", 2),
        ("analysis", "Analysis Agent", 3),
        ("executor", "Executor Agent", 4),
        ("verifier", "Verifier Agent", 5),
    ]
    for agent_id, agent_name, step_order in meta:
        st, msg, dur = statuses[agent_id]
        db.add(
            AgentExecution(
                task_id=task_id,
                agent_id=agent_id,
                agent_name=agent_name,
                step_order=step_order,
                status=st,
                message=msg,
                started_at=now - timedelta(seconds=max(1, step_order * 2)),
                completed_at=now if st in {"completed", "skipped"} else None,
                duration_ms=dur,
            )
        )


def _ensure_report_row(
    db,
    *,
    viewer: User,
    task_id: str,
    report_id: str,
    title: str,
    category: str,
    fmt: str,
    file_name: str,
    summary: str,
    sections: list[dict[str, str]],
    size_bytes: int,
) -> None:
    row = db.get(GeneratedReport, report_id)
    if row is None:
        db.add(
            GeneratedReport(
                id=report_id,
                owner_id=viewer.id,
                tenant_id=viewer.tenant_id,
                task_id=task_id,
                title=title,
                category=category,
                format=fmt,
                file_name=file_name,
                summary=summary,
                sections=sections,
                is_demo=True,
                size_bytes=size_bytes,
            )
        )
    else:
        row.file_name = file_name
        row.size_bytes = size_bytes


async def _seed_sales_task_if_needed(db, viewer: User, upload: UploadedFile) -> None:
    now = datetime.now(timezone.utc)
    existing = db.get(Task, DEMO_SALES_TASK_ID)
    out_root = get_output_root()
    need_files = (
        existing is None
        or len(existing.reports) < 2
        or not all((out_root / r.file_name).is_file() for r in existing.reports)
    )
    if existing is not None and not need_files:
        return

    analysis_out = await run_csv_analysis(
        CSVAnalysisInput(stored_filename=upload.stored_filename, objective="Analyze synthetic quarterly revenue")
    )
    analysis_dict = analysis_out.model_dump() if analysis_out.ok else {}
    charts_out = await run_chart_generator(
        ChartGeneratorInput(
            task_id=DEMO_SALES_TASK_ID,
            objective="Synthetic quarterly sales breakdown by region, category, and trend",
            analysis_data=analysis_dict,
        )
    )
    chart_dicts = [c.model_dump() for c in charts_out.charts] if charts_out.ok else []

    sections = [
        {
            "heading": "Executive Sales Overview",
            "content": "Deterministic Pandas profiling over 10 synthetic Q1 transactions shows total revenue of $23,020 across North America, Europe, and Asia Pacific.",
        },
        {
            "heading": "Category & Product Performance",
            "content": "AI Software leads category revenue, anchored by AgentOS Pro and Workflow Studio, followed by Cloud Compute GPU instances.",
        },
    ]
    recommendations = [
        "Expand AI Software enterprise licensing across North America and Europe.",
        "Bundle GPU Pod capacity tiers with Workflow Studio automation plans.",
    ]
    pdf_out = await run_pdf_report_generator(
        PDFReportInput(
            task_id=DEMO_SALES_TASK_ID,
            report_id="rpt_demo_sales_pdf",
            title="Synthetic Q1 Sales Performance & Visualization Report",
            objective="Profile synthetic revenue metrics and export executive deliverables.",
            category="Data Analysis",
            summary="Verified deterministic dataset analysis with regional breakdowns, trend visuals, and multi-sheet Excel output.",
            sections=sections,
            recommendations=recommendations,
            analysis_data=analysis_dict,
            charts=chart_dicts,
            verification_status="Verified (100/100)",
            model_name="deterministic-demo",
        )
    )
    xlsx_out = await run_excel_report_generator(
        ExcelReportInput(
            task_id=DEMO_SALES_TASK_ID,
            report_id="rpt_demo_sales_xlsx",
            title="Synthetic Q1 Sales Performance Workbook",
            objective="Export raw dataset, Pandas aggregations, and charts into Excel.",
            category="Data Analysis",
            summary="Formula-verified multi-sheet Excel workbook generated from synthetic Q1 sales dataset.",
            recommendations=recommendations,
            analysis_data=analysis_dict,
            stored_csv_filename=upload.stored_filename,
            verification_status="Verified (100/100)",
            verification_score=100,
            verification_summary="All spreadsheet metrics verified against Pandas summary.",
            model_name="deterministic-demo",
        )
    )

    if existing is None:
        task = Task(
            id=DEMO_SALES_TASK_ID,
            owner_id=viewer.id,
            tenant_id=viewer.tenant_id,
            instruction="Analyze uploaded synthetic sales CSV for revenue totals, regional trends, and export PDF + Excel reports.",
            category="Data Analysis",
            status="completed",
            execution_mode="demo",
            progress=100,
            upload_id=upload.id,
            human_approval_required=False,
            selected_agents=["planner", "analysis", "executor", "verifier"],
            selected_tools=["csv_analyzer", "chart_generator", "pdf_report_generator", "excel_report_generator"],
            analysis_results=analysis_dict,
            charts_metadata=chart_dicts,
            verification_result={
                "passed": True,
                "completeness_score": 100,
                "summary": "Deterministic metrics, chart PNGs, PDF, and formula-sanitized Excel workbook verified.",
                "verification_limitations": ["Deterministic portfolio demo data"],
                "issues": [],
            },
            result_summary="Completed synthetic Q1 dataset analysis ($23,020 total revenue across 10 transactions) with verified PDF & Excel deliverables.",
            created_at=now - timedelta(hours=2),
            started_at=now - timedelta(hours=2),
            completed_at=now - timedelta(hours=2) + timedelta(seconds=6),
            duration_seconds=6.4,
        )
        db.add(task)
        db.flush()
        _add_agent_steps(
            db,
            DEMO_SALES_TASK_ID,
            now,
            {
                "planner": ("completed", "Selected Analysis -> Executor -> Verifier route", 420),
                "research": ("skipped", "Skipped by Planner conditional routing", 0),
                "analysis": ("completed", f"Extracted deterministic summary & {len(chart_dicts)} charts", 1180),
                "executor": ("completed", "Generated verified PDF report & OpenPyXL workbook", 2410),
                "verifier": ("completed", "Score 100/100: All deterministic totals & artifacts verified", 510),
            },
        )
        for tool_name, risk, dur in (
            ("csv_analyzer", "low", 410),
            ("chart_generator", "low", 770),
            ("pdf_report_generator", "medium", 1320),
            ("excel_report_generator", "medium", 940),
        ):
            db.add(
                ToolExecution(
                    task_id=DEMO_SALES_TASK_ID,
                    tool_name=tool_name,
                    status="completed",
                    transport="local_fallback",
                    risk_level=risk,
                    duration_ms=dur,
                    input_summary="Synthetic Q1 sales dataset",
                    output_summary="Completed cleanly",
                    completed_at=now,
                )
            )
        db.add(
            ExecutionLog(
                task_id=DEMO_SALES_TASK_ID,
                agent="Verifier",
                level="success",
                message="Verified deterministic sales metrics, 3 charts, PDF deliverable, and Excel workbook.",
            )
        )
        db.add(
            TaskAnalyticsSnapshot(
                task_id=DEMO_SALES_TASK_ID,
                metric_date=now.strftime("%Y-%m-%d"),
                execution_mode="demo",
                category="Data Analysis",
                status="completed",
                duration_seconds=6.4,
            )
        )

    _ensure_report_row(
        db,
        viewer=viewer,
        task_id=DEMO_SALES_TASK_ID,
        report_id="rpt_demo_sales_pdf",
        title="Synthetic Q1 Sales Performance Report",
        category="Data Analysis",
        fmt="pdf",
        file_name=pdf_out.file_name,
        summary="Deterministic Pandas analysis and Matplotlib visualizations compiled into ReportLab PDF.",
        sections=sections,
        size_bytes=pdf_out.size_bytes,
    )
    _ensure_report_row(
        db,
        viewer=viewer,
        task_id=DEMO_SALES_TASK_ID,
        report_id="rpt_demo_sales_xlsx",
        title="Synthetic Q1 Sales Performance (Workbook)",
        category="Data Analysis",
        fmt="xlsx",
        file_name=xlsx_out.file_name,
        summary="Multi-sheet OpenPyXL workbook with live SUM formulas, charts, and injection neutralization.",
        sections=sections,
        size_bytes=xlsx_out.size_bytes,
    )
    db.commit()


async def _seed_research_and_hitl_tasks_if_needed(db, viewer: User) -> None:
    now = datetime.now(timezone.utc)
    res_task = db.get(Task, DEMO_RESEARCH_TASK_ID)
    out_root = get_output_root()
    need_res_pdf = res_task is None or not any(
        (out_root / r.file_name).is_file() for r in res_task.reports
    )
    if need_res_pdf:
        sections = [
            {
                "heading": "LangGraph Stateful Routing",
                "content": "Conditional multi-agent routing reduces token overhead by skipping unnecessary nodes while preserving bounded verification retries.",
            },
            {
                "heading": "MCP & Security Governance",
                "content": "Tool allowlists, SSRF IPv4/IPv6 validation, and database-enforced HITL approval gates protect agent actions from unauthorized execution.",
            },
        ]
        pdf_out = await run_pdf_report_generator(
            PDFReportInput(
                task_id=DEMO_RESEARCH_TASK_ID,
                report_id="rpt_demo_research_pdf",
                title="Enterprise Multi-Agent Architecture & MCP Security Brief",
                objective="Summarize safe LangGraph + MCP governance patterns for production AI systems.",
                category="Research",
                summary="Portfolio architecture brief showcasing cited technical synthesis, conditional routing, and ReportLab PDF export.",
                sections=sections,
                recommendations=[
                    "Enforce human approval checkpoints before external or state-mutating tool actions.",
                    "Separate deterministic analytics tooling from natural-language synthesis.",
                ],
                sources=[
                    {
                        "title": "Model Context Protocol Specification",
                        "url": "https://modelcontextprotocol.io/specification",
                        "snippet": "Standardized JSON-RPC protocol connecting LLM hosts with isolated tool servers.",
                        "domain": "modelcontextprotocol.io",
                    }
                ],
                verification_status="Verified (98/100)",
                model_name="deterministic-demo",
            )
        )
        if res_task is None:
            res_task = Task(
                id=DEMO_RESEARCH_TASK_ID,
                owner_id=viewer.id,
                tenant_id=viewer.tenant_id,
                instruction="Compile an executive architecture brief on safe LangGraph orchestration and MCP tool governance.",
                category="Research",
                status="completed",
                execution_mode="demo",
                progress=100,
                human_approval_required=False,
                selected_agents=["planner", "research", "executor", "verifier"],
                selected_tools=["web_search", "pdf_report_generator"],
                research_sources=[
                    {
                        "title": "Model Context Protocol Specification",
                        "url": "https://modelcontextprotocol.io/specification",
                        "snippet": "Standardized JSON-RPC protocol connecting LLM hosts with isolated tool servers.",
                        "domain": "modelcontextprotocol.io",
                    }
                ],
                verification_result={
                    "passed": True,
                    "completeness_score": 98,
                    "summary": "Brief structure, citations, and PDF rendering verified.",
                    "verification_limitations": ["Deterministic portfolio demo data"],
                    "issues": [],
                },
                result_summary="Compiled enterprise multi-agent governance brief and exported verified PDF deliverable.",
                created_at=now - timedelta(days=1),
                started_at=now - timedelta(days=1),
                completed_at=now - timedelta(days=1) + timedelta(seconds=4),
                duration_seconds=4.2,
            )
            db.add(res_task)
            db.flush()
            _add_agent_steps(
                db,
                DEMO_RESEARCH_TASK_ID,
                now - timedelta(days=1),
                {
                    "planner": ("completed", "Selected Research -> Executor -> Verifier route", 310),
                    "research": ("completed", "Compiled vetted public protocol references", 890),
                    "analysis": ("skipped", "Skipped by Planner conditional routing", 0),
                    "executor": ("completed", "Built ReportLab PDF executive brief", 1120),
                    "verifier": ("completed", "Score 98/100: Citations and layout verified", 440),
                },
            )
            db.add(
                ToolExecution(
                    task_id=DEMO_RESEARCH_TASK_ID,
                    tool_name="pdf_report_generator",
                    status="completed",
                    transport="local_fallback",
                    risk_level="medium",
                    duration_ms=1120,
                    input_summary="Architecture brief sections & citation",
                    output_summary="Generated PDF brief cleanly",
                    completed_at=now - timedelta(days=1),
                )
            )
            db.add(
                TaskAnalyticsSnapshot(
                    task_id=DEMO_RESEARCH_TASK_ID,
                    metric_date=(now - timedelta(days=1)).strftime("%Y-%m-%d"),
                    execution_mode="demo",
                    category="Research",
                    status="completed",
                    duration_seconds=4.2,
                )
            )
        _ensure_report_row(
            db,
            viewer=viewer,
            task_id=DEMO_RESEARCH_TASK_ID,
            report_id="rpt_demo_research_pdf",
            title="Enterprise Multi-Agent Architecture Brief",
            category="Research",
            fmt="pdf",
            file_name=pdf_out.file_name,
            summary="Cited technical brief covering LangGraph conditional routing and MCP security boundaries.",
            sections=sections,
            size_bytes=pdf_out.size_bytes,
        )

    hitl_task = db.get(Task, DEMO_HITL_TASK_ID)
    if hitl_task is None:
        hitl_task = Task(
            id=DEMO_HITL_TASK_ID,
            owner_id=viewer.id,
            tenant_id=viewer.tenant_id,
            instruction="Draft external deployment audit summary and pause for Human-in-the-Loop operator approval.",
            category="Report Generation",
            status="awaiting_approval",
            execution_mode="demo",
            progress=65,
            human_approval_required=True,
            approval_reason="Backend HITL gate paused execution before generating final deliverable.",
            selected_agents=["planner", "executor", "verifier"],
            selected_tools=["pdf_report_generator"],
            result_summary="Paused at HITL checkpoint awaiting authorized Operator/Admin confirmation.",
            created_at=now - timedelta(hours=5),
            started_at=now - timedelta(hours=5),
        )
        db.add(hitl_task)
        db.flush()
        _add_agent_steps(
            db,
            DEMO_HITL_TASK_ID,
            now - timedelta(hours=5),
            {
                "planner": ("completed", "Selected Report Generation route with HITL gate", 280),
                "research": ("skipped", "Skipped by Planner conditional routing", 0),
                "analysis": ("skipped", "Skipped by Planner conditional routing", 0),
                "executor": ("running", "Awaiting human operator approval before artifact write", 0),
                "verifier": ("pending", "Waiting on Executor deliverable", 0),
            },
        )
        db.add(
            ApprovalRequest(
                id="apr_demo_hitl_showcase",
                owner_id=viewer.id,
                tenant_id=viewer.tenant_id,
                task_id=DEMO_HITL_TASK_ID,
                action_name="executor_deliverable",
                tool_name="pdf_report_generator",
                purpose="Portfolio HITL showcase: only Operator/Admin roles can approve or reject (Viewer role receives 403).",
                parameters={"category": "Report Generation", "deliverable": "pdf"},
                risk_level="medium",
                status="pending",
                expires_at=now + timedelta(days=30),
            )
        )
        db.add(
            ExecutionLog(
                task_id=DEMO_HITL_TASK_ID,
                agent="Governance",
                level="warning",
                message="Execution paused cleanly at backend Human-in-the-Loop approval checkpoint.",
            )
        )
    db.commit()


async def ensure_cloud_accounts_and_demo_data() -> None:
    """Seed optional admin bootstrap & isolated read-only demo viewer data cleanly."""
    with db_session.SessionLocal() as db:
        _upsert_admin_bootstrap(db)
        viewer = _ensure_demo_viewer_user(db)
        if viewer is None:
            return
        upload = _ensure_demo_csv_upload(db, viewer)
        await _seed_sales_task_if_needed(db, viewer, upload)
        await _seed_research_and_hitl_tasks_if_needed(db, viewer)
        logger.info(
            "Seeded isolated read-only demo viewer workspace (tenant=%s, email=%s).",
            viewer.tenant_id,
            viewer.email,
        )
