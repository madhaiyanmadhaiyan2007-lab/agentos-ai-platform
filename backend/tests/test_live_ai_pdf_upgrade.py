"""Tests for Admin-only Live Gemini AI, atomic daily quota, model-call caps, PDF code rendering, and inline preview."""

from __future__ import annotations

import asyncio
import time
from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader

from config import get_settings
from database.session import configure_database, init_db
from main import app
from services.gemini_client import GeminiNetworkError, TokenUsage, gemini_service
from services.security import rate_limiter
from tests.auth_helper import authenticate_test_client
from tools.pdf_generator import PDFReportInput, run_pdf_report_generator
from workflows.state import (
    ExecutorOutput,
    PlannerPlan,
    ReportSection,
    ResearchOutput,
    VerifierOutput,
)


def _setup_isolated_env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    demo_mode: bool = False,
    live_admin_only: bool = True,
    max_live_per_day: int = 15,
    max_calls_per_task: int = 10,
) -> None:
    db_file = tmp_path / "live_ai_upgrade.db"
    up_dir = tmp_path / "uploads"
    out_dir = tmp_path / "outputs"
    up_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file.as_posix()}")
    monkeypatch.setenv("UPLOAD_DIR", up_dir.as_posix())
    monkeypatch.setenv("OUTPUT_DIR", out_dir.as_posix())
    monkeypatch.setenv("DEMO_MODE", "true" if demo_mode else "false")
    monkeypatch.setenv("GEMINI_API_KEY", "test-live-upgrade-key-not-real-0000")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    monkeypatch.setenv("GEMINI_FALLBACK_MODEL", "")
    monkeypatch.setenv("MCP_ENABLED", "false")
    monkeypatch.setenv("DEPLOYMENT_PROFILE", "standard")
    monkeypatch.setenv("LIVE_AI_ADMIN_ONLY", "true" if live_admin_only else "false")
    monkeypatch.setenv("MAX_LIVE_TASKS_PER_DAY", str(max_live_per_day))
    monkeypatch.setenv("MAX_MODEL_CALLS_PER_TASK", str(max_calls_per_task))
    monkeypatch.setenv("ENABLE_HUMAN_APPROVAL", "false")
    monkeypatch.setenv("AUTH_ALLOW_SELF_REGISTRATION", "true")
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "false")

    get_settings.cache_clear()
    configure_database(f"sqlite:///{db_file.as_posix()}")
    init_db()
    rate_limiter.reset()


