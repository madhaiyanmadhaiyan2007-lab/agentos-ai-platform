"""Phase 3 integration tests for SQLite persistence, demo execution, SSE, uploads, and reports."""

import time
from pathlib import Path

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from config import get_settings
from database.session import configure_database, init_db
from main import app
from services.demo_executor import demo_executor
from services.storage import resolve_safe_path
from tests.auth_helper import authenticate_test_client


@pytest.fixture()
def isolated_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Provide a TestClient backed by an isolated temporary SQLite database and storage dirs."""
    db_file = tmp_path / "test_agentos.db"
    upload_dir = tmp_path / "uploads"
    output_dir = tmp_path / "outputs"

    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file.as_posix()}")
    monkeypatch.setenv("UPLOAD_DIR", str(upload_dir))
    monkeypatch.setenv("OUTPUT_DIR", str(output_dir))
    monkeypatch.setenv("MAX_UPLOAD_SIZE_MB", "1")
    monkeypatch.setenv("DEMO_MODE", "true")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("GEMINI_FALLBACK_MODEL", "")
    monkeypatch.setenv("MCP_ENABLED", "false")
    get_settings.cache_clear()

    configure_database(f"sqlite:///{db_file.as_posix()}")
    init_db()

    original_delay = demo_executor.step_delay_seconds
    demo_executor.step_delay_seconds = 0.03

    try:
        with TestClient(app) as client:
            authenticate_test_client(client)
            yield client
    finally:
        demo_executor.step_delay_seconds = original_delay
        get_settings.cache_clear()


def _wait_for_terminal(client: TestClient, task_id: str, timeout: float = 4.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        res = client.get(f"/api/tasks/{task_id}")
        assert res.status_code == 200
        data = res.json()
        if data["status"] in {"completed", "failed", "cancelled"}:
            return data
        time.sleep(0.05)
    raise AssertionError(f"Task {task_id} did not finish within {timeout}s")


def test_health_and_agents_catalog(isolated_client: TestClient) -> None:
    health_res = isolated_client.get("/api/health")
    assert health_res.status_code == 200
    health = health_res.json()
    assert health["status"] == "ok"
    assert health["database"] == "ok"
    assert health["mode"] == "demo"
    assert health["gemini_configured"] is False

    agents_res = isolated_client.get("/api/agents")
    assert agents_res.status_code == 200
    agents_payload = agents_res.json()
    assert agents_payload["execution_mode"] == "demo"
    assert len(agents_payload["agents"]) == 5
    assert all(a["implementation_status"] == "demo_simulation" for a in agents_payload["agents"])
    assert all(a["live_ai_enabled"] is False for a in agents_payload["agents"])


def test_task_lifecycle_persistence_and_report_download(isolated_client: TestClient) -> None:
    # Invalid short instruction rejected
    bad_res = isolated_client.post("/api/tasks", json={"instruction": "hi", "category": "Research"})
    assert bad_res.status_code == 422

    # Valid task creation
    create_res = isolated_client.post(
        "/api/tasks",
        json={"instruction": "Summarize recent multi-agent orchestration benchmarks", "category": "Research"},
    )
    assert create_res.status_code == 201
    created = create_res.json()
    task_id = created["id"]
    assert task_id.startswith("DEMO-")
    assert created["execution_mode"] == "demo"
    assert len(created["agent_executions"]) == 5

    finished = _wait_for_terminal(isolated_client, task_id)
    assert finished["status"] == "completed"
    assert finished["progress"] == 100
    assert finished["duration_seconds"] is not None
    assert all(a["status"] == "completed" for a in finished["agent_executions"])
    assert len(finished["logs"]) >= 6
    assert len(finished["reports"]) == 1

    report_id = finished["reports"][0]["id"]
    reports_res = isolated_client.get("/api/reports")
    assert reports_res.status_code == 200
    assert reports_res.json()["total"] == 1

    dl_res = isolated_client.get(f"/api/reports/{report_id}/download")
    assert dl_res.status_code == 200
    assert "Demo Execution Engine" in dl_res.text

    # Execution history & search filter
    history_res = isolated_client.get("/api/tasks?status=completed&search=benchmarks")
    assert history_res.status_code == 200
    assert history_res.json()["total"] == 1


def test_task_cancellation_and_failure_simulation(isolated_client: TestClient) -> None:
    # Slow down delay briefly so cancellation reliably hits while running
    demo_executor.step_delay_seconds = 0.25
    res = isolated_client.post(
        "/api/tasks",
        json={"instruction": "Long running task to cancel", "category": "Project Planning"},
    )
    assert res.status_code == 201
    task_id = res.json()["id"]

    cancel_res = isolated_client.post(f"/api/tasks/{task_id}/cancel")
    assert cancel_res.status_code == 200
    assert cancel_res.json()["status"] == "cancelled"

    final_state = _wait_for_terminal(isolated_client, task_id)
    assert final_state["status"] == "cancelled"

    # Cancelling again returns 409 Conflict
    conflict_res = isolated_client.post(f"/api/tasks/{task_id}/cancel")
    assert conflict_res.status_code == 409

    # Failure simulation
    demo_executor.step_delay_seconds = 0.02
    fail_res = isolated_client.post(
        "/api/tasks",
        json={
            "instruction": "Test deterministic failure state",
            "category": "Data Analysis",
            "simulate_failure": True,
        },
    )
    assert fail_res.status_code == 201
    failed = _wait_for_terminal(isolated_client, fail_res.json()["id"])
    assert failed["status"] == "failed"
    assert failed["error_message"] is not None


def test_sse_stream_emits_snapshot_and_terminal_event(isolated_client: TestClient) -> None:
    create_res = isolated_client.post(
        "/api/tasks",
        json={"instruction": "Stream SSE events for verification", "category": "Report Generation"},
    )
    assert create_res.status_code == 201
    task_id = create_res.json()["id"]

    deadline = time.time() + 5.0
    with isolated_client.stream("GET", f"/api/tasks/{task_id}/events", timeout=5.0) as stream_res:
        assert stream_res.status_code == 200
        assert "text/event-stream" in stream_res.headers["content-type"]
        body_chunks = []
        for line in stream_res.iter_lines():
            if time.time() > deadline:
                raise AssertionError("SSE stream timed out before terminal event")
            if line:
                body_chunks.append(line)
            if "event: completed" in line:
                break
        joined = "\n".join(body_chunks)
        assert "event: snapshot" in joined
        assert "event: completed" in joined


def test_analytics_calculations_separate_demo_and_live(isolated_client: TestClient) -> None:
    # Empty state initially
    empty = isolated_client.get("/api/analytics").json()
    assert empty["total_tasks"] == 0
    assert empty["avg_execution_seconds"] is None
    assert empty["success_rate"] is None

    # Create 1 success and 1 simulated failure
    t1 = isolated_client.post("/api/tasks", json={"instruction": "Analytics pass task", "category": "Research"}).json()["id"]
    _wait_for_terminal(isolated_client, t1)

    t2 = isolated_client.post(
        "/api/tasks",
        json={"instruction": "Analytics fail task", "category": "Data Analysis", "simulate_failure": True},
    ).json()["id"]
    _wait_for_terminal(isolated_client, t2)

    stats = isolated_client.get("/api/analytics").json()
    assert stats["total_tasks"] == 2
    assert stats["demo_tasks"] == 2
    assert stats["live_tasks"] == 0
    assert stats["completed_tasks"] == 1
    assert stats["failed_tasks"] == 1
    assert stats["success_rate"] == 50.0
    assert stats["avg_execution_seconds"] is not None


def test_upload_validation_and_path_traversal_protection(isolated_client: TestClient, tmp_path: Path) -> None:
    # Reject disallowed extension
    bad_ext = isolated_client.post(
        "/api/uploads",
        files={"file": ("malware.exe", b"MZ...", "application/octet-stream")},
    )
    assert bad_ext.status_code == 400

    # Reject empty file
    empty_file = isolated_client.post(
        "/api/uploads",
        files={"file": ("empty.csv", b"", "text/csv")},
    )
    assert empty_file.status_code == 400

    # Reject oversized file (> 1 MB configured in fixture)
    big_file = isolated_client.post(
        "/api/uploads",
        files={"file": ("huge.csv", b"a" * (1024 * 1024 + 50), "text/csv")},
    )
    assert big_file.status_code == 413

    # Valid CSV with traversal characters in filename gets sanitized safely
    good_res = isolated_client.post(
        "/api/uploads",
        files={"file": ("../../sales_q4.csv", b"region,revenue\nUS,1200\nEU,950\n", "text/csv")},
    )
    assert good_res.status_code == 201
    uploaded = good_res.json()
    assert uploaded["original_filename"] == "sales_q4.csv"
    assert len(uploaded["preview_lines"]) == 3

    # Attach upload to task
    task_res = isolated_client.post(
        "/api/tasks",
        json={
            "instruction": "Analyze uploaded sales CSV",
            "category": "Data Analysis",
            "upload_id": uploaded["id"],
        },
    )
    assert task_res.status_code == 201
    assert task_res.json()["attached_file_name"] == "sales_q4.csv"
    _wait_for_terminal(isolated_client, task_res.json()["id"])

    # Direct path traversal check
    with pytest.raises(HTTPException):
        resolve_safe_path(tmp_path, "../secret.txt")
