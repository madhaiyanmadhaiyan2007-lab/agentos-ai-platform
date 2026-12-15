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
    max_calls_per_task: int = 12,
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



def test_pdf_parses_inline_spaced_unclosed_fences_and_multiple_languages(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify inline, spaced, unclosed, and multi-language code blocks render into high-contrast cards across pages."""
    from tools.pdf_generator import _parse_markdown_blocks

    out_dir = tmp_path / "pdf_multi_out"
    out_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("OUTPUT_DIR", out_dir.as_posix())
    get_settings.cache_clear()

    long_java = "\n".join(
        [
            "public class MultiPageList<T> {",
            "    private static final class Node<T> { T val; Node<T> next; }",
            *[f"    public void op{i}() {{ /* step {i} */ }}" for i in range(42)],
            "}",
        ]
    )
    sample_content = (
        "1. Inline block: ```java public class InlineNode { int val; InlineNode next; }```\n"
        "2. Spaced fence:\n"
        "``` java\n"
        "public class Indented {\n"
        "    public static void main(String[] args) {\n"
        "        System.out.println(\"Indented\");\n"
        "    }\n"
        "}\n"
        "```\n"
        "```python\n"
        "def walk(head):\n"
        "    return head\n"
        "```\n"
        "```cpp\n"
        "#include <list>\nstd::list<int> items = {1, 2};\n"
        "```\n"
        "```c\n"
        "struct Node { int v; struct Node* next; };\n"
        "```\n"
        "```javascript\n"
        "const list = [1, 2];\nconsole.log(list.shift());\n"
        "```\n"
        "```sql\n"
        "SELECT id, status FROM tasks WHERE execution_mode = 'live';\n"
        "```\n"
        "```java\n"
        f"{long_java}\n"
        "```\n"
        "```python\n"
        "def unclosed_tail():\n"
        "    return True"
    )

    blocks = _parse_markdown_blocks(sample_content)
    code_blocks = [(lang, body) for kind, lang, body in blocks if kind == "code"]
    assert len(code_blocks) == 9
    assert "public class InlineNode" in code_blocks[0][1]
    assert "    public static void main" in code_blocks[1][1]
    assert "def unclosed_tail" in code_blocks[-1][1]

    try:
        out = asyncio.run(
            run_pdf_report_generator(
                PDFReportInput(
                    task_id="AGT-PDF-MULTI",
                    title="Multi-Language Code Formatting Suite",
                    objective="Validate Java, Python, C++, C, JavaScript, SQL and multi-page splitting",
                    category="Research",
                    summary="Validating high-contrast monospace cards and page breaks.",
                    sections=[{"heading": "Languages & Long Code", "content": sample_content}],
                )
            )
        )
        assert out.ok is True
        pdf_path = out_dir / out.file_name
        reader = PdfReader(str(pdf_path))
        assert len(reader.pages) >= 2
        full_text = "\n".join(p.extract_text() or "" for p in reader.pages)
        for badge in ("JAVA CODE", "PYTHON CODE", "C++ CODE", "C CODE", "JAVASCRIPT CODE", "SQL CODE"):
            assert badge in full_text
        assert "unclosed_tail" in full_text
    finally:
        get_settings.cache_clear()


def test_web_search_timeout_retry_and_wikipedia_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    """Timeout or outage on primary DuckDuckGo triggers bounded retry then Wikipedia fallback (and honors SSRF)."""
    from tools.web_search import SearchSource, WebSearchInput, run_web_search

    attempts = {"ddg": 0}

    def slow_fail_ddg(q: str, n: int):
        attempts["ddg"] += 1
        raise TimeoutError("duckduckgo socket timed out")

    async def fake_wiki(q: str, n: int, timeout: float):
        return [
            SearchSource(
                title="Linked list — Wikipedia",
                url="https://en.wikipedia.org/wiki/Linked_list",
                snippet="In computer science, a linked list is a linear collection of data elements.",
                provider="wikipedia_fallback",
                domain="en.wikipedia.org",
            ),
            SearchSource(
                title="Internal SSRF Blocked",
                url="http://127.0.0.1:8000/secret",
                snippet="Should be dropped by SSRF guard",
                provider="wikipedia_fallback",
                domain="127.0.0.1",
            ),
        ]

    async def fast_sleep(_s: float) -> None:
        return None

    monkeypatch.setenv("SEARCH_PROVIDER", "duckduckgo")
    monkeypatch.setenv("SEARCH_FALLBACK_ENABLED", "true")
    get_settings.cache_clear()
    monkeypatch.setattr("tools.web_search._search_duckduckgo_sync", slow_fail_ddg)
    monkeypatch.setattr("tools.web_search._search_wikipedia_fallback", fake_wiki)
    monkeypatch.setattr("tools.web_search.asyncio.sleep", fast_sleep)

    try:
        out = asyncio.run(run_web_search(WebSearchInput(queries=["Java LinkedList"])))
        assert out.ok is True
        assert out.provider_used == "wikipedia_fallback"
        assert attempts["ddg"] == 2
        assert len(out.sources) == 1
        assert out.sources[0].url == "https://en.wikipedia.org/wiki/Linked_list"
    finally:
        get_settings.cache_clear()


def test_verifier_records_search_limitation_and_caps_score_when_search_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When web_search fails, Research continues cleanly and Verifier never inflates external-research scores."""
    from agents.research import run_research_agent
    from agents.verifier import run_verifier_agent

    out_dir = tmp_path / "ver_cap_out"
    out_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("OUTPUT_DIR", out_dir.as_posix())
    monkeypatch.setenv("GEMINI_API_KEY", "test-fake-key-verifier-cap")
    get_settings.cache_clear()

    def fail_ddg(q: str, n: int):
        raise ConnectionError("DuckDuckGo unreachable")

    async def fail_wiki(q: str, n: int, timeout: float):
        raise ConnectionError("Wikipedia unreachable")

    async def fast_sleep(_s: float) -> None:
        return None

    async def fake_gen(*, schema_cls, **kwargs):
        usage = TokenUsage(prompt_tokens=20, candidates_tokens=30, total_tokens=50)
        if schema_cls is ResearchOutput:
            return (
                ResearchOutput(
                    key_themes=["Singly vs Doubly LinkedList"],
                    model_knowledge_notes=["LinkedList implements List and Deque."],
                ),
                usage,
                "gemini-3.5-flash-lite",
            )
        return (
            VerifierOutput(
                passed=True,
                completeness_score=99,  # Inflated model score; Verifier code must cap & record limitation!
                summary="Checked content cleanly.",
            ),
            usage,
            "gemini-3.5-flash-lite",
        )

    monkeypatch.setattr("tools.web_search._search_duckduckgo_sync", fail_ddg)
    monkeypatch.setattr("tools.web_search._search_wikipedia_fallback", fail_wiki)
    monkeypatch.setattr("tools.web_search.asyncio.sleep", fast_sleep)
    monkeypatch.setattr("services.gemini_client.gemini_service.generate_structured", fake_gen)

    try:
        state = {
            "task_id": "AGT-VERIFY-CAP",
            "instruction": "Java language in LinkedList concept",
            "requested_category": "Research",
            "classified_category": "Research",
            "plan_steps": ["Search", "Synthesize", "Verify"],
            "selected_tools": ["web_search", "pdf_report_generator"],
            "search_queries": ["Java LinkedList"],
            "revision_count": 0,
        }
        r_out, _, _, sources = asyncio.run(run_research_agent(state))
        assert sources == []
        assert "web search" in (r_out.limitations or "").lower()

        state["research_findings"] = r_out.model_dump()
        state["research_sources"] = sources
        state["draft_output"] = {"title": "Java LinkedList", "summary": "Detailed overview.", "sections": []}
        state["generated_artifacts"] = []

        v_out, _, _ = asyncio.run(run_verifier_agent(state))
        assert v_out.completeness_score <= 82
        assert any("web search" in item.lower() for item in v_out.verification_limitations)
    finally:
        get_settings.cache_clear()



def test_flattened_production_code_inline_headings_and_merged_bullets_repro(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Reproduce production PDF bugs: flattened code, raw ### markers, merged bullets, and structured code_lines."""
    from agents.executor import _merge_section_code_examples
    from workflows.state import CodeExample

    out_dir = tmp_path / "pdf_prod_repro"
    out_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("OUTPUT_DIR", out_dir.as_posix())
    get_settings.cache_clear()

    repro_sec = ReportSection(
        heading="LinkedList Operations & Repro",
        content=(
            "Doubly-linked nodes support fast head/tail edits. ### Key Characteristics "
            "- **addFirst(e)**: Constant O(1) insertion. - **get(i)**: Linear O(n) traversal. "
            "C# also uses LinkedList<T> cleanly.\n"
            "```java\n"
            "import java.util.LinkedList; public class FlattenedRepro { public static void main(String[] args) { LinkedList<String> list = new LinkedList<>(); list.add(\"A\"); for (int i = 0; i < list.size(); i++) { System.out.println(\"v; \" + list.get(i)); } } }\n"
            "```\n"
            "```sql\n"
            "SELECT id, status FROM tasks WHERE execution_mode = 'live' ORDER BY created_at DESC LIMIT 10;\n"
            "```"
        ),
        code_examples=[
            CodeExample(
                language="python",
                caption="Python Deque Equivalent",
                code_lines=[
                    "from collections import deque",
                    "def build_deque(items: list[str]) -> deque[str]:",
                    "    q = deque(items)",
                    "    q.appendleft('head')",
                    "    return q",
                ],
            )
        ],
    )
    _merge_section_code_examples(repro_sec)
    # Exclude=True keeps DB/API ReportSection dict strictly {"heading": str, "content": str}
    dumped = repro_sec.model_dump()
    assert set(dumped.keys()) == {"heading", "content"}
    assert "```python\nfrom collections import deque" in dumped["content"]

    try:
        out = asyncio.run(
            run_pdf_report_generator(
                PDFReportInput(
                    task_id="AGT-PROD-REPRO",
                    title="Production Formatting Regression Verification",
                    objective="Ensure flattened code expands cleanly and no raw ### or merged bullets appear",
                    category="Research",
                    summary="Validating both generation-layer folding and ReportLab formatting.",
                    sections=[dumped],
                )
            )
        )
        assert out.ok is True
        pdf_path = out_dir / out.file_name
        extracted = "\n".join(p.extract_text() or "" for p in PdfReader(str(pdf_path)).pages)

        # Verify raw Markdown heading markers are stripped and bullets are separated on distinct lines
        assert "### Key Characteristics" not in extracted
        assert "Key Characteristics" in extracted
        lines = [ln.strip() for ln in extracted.splitlines() if ln.strip()]
        add_idx = next(i for i, ln in enumerate(lines) if "addFirst(e):" in ln)
        get_idx = next(i for i, ln in enumerate(lines) if "get(i):" in ln)
        assert get_idx == add_idx + 1
        assert "C# also uses LinkedList<T>" in extracted

        # Verify flattened Java expanded onto indented multiline statements while preserving for(...) & string ';'
        assert "import java.util.LinkedList;\n" in extracted
        assert "    public static void main(String[] args) {" in extracted
        assert "for (int i = 0; i < list.size(); i++)" in extracted
        assert 'System.out.println("v; " + list.get(i));' in extracted
        assert "PYTHON CODE" in extracted
        assert "SQL CODE" in extracted

        # Verify Python formatter preserves indentation, # comments, triple-quoted strings, and suites
        from tools.pdf_generator import _format_python_code

        py_sample = 'def demo():\n    x = """a; b"""; y = 2  # keep; comment'
        py_formatted = _format_python_code(py_sample)
        assert py_formatted == 'def demo():\n    x = """a; b"""\n    y = 2  # keep; comment'
        py_inline_suite = "def f(n): total = n + 1; return total"
        assert _format_python_code(py_inline_suite) == "def f(n):\n    total = n + 1\n    return total"
    finally:
        get_settings.cache_clear()



def test_web_search_ddg_instant_fallback_and_bounded_timeout_safety(monkeypatch: pytest.MonkeyPatch) -> None:
    """When primary DDGS and Wikipedia return empty/fail, DDG Instant Answer JSON fallback works without 25s timeout."""
    from tools.web_search import SearchSource, WebSearchInput, run_web_search

    def slow_timeout_ddg(q: str, n: int):
        raise TimeoutError("blocked on cloud egress")

    async def empty_wiki(q: str, n: int, timeout: float):
        return []

    async def fake_ddg_ia(q: str, n: int, timeout: float):
        return [
            SearchSource(
                title="Java LinkedList — Reference",
                url="https://docs.oracle.com/javase/8/docs/api/java/util/LinkedList.html",
                snippet="Doubly-linked list implementation of the List and Deque interfaces.",
                provider="duckduckgo_instant_fallback",
                domain="docs.oracle.com",
            )
        ]

    monkeypatch.setenv("SEARCH_PROVIDER", "duckduckgo")
    monkeypatch.setenv("SEARCH_FALLBACK_ENABLED", "true")
    get_settings.cache_clear()
    monkeypatch.setattr("tools.web_search._search_duckduckgo_sync", slow_timeout_ddg)
    monkeypatch.setattr("tools.web_search._search_wikipedia_fallback", empty_wiki)
    monkeypatch.setattr("tools.web_search._search_ddg_instant_fallback", fake_ddg_ia)

    try:
        t0 = time.perf_counter()
        out = asyncio.run(run_web_search(WebSearchInput(queries=["Java LinkedList", "Java Deque"])))
        elapsed = time.perf_counter() - t0
        assert elapsed < 5.0
        assert out.ok is True
        assert out.provider_used == "duckduckgo_instant_fallback"
        assert len(out.sources) == 1
        assert "docs.oracle.com" in out.sources[0].url
    finally:
        get_settings.cache_clear()


def test_pdf_pagination_keeps_captions_and_verification_notes_together(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ensure verification status & limitations never leave a single orphaned bullet alone on the last page."""
    out_dir = tmp_path / "pdf_pagination"
    out_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("OUTPUT_DIR", out_dir.as_posix())
    get_settings.cache_clear()

    long_java = "\n".join(
        [
            "import java.util.LinkedList;",
            "public class LinkedListComprehensive {",
            *[f"    public void step{i}() {{ System.out.println({i}); }}" for i in range(48)],
            "}",
        ]
    )
    sections = [
        {
            "heading": "1. Core Concepts & Operations",
            "content": (
                "### Architecture Overview\n"
                "- **Node Structure**: Stores value, `prev`, and `next` pointers.\n"
                "- **Deque Behavior**: Supports FIFO queues and LIFO stacks.\n\n"
                "**Runnable LinkedList Implementation:**\n"
                f"```java\n{long_java}\n```"
            ),
        },
        {
            "heading": "2. Complexity Comparison",
            "content": (
                "- **Head/Tail Insert**: O(1) constant time.\n"
                "- **Index Lookup**: O(n) sequential traversal.\n"
                "- **Memory Overhead**: Higher than ArrayList due to wrapper nodes."
            ),
        },
    ]

    try:
        out = asyncio.run(
            run_pdf_report_generator(
                PDFReportInput(
                    task_id="AGT-PAGE-OPT",
                    title="Java LinkedList Comprehensive Architectural Report",
                    objective="Verify efficient pagination, attached code captions, and zero single-line orphan pages",
                    category="Research",
                    summary="Validating KeepTogether blocks, 6-line code chunking, and caption attachment.",
                    sections=sections,
                    recommendations=[
                        "Prefer LinkedList for frequent head/tail insertions and removals.",
                        "Prefer ArrayList for cache-friendly random index access.",
                    ],
                    verification_status="Verified (82/100)",
                    verification_notes=[
                        "External web search unavailable or partial; relies on validated model knowledge."
                    ],
                )
            )
        )
        assert out.ok is True
        pdf_path = out_dir / out.file_name
        reader = PdfReader(str(pdf_path))
        assert len(reader.pages) >= 2
        # Confirm the final page is never just a lone limitation sentence without its Verification heading
        last_page_text = reader.pages[-1].extract_text() or ""
        if "External web search unavailable" in last_page_text:
            assert "Verification Status & Limitations" in last_page_text
    finally:
        get_settings.cache_clear()


def test_stage_budget_reserves_verifier_across_repeated_503s_and_fallback_across_categories(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ensure Planner + Research 503 storms switch to fallback early and preserve calls for Executor & Verifier."""
    from config import Settings

    assert Settings(_env_file=None, AUTH_JWT_SECRET="x" * 48).max_model_calls_per_task == 12
    _setup_isolated_env(tmp_path, monkeypatch, max_calls_per_task=12)
    monkeypatch.setenv("GEMINI_FALLBACK_MODEL", "gemini-3.1-flash-lite")
    monkeypatch.setenv("GEMINI_MAX_ATTEMPTS", "3")
    get_settings.cache_clear()

    import httpx
    from google.genai import errors as genai_errors
    import services.gemini_client as gc_mod
    from types import SimpleNamespace

    monkeypatch.setattr(gc_mod, "compute_backoff_delay", lambda *a, **kw: 0.01)

    stage_attempts: dict[str, list[str]] = {
        "PlannerPlan": [],
        "ResearchOutput": [],
        "AnalysisInsights": [],
        "ExecutorOutput": [],
        "VerifierOutput": [],
    }

    async def fake_invoke_once(*, model_name, schema_cls, **kwargs):
        name = schema_cls.__name__
        stage_attempts[name].append(model_name)
        usage = SimpleNamespace(prompt_token_count=20, candidates_token_count=25, total_token_count=45)

        if schema_cls is PlannerPlan:
            if model_name == "gemini-3.5-flash-lite":
                raise genai_errors.APIError(
                    503, {"error": {"code": 503, "message": "503 high demand"}}, httpx.Response(503)
                )
            return (
                PlannerPlan(
                    category="Research",
                    complexity="complex",
                    objective_summary="Java LinkedList comprehensive guide",
                    steps=["Plan", "Research", "Execute PDF", "Verify"],
                    selected_agents=["planner", "research", "executor", "verifier"],
                    selected_tools=["web_search", "pdf_report_generator"],
                    search_queries=["Java LinkedList complexity"],
                ),
                TokenUsage(prompt_tokens=20, candidates_tokens=20, total_tokens=40),
                model_name,
            )

        if schema_cls is ResearchOutput:
            if model_name == "gemini-3.5-flash-lite":
                raise genai_errors.APIError(
                    503, {"error": {"code": 503, "message": "503 high demand"}}, httpx.Response(503)
                )
            return (
                ResearchOutput(
                    supplied_context_facts=["Doubly linked list implements List and Deque."],
                    model_knowledge_notes=["O(1) head/tail insert/delete; O(n) index get."],
                    key_themes=["Nodes", "Deque", "Time Complexity"],
                ),
                TokenUsage(prompt_tokens=25, candidates_tokens=30, total_tokens=55),
                model_name,
            )

        if schema_cls is ExecutorOutput:
            # First primary attempt hits 503, second primary succeeds
            if len(stage_attempts["ExecutorOutput"]) == 1:
                raise genai_errors.APIError(
                    503, {"error": {"code": 503, "message": "503 transient"}}, httpx.Response(503)
                )
            return (
                ExecutorOutput(
                    title="Java LinkedList Technical Guide",
                    summary="Detailed overview of doubly linked nodes, operations, Big-O complexity, and runnable code.",
                    sections=[
                        ReportSection(
                            heading="Runnable Java LinkedList Example",
                            content=(
                                "### Core Operations\n"
                                "- **addFirst / addLast**: O(1)\n"
                                "- **get(index)**: O(n)\n\n"
                                "```java\n"
                                "import java.util.LinkedList;\n"
                                "public class Demo {\n"
                                "    public static void main(String[] args) {\n"
                                "        LinkedList<String> list = new LinkedList<>();\n"
                                "        list.addLast(\"Alpha\");\n"
                                "        System.out.println(list);\n"
                                "    }\n"
                                "}\n"
                                "```"
                            ),
                        )
                    ],
                    recommendations=["Use ArrayList when random index lookup dominates."],
                ),
                TokenUsage(prompt_tokens=40, candidates_tokens=80, total_tokens=120),
                model_name,
            )

        return (
            VerifierOutput(
                passed=True,
                completeness_score=92,
                summary="Verified Java LinkedList guide & PDF artifact.",
            ),
            TokenUsage(prompt_tokens=15, candidates_tokens=15, total_tokens=30),
            model_name,
        )

    monkeypatch.setattr(gemini_service, "_invoke_once", fake_invoke_once)

    async def no_network_search(_inp):
        from tools.web_search import WebSearchOutput

        return WebSearchOutput(ok=False, error="Simulated offline network timeout", sources=[], provider_used="none")

    monkeypatch.setattr("tools.web_search.run_web_search", no_network_search)

    try:
        with TestClient(app) as client:
            authenticate_test_client(client, email="admin@agentos.test")
            res = client.post(
                "/api/tasks",
                json={
                    "instruction": "Explain Java LinkedList with types, operations, time complexity, runnable Java code, and generate a PDF report.",
                    "category": "Research",
                    "execution_mode": "live",
                    "human_approval_required": False,
                },
            )
            assert res.status_code == 201
            done = _wait_for_task_terminal(client, res.json()["id"], timeout=15.0)
            assert done["status"] == "completed"
            assert done["progress"] == 100
            # Planner & Research each switched after 2 primary 503s -> 3 calls each (6 total);
            # Executor took 2 calls (8 total); Verifier still had budget and ran cleanly (9/10)!
            assert stage_attempts["PlannerPlan"] == [
                "gemini-3.5-flash-lite",
                "gemini-3.5-flash-lite",
                "gemini-3.1-flash-lite",
            ]
            assert stage_attempts["ResearchOutput"] == [
                "gemini-3.5-flash-lite",
                "gemini-3.5-flash-lite",
                "gemini-3.1-flash-lite",
            ]
            assert len(stage_attempts["VerifierOutput"]) == 1
            assert done["model_usage"]["model_calls"] <= 12
            assert done["model_usage"]["max_model_calls"] == 12
            assert len(done["reports"]) == 1
            assert done["reports"][0]["format"] == "PDF"

            # Verify Planning category as well
            for k in stage_attempts:
                stage_attempts[k].clear()

            async def fast_plan_or_exec(*, model_name, schema_cls, **kwargs):
                usage = TokenUsage(prompt_tokens=10, candidates_tokens=10, total_tokens=20)
                if schema_cls is PlannerPlan:
                    return (
                        PlannerPlan(
                            category="Project Planning",
                            complexity="simple",
                            objective_summary="Sprint plan",
                            steps=["Scope", "Milestones", "Verify"],
                            selected_agents=["planner", "executor", "verifier"],
                            selected_tools=[],
                        ),
                        usage,
                        model_name,
                    )
                if schema_cls is ExecutorOutput:
                    return (
                        ExecutorOutput(
                            title="Sprint Roadmap",
                            summary="Milestone breakdown.",
                            sections=[ReportSection(heading="Milestones", content="- Week 1: API\n- Week 2: QA")],
                            recommendations=["Track blockers daily."],
                        ),
                        usage,
                        model_name,
                    )
                return (
                    VerifierOutput(passed=True, completeness_score=95, summary="Planning deliverables verified."),
                    usage,
                    model_name,
                )

            monkeypatch.setattr(gemini_service, "_invoke_once", fast_plan_or_exec)
            plan_res = client.post(
                "/api/tasks",
                json={
                    "instruction": "Create a 2-week release roadmap.",
                    "category": "Project Planning",
                    "execution_mode": "live",
                    "human_approval_required": False,
                },
            )
            assert plan_res.status_code == 201
            plan_done = _wait_for_task_terminal(client, plan_res.json()["id"], timeout=12.0)
            assert plan_done["status"] == "completed"
    finally:
        get_settings.cache_clear()


def test_retry_and_fallback_policies_for_404_429_and_non_retryable_401(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """404 switches straight to fallback, 429 retries boundedly with Retry-After, and 401/400 abort without retry."""
    import httpx
    from google.genai import errors as genai_errors
    from types import SimpleNamespace
    import services.gemini_client as gc_mod
    from services.gemini_client import GeminiAuthError, GeminiRateLimitError

    monkeypatch.setenv("GEMINI_API_KEY", "test-fake-policy-key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    monkeypatch.setenv("GEMINI_FALLBACK_MODEL", "gemini-3.1-flash-lite")
    monkeypatch.setenv("GEMINI_MAX_ATTEMPTS", "3")
    get_settings.cache_clear()
    async def _fast_sleep(_s: float) -> None:
        return None

    monkeypatch.setattr(gc_mod.asyncio, "sleep", _fast_sleep)

    calls: list[str] = []

    class PolicyModels:
        def __init__(self, mode: str) -> None:
            self.mode = mode

        def generate_content(self, *, model, contents, config):
            calls.append(model)
            if self.mode == "404_fallback" and model == "gemini-3.5-flash-lite":
                raise genai_errors.APIError(404, {"error": {"code": 404, "message": "Not found"}}, httpx.Response(404))
            if self.mode == "401_no_retry":
                raise genai_errors.APIError(401, {"error": {"code": 401, "message": "Unauthorized"}}, httpx.Response(401))
            if self.mode == "429_exhaust":
                raise genai_errors.APIError(
                    429,
                    {"error": {"code": 429, "message": "Quota exceeded"}},
                    httpx.Response(429, headers={"retry-after": "0.5"}),
                )
            return SimpleNamespace(
                text="{}",
                parsed=VerifierOutput(passed=True, completeness_score=90, summary="OK via fallback"),
                usage_metadata=SimpleNamespace(prompt_token_count=5, candidates_token_count=5, total_token_count=10),
            )

    svc = gc_mod.GeminiClientService()
    try:
        # 1. 404 immediately switches to fallback after 1 primary attempt
        calls.clear()
        monkeypatch.setattr(
            svc,
            "_build_client",
            lambda: (SimpleNamespace(models=PolicyModels("404_fallback")), "gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "k", 30, 3),
        )
        parsed, _, used_model = asyncio.run(
            svc.generate_structured(system_instruction="s", user_prompt="u", schema_cls=VerifierOutput)
        )
        assert parsed.passed is True
        assert used_model == "gemini-3.1-flash-lite"
        assert calls == ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]

        # 2. 401 never retries or calls fallback
        calls.clear()
        monkeypatch.setattr(
            svc,
            "_build_client",
            lambda: (SimpleNamespace(models=PolicyModels("401_no_retry")), "gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "k", 30, 3),
        )
        with pytest.raises(GeminiAuthError):
            asyncio.run(svc.generate_structured(system_instruction="s", user_prompt="u", schema_cls=VerifierOutput))
        assert calls == ["gemini-3.5-flash-lite"]

        # 3. 429 raises GeminiRateLimitError after bounded retries + fallback attempt
        calls.clear()
        monkeypatch.setattr(
            svc,
            "_build_client",
            lambda: (SimpleNamespace(models=PolicyModels("429_exhaust")), "gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "k", 30, 2),
        )
        with pytest.raises(GeminiRateLimitError):
            asyncio.run(svc.generate_structured(system_instruction="s", user_prompt="u", schema_cls=VerifierOutput))
        assert calls == ["gemini-3.5-flash-lite", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]
    finally:
        get_settings.cache_clear()


def test_exhausted_budget_and_draft_pdf_preservation_and_resume_lifecycle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Failed Verifier preserves downloadable Unverified Draft PDF without polluting reports; budget cap disables resume honestly."""
    _setup_isolated_env(tmp_path, monkeypatch, max_calls_per_task=4)
    monkeypatch.setenv("GEMINI_MAX_ATTEMPTS", "3")
    get_settings.cache_clear()

    import services.gemini_client as gc_mod

    monkeypatch.setattr(gc_mod, "compute_backoff_delay", lambda *a, **kw: 0.01)

    # Scenario 1: Budget exhausted right after Executor generates a PDF (4/4 calls)
    call_num = {"n": 0}

    async def exhaust_after_executor(*, schema_cls, **kwargs):
        call_num["n"] += 1
        usage = TokenUsage(prompt_tokens=15, candidates_tokens=20, total_tokens=35)
        if schema_cls is PlannerPlan:
            return (
                PlannerPlan(
                    category="Report Generation",
                    complexity="simple",
                    objective_summary="Generate report",
                    steps=["Plan", "Draft PDF", "Verify"],
                    selected_agents=["planner", "executor", "verifier"],
                    selected_tools=["pdf_report_generator"],
                ),
                usage,
                "gemini-3.5-flash-lite",
            )
        if schema_cls is ExecutorOutput:
            # Consume 2 transient failures + 1 success = calls 2, 3, 4 (total 4/4)
            if call_num["n"] <= 3:
                raise GeminiNetworkError("Gemini service temporarily unavailable (503 high demand).")
            return (
                ExecutorOutput(
                    title="Budget Exhausted Draft Report",
                    summary="Draft PDF generated at call 4/4 before verification.",
                    sections=[ReportSection(heading="Architecture", content="Multi-agent draft content.")],
                    recommendations=["Review verification draft before final distribution."],
                ),
                usage,
                "gemini-3.5-flash-lite",
            )
        return (
            VerifierOutput(passed=True, completeness_score=95, summary="Verified"),
            usage,
            "gemini-3.5-flash-lite",
        )

    monkeypatch.setattr(gemini_service, "_invoke_once", exhaust_after_executor)

    try:
        with TestClient(app) as client:
            authenticate_test_client(client, email="admin@agentos.test")
            create_res = client.post(
                "/api/tasks",
                json={
                    "instruction": "Generate a technical architecture PDF report.",
                    "category": "Report Generation",
                    "execution_mode": "live",
                    "human_approval_required": False,
                },
            )
            assert create_res.status_code == 201
            task_id = create_res.json()["id"]
            failed = _wait_for_task_terminal(client, task_id, timeout=12.0)

            assert failed["status"] == "failed"
            assert failed["can_resume_verification"] is False
            assert len(failed["reports"]) == 0  # Unverified drafts NEVER pollute Verified reports
            assert "budget exhausted" in (failed["error_message"] or "").lower()
            assert "safely retry verification" not in (failed["error_message"] or "").lower()

            draft_arts = failed["draft_preview"]["artifacts"]
            assert len(draft_arts) == 1
            dl_url = draft_arts[0]["download_url"]
            dl_inline = client.get(f"{dl_url}?inline=true")
            assert dl_inline.status_code == 200
            assert dl_inline.headers.get("x-frame-options") == "SAMEORIGIN"
            pdf_text = "\n".join(page.extract_text() or "" for page in PdfReader(BytesIO(dl_inline.content)).pages)
            assert "Unverified Draft (Model Budget Exhausted)" in pdf_text

            # Resume attempt must fail with HTTP 429 because 4/4 calls are exhausted
            resume_blocked = client.post(f"/api/tasks/{task_id}/resume-verification")
            assert resume_blocked.status_code == 429

        # Scenario 2: Remaining budget exists (used < max) when Verifier hits 503 -> Draft PDF preserved & Resume completes
        _setup_isolated_env(tmp_path / "scenario2", monkeypatch, max_calls_per_task=12)
        verifier_fail = {"flag": True}

        async def verifier_503_then_ok(*, schema_cls, **kwargs):
            usage = TokenUsage(prompt_tokens=15, candidates_tokens=15, total_tokens=30)
            if schema_cls is PlannerPlan:
                return (
                    PlannerPlan(
                        category="Report Generation",
                        complexity="simple",
                        objective_summary="Resumable draft PDF",
                        steps=["Plan", "Draft PDF", "Verify"],
                        selected_agents=["planner", "executor", "verifier"],
                        selected_tools=["pdf_report_generator"],
                    ),
                    usage,
                    "gemini-3.5-flash-lite",
                )
            if schema_cls is ExecutorOutput:
                return (
                    ExecutorOutput(
                        title="Resumable Guide Draft",
                        summary="Draft generated before Verifier 503.",
                        sections=[ReportSection(heading="Content", content="Clean draft body.")],
                        recommendations=["Retry verification once Gemini recovers."],
                    ),
                    usage,
                    "gemini-3.5-flash-lite",
                )
            if verifier_fail["flag"]:
                raise GeminiNetworkError("Gemini service temporarily unavailable (503 high demand).")
            return (
                VerifierOutput(passed=True, completeness_score=96, summary="Verified on retry."),
                usage,
                "gemini-3.5-flash-lite",
            )

        monkeypatch.setattr(gemini_service, "_invoke_once", verifier_503_then_ok)
        with TestClient(app) as client2:
            authenticate_test_client(client2, email="admin@agentos.test")
            res2 = client2.post(
                "/api/tasks",
                json={
                    "instruction": "Generate a resumable verification PDF report.",
                    "category": "Report Generation",
                    "execution_mode": "live",
                    "human_approval_required": False,
                },
            )
            assert res2.status_code == 201
            tid2 = res2.json()["id"]
            failed2 = _wait_for_task_terminal(client2, tid2, timeout=12.0)
            assert failed2["status"] == "failed"
            assert failed2["can_resume_verification"] is True
            assert len(failed2["reports"]) == 0
            assert len(failed2["draft_preview"]["artifacts"]) == 1
            draft2_url = failed2["draft_preview"]["artifacts"][0]["download_url"]

            # Authorization & path-traversal check on draft-artifacts download
            with TestClient(app) as intruder_client:
                authenticate_test_client(intruder_client, email="other@other-tenant.test", tenant_id="other-tenant")
                denied = intruder_client.get(draft2_url)
                assert denied.status_code in {403, 404}
            assert client2.get(f"/api/tasks/{tid2}/draft-artifacts/..%2Fsecret/download").status_code in {400, 404}

            verifier_fail["flag"] = False
            res_ok = client2.post(f"/api/tasks/{tid2}/resume-verification")
            assert res_ok.status_code == 200
            completed2 = _wait_for_task_terminal(client2, tid2, timeout=12.0)
            assert completed2["status"] == "completed"
            assert len(completed2["reports"]) == 1
            verified_dl = client2.get(completed2["reports"][0]["download_url"])
            assert verified_dl.status_code == 200
            verified_text = "\n".join(
                page.extract_text() or "" for page in PdfReader(BytesIO(verified_dl.content)).pages
            )
            assert "Verified (96/100)" in verified_text
    finally:
        get_settings.cache_clear()