def _wait_for_task_terminal(client: TestClient, task_id: str, timeout: float = 12.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        res = client.get(f"/api/tasks/{task_id}")
        assert res.status_code == 200
        data = res.json()
        if data["status"] in {"completed", "failed", "cancelled"}:
            return data
        time.sleep(0.08)
    raise AssertionError(f"Task {task_id} did not finish within {timeout}s")


def test_admin_only_live_ai_and_atomic_daily_quota(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Only Admin accounts may invoke live AI, and daily quota persists atomically across restarts."""
    _setup_isolated_env(tmp_path, monkeypatch, max_live_per_day=2)

    async def fake_generate(*, schema_cls, **kwargs):
        usage = TokenUsage(prompt_tokens=15, candidates_tokens=25, total_tokens=40)
        if schema_cls is PlannerPlan:
            return (
                PlannerPlan(
                    category="Operations",
                    complexity="simple",
                    objective_summary="Simple live check",
                    steps=["Plan", "Execute", "Verify"],
                    selected_agents=["planner", "executor", "verifier"],
                    selected_tools=[],
                ),
                usage,
                "gemini-3.5-flash-lite",
            )
        if schema_cls is ExecutorOutput:
            return (
                ExecutorOutput(
                    title="Operational Brief",
                    summary="Completed concise operational briefing.",
                    sections=[ReportSection(heading="Summary", content="Everything verified cleanly.")],
                ),
                usage,
                "gemini-3.5-flash-lite",
            )
        return (
            VerifierOutput(passed=True, completeness_score=95, summary="Verified."),
            usage,
            "gemini-3.5-flash-lite",
        )

    monkeypatch.setattr(gemini_service, "generate_structured", fake_generate)

    try:
        with TestClient(app) as client:
            # First user is bootstrapped as Admin
            admin_auth = authenticate_test_client(client, email="admin@agentos.test", display_name="Admin")
            admin_headers = {"Authorization": f"Bearer {admin_auth['access_token']}"}

            # Second user registers as Operator
            op_reg = client.post(
                "/api/auth/register",
                json={
                    "email": "op@agentos.test",
                    "password": "AgentOS-Test-Pass-2026!",
                    "display_name": "Op User",
                    "tenant_id": "default",
                },
            )
            assert op_reg.status_code == 201
            op_headers = {"Authorization": f"Bearer {op_reg.json()['access_token']}"}

            # Third user promoted/demoted to Viewer
            v_reg = client.post(
                "/api/auth/register",
                json={
                    "email": "viewer@agentos.test",
                    "password": "AgentOS-Test-Pass-2026!",
                    "display_name": "Viewer User",
                    "tenant_id": "default",
                },
            )
            assert v_reg.status_code == 201
            v_id = v_reg.json()["user"]["id"]
            assert (
                client.patch(
                    f"/api/auth/users/{v_id}/role",
                    headers=admin_headers,
                    json={"role": "viewer", "is_active": True},
                ).status_code
                == 200
            )
            viewer_headers = {"Authorization": f"Bearer {v_reg.json()['access_token']}"}

            # Operator is blocked from live mode, allowed in demo mode
            op_live = client.post(
                "/api/tasks",
                headers=op_headers,
                json={"instruction": "Live request by operator", "category": "Research", "execution_mode": "live"},
            )
            assert op_live.status_code == 403

            op_demo = client.post(
                "/api/tasks",
                headers=op_headers,
                json={"instruction": "Demo request by operator", "category": "Research", "execution_mode": "demo"},
            )
            assert op_demo.status_code == 201

            # Viewer is blocked from both live and demo task execution
            assert (
                client.post(
                    "/api/tasks",
                    headers=viewer_headers,
                    json={"instruction": "Viewer blocked", "category": "Research", "execution_mode": "demo"},
                ).status_code
                == 403
            )

            # Admin succeeds up to daily limit (2)
            t1 = client.post(
                "/api/tasks",
                headers=admin_headers,
                json={"instruction": "First admin live task", "category": "Project Planning", "execution_mode": "live"},
            )
            assert t1.status_code == 201
            _wait_for_task_terminal(client, t1.json()["id"])

            t2 = client.post(
                "/api/tasks",
                headers=admin_headers,
                json={"instruction": "Second admin live task", "category": "Project Planning", "execution_mode": "live"},
            )
            assert t2.status_code == 201
            _wait_for_task_terminal(client, t2.json()["id"])

            q_res = client.get("/api/tasks/quota", headers=admin_headers)
            assert q_res.status_code == 200
            assert q_res.json()["used"] == 2
            assert q_res.json()["remaining"] == 0

        # Simulate app restart — quota MUST remain persisted at 2/2 and block the 3rd live request
        with TestClient(app) as client_restarted:
            login = client_restarted.post(
                "/api/auth/login",
                json={"email": "admin@agentos.test", "password": "AgentOS-Test-Pass-2026!"},
            )
            assert login.status_code == 200
            admin_headers_2 = {"Authorization": f"Bearer {login.json()['access_token']}"}
            t3 = client_restarted.post(
                "/api/tasks",
                headers=admin_headers_2,
                json={"instruction": "Third admin live task", "category": "Project Planning", "execution_mode": "live"},
            )
            assert t3.status_code == 429
    finally:
        get_settings.cache_clear()


def test_per_task_model_call_cap_across_retries_and_resume(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Enforce max 10 actual HTTP/retry model calls per task and block over-budget resumes."""
    _setup_isolated_env(tmp_path, monkeypatch, max_calls_per_task=4)
    monkeypatch.setenv("GEMINI_MAX_ATTEMPTS", "3")
    get_settings.cache_clear()

    invoke_counter = {"count": 0}

    async def fake_invoke_once(*, schema_cls, **kwargs):
        invoke_counter["count"] += 1
        if schema_cls is PlannerPlan:
            return (
                PlannerPlan(
                    category="Project Planning",
                    complexity="simple",
                    objective_summary="Retry budget test",
                    steps=["Plan", "Execute", "Verify"],
                    selected_agents=["planner", "executor", "verifier"],
                    selected_tools=[],
                ),
                TokenUsage(prompt_tokens=10, candidates_tokens=10, total_tokens=20),
                "gemini-3.5-flash-lite",
            )
        # Executor hits 2 transient 503s then succeeds on 3rd attempt (total = 1 Planner + 3 Executor = 4 calls!)
        if schema_cls is ExecutorOutput:
            if invoke_counter["count"] <= 3:
                raise GeminiNetworkError("Gemini service temporarily unavailable (503 high demand).")
            return (
                ExecutorOutput(
                    title="Budget Boundary Draft",
                    summary="Draft created right before hitting 4/4 model-call cap.",
                    sections=[ReportSection(heading="Details", content="Preserved draft content.")],
                ),
                TokenUsage(prompt_tokens=20, candidates_tokens=30, total_tokens=50),
                "gemini-3.5-flash-lite",
            )
        return (
            VerifierOutput(passed=True, completeness_score=90, summary="OK"),
            TokenUsage(prompt_tokens=5, candidates_tokens=5, total_tokens=10),
            "gemini-3.5-flash-lite",
        )

    monkeypatch.setattr(gemini_service, "_invoke_once", fake_invoke_once)

    # Make compute_backoff_delay near-instant in test
    import services.gemini_client as gc_mod

    monkeypatch.setattr(gc_mod, "compute_backoff_delay", lambda *a, **kw: 0.01)

    try:
        with TestClient(app) as client:
            authenticate_test_client(client, email="admin@agentos.test")
            res = client.post(
                "/api/tasks",
                json={"instruction": "Test call budget boundary", "category": "Project Planning", "execution_mode": "live"},
            )
            assert res.status_code == 201
            task_id = res.json()["id"]
            finished = _wait_for_task_terminal(client, task_id)

            # Exactly 4 calls happened (1 Planner + 3 Executor attempts); Verifier must NOT invoke attempt #5!
            assert invoke_counter["count"] == 4
            assert finished["status"] == "failed"
            assert finished["model_usage"]["model_calls"] == 4
            assert finished["can_resume_verification"] is False

            # Resume endpoint also enforces 4/4 cap with 429
            resume_res = client.post(f"/api/tasks/{task_id}/resume-verification")
            assert resume_res.status_code == 429
    finally:
        get_settings.cache_clear()


def test_java_linkedlist_research_auto_pdf_with_code_and_inline_preview(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Educational/Research prompts without 'pdf' automatically generate formatted PDF + inline SAMEORIGIN preview."""
    _setup_isolated_env(tmp_path, monkeypatch, max_live_per_day=15, max_calls_per_task=10)

    captured_tools: list[list[str]] = []

    async def fake_generate(*, schema_cls, **kwargs):
        usage = TokenUsage(prompt_tokens=80, candidates_tokens=220, total_tokens=300)
        if schema_cls is PlannerPlan:
            return (
                PlannerPlan(
                    category="Research",
                    complexity="complex",
                    objective_summary="Explain LinkedList in Java with architecture and code examples",
                    steps=["Research concepts", "Draft Java guide & code", "Verify PDF output"],
                    selected_agents=["planner", "research", "executor", "verifier"],
                    selected_tools=[],  # Deliberately omit pdf_report_generator to test auto-selection
                ),
                usage,
                "gemini-3.5-flash-lite",
            )
        if schema_cls is ResearchOutput:
            return (
                ResearchOutput(
                    key_themes=["Doubly-linked nodes", "Deque & List interfaces", "O(1) head/tail operations"],
                    model_knowledge_notes=[
                        "java.util.LinkedList<E> implements List<E> and Deque<E> using doubly-linked nodes."
                    ],
                ),
                usage,
                "gemini-3.5-flash-lite",
            )
        if schema_cls is ExecutorOutput:
            return (
                ExecutorOutput(
                    title="Java LinkedList Architecture & Practical Guide",
                    summary="Comprehensive technical breakdown of java.util.LinkedList<E> with operations, complexity, and runnable Java code.",
                    sections=[
                        ReportSection(
                            heading="Core Architecture & Internals",
                            content=(
                                "### How LinkedList Works\n"
                                "`java.util.LinkedList<E>` stores elements in doubly-linked `Node<E>` wrappers with `prev` and `next` pointers.\n"
                                "- **Fast Ends**: `addFirst` and `removeLast` run in O(1) time.\n"
                                "- **Random Access**: `get(index)` traverses sequentially in O(n) time."
                            ),
                        ),
                        ReportSection(
                            heading="Runnable Java LinkedList Example",
                            content=(
                                "Below is a complete **Java** demonstration using `LinkedList<String>`:\n"
                                "```java\n"
                                "import java.util.LinkedList;\n\n"
                                "public class LinkedListDemo {\n"
                                "    public static void main(String[] args) {\n"
                                "        LinkedList<String> queue = new LinkedList<>();\n"
                                "        queue.addFirst(\"Alpha\");\n"
                                "        queue.addLast(\"Beta\");\n"
                                "        System.out.println(\"Head: \" + queue.peekFirst());\n"
                                "    }\n"
                                "}\n"
                                "```\n"
                                "Use **ArrayList** when indexed reads dominate."
                            ),
                        ),
                    ],
                    recommendations=[
                        "Prefer LinkedList when implementing FIFO queues or frequent head/tail insertions."
                    ],
                ),
                usage,
                "gemini-3.5-flash-lite",
            )
        return (
            VerifierOutput(
                passed=True,
                completeness_score=98,
                summary="Technical accuracy, Java generic types, and code formatting verified.",
            ),
            usage,
            "gemini-3.5-flash-lite",
        )

    monkeypatch.setattr(gemini_service, "generate_structured", fake_generate)

    try:
        with TestClient(app) as client:
            authenticate_test_client(client, email="admin@agentos.test")
            res = client.post(
                "/api/tasks",
                json={
                    "instruction": "Java language in LinkedList concept",
                    "category": "Research",
                    "execution_mode": "live",
                },
            )
            assert res.status_code == 201
            task_id = res.json()["id"]
            done = _wait_for_task_terminal(client, task_id)

            assert done["status"] == "completed"
            captured_tools.append(done["selected_tools"] or [])
            assert "pdf_report_generator" in (done["selected_tools"] or [])
            assert len(done["reports"]) == 1
            report = done["reports"][0]
            assert report["format"] == "PDF"
            assert report["is_demo"] is False

            # Default download keeps attachment + DENY
            dl_res = client.get(f"/api/reports/{report['id']}/download")
            assert dl_res.status_code == 200
            assert dl_res.content.startswith(b"%PDF")
            assert "attachment" in dl_res.headers.get("content-disposition", "").lower()
            assert dl_res.headers.get("x-frame-options") == "DENY"

            # Inline preview serves inline + SAMEORIGIN strictly on PDF responses
            inline_res = client.get(f"/api/reports/{report['id']}/download?inline=true")
            assert inline_res.status_code == 200
            assert inline_res.headers.get("content-type", "").startswith("application/pdf")
            assert "inline" in inline_res.headers.get("content-disposition", "").lower()
            assert inline_res.headers.get("x-frame-options") == "SAMEORIGIN"

            # Inspect PDF text via pypdf to verify Java generics & code block rendered without XML stripping
            pdf_text = "\n".join(page.extract_text() or "" for page in PdfReader(BytesIO(dl_res.content)).pages)
            assert "Java LinkedList Architecture" in pdf_text
            assert "JAVA CODE" in pdf_text
            assert "LinkedList<String>" in pdf_text
            assert "addFirst" in pdf_text
    finally:
        get_settings.cache_clear()


def test_demo_executor_clean_wording_and_non_pdf_stays_x_frame_deny(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Demo reports contain no outdated Phase 3/SQLite wording and non-PDF ?inline=true stays X-Frame-Options: DENY."""
    _setup_isolated_env(tmp_path, monkeypatch, demo_mode=True)

    try:
        with TestClient(app) as client:
            authenticate_test_client(client, email="admin@agentos.test")
            res = client.post(
                "/api/tasks",
                json={
                    "instruction": "Java language in LinkedList concept",
                    "category": "Research",
                    "execution_mode": "demo",
                },
            )
            assert res.status_code == 201
            done = _wait_for_task_terminal(client, res.json()["id"])
            assert done["status"] == "completed"
            assert len(done["reports"]) == 1
            rep = done["reports"][0]

            dl_md = client.get(f"/api/reports/{rep['id']}/download?inline=true")
            assert dl_md.status_code == 200
            assert dl_md.headers.get("x-frame-options") == "DENY"
            assert "attachment" in dl_md.headers.get("content-disposition", "").lower()
            text = dl_md.text
            assert "Phase 3" not in text
            assert "SQLite telemetry" not in text
            assert "Demo Placeholder" not in text
    finally:
        get_settings.cache_clear()


def test_direct_pdf_generator_handles_long_wrapped_code_and_xml_symbols(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify ReportLab code card handles '<', '>', '&' and long code lines safely."""
    out_dir = tmp_path / "pdf_only_out"
    out_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("OUTPUT_DIR", out_dir.as_posix())
    get_settings.cache_clear()
    try:
        out = asyncio.run(
            run_pdf_report_generator(
                PDFReportInput(
                    task_id="AGT-PDF-001",
                    title="Generics & Bitwise Operators Guide",
                    objective="Verify XML-safe inline code and Preformatted code cards",
                    category="Research",
                    summary="Testing `List<Map<String, Integer>>` & **bold** text rendering.",
                    sections=[
                        {
                            "heading": "Code Card Stress Test",
                            "content": (
                                "Inspect `a < b && c > d` safely:\n"
                                "```java\n"
                                "Map<String, LinkedList<Integer>> graph = new HashMap<>(); // verify a < b && c > d and very long line exceeding 95 chars to trigger clean text wrapping\n"
                                "```"
                            ),
                        }
                    ],
                )
            )
        )
        assert out.ok is True
        pdf_path = out_dir / out.file_name
        assert pdf_path.exists()
        extracted = "\n".join(p.extract_text() or "" for p in PdfReader(str(pdf_path)).pages)
        assert "Map<String, LinkedList<Integer>>" in extracted
    finally:
        get_settings.cache_clear()
