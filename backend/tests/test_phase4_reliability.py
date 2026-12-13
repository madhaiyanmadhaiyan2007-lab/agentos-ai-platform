"""Phase 4 reliability tests: mocked 503/429 retries, Retry-After, timeout, checkpoints, and verification resume."""

import asyncio
import time
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient
from google.genai import errors as genai_errors

from config import get_settings
from database.session import configure_database, init_db
from main import app
from services.gemini_client import (
    GeminiClientService,
    GeminiNetworkError,
    TokenUsage,
    deadline_var,
    parse_retry_after_seconds,
    retry_hook_var,
)
from tests.auth_helper import authenticate_test_client
from workflows.state import ExecutorOutput, PlannerPlan, ReportSection, ResearchOutput, VerifierOutput


def _make_api_error(code: int, message: str, retry_after: str | None = None) -> genai_errors.APIError:
    headers = {"retry-after": retry_after} if retry_after else {}
    fake_resp = httpx.Response(status_code=code, headers=headers)
    return genai_errors.APIError(
        code,
        {"error": {"code": code, "message": message, "status": "UNAVAILABLE"}},
        fake_resp,
    )


@pytest.fixture()
def reliability_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "test_reliability.db"
    upload_dir = tmp_path / "uploads"
    output_dir = tmp_path / "outputs"

    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file.as_posix()}")
    monkeypatch.setenv("UPLOAD_DIR", str(upload_dir))
    monkeypatch.setenv("OUTPUT_DIR", str(output_dir))
    monkeypatch.setenv("DEMO_MODE", "false")
    monkeypatch.setenv("GEMINI_API_KEY", "test-fake-key-value-999")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    monkeypatch.setenv("GEMINI_FALLBACK_MODEL", "")
    monkeypatch.setenv("GEMINI_MAX_ATTEMPTS", "3")
    monkeypatch.setenv("WORKFLOW_TIMEOUT_SECONDS", "60")
    monkeypatch.setenv("MCP_ENABLED", "false")
    get_settings.cache_clear()

    configure_database(f"sqlite:///{db_file.as_posix()}")
    init_db()

    try:
        with TestClient(app) as client:
            authenticate_test_client(client)
            yield client
    finally:
        get_settings.cache_clear()


def _wait_for_status(client: TestClient, task_id: str, targets: set[str], timeout: float = 5.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        res = client.get(f"/api/tasks/{task_id}")
        assert res.status_code == 200
        data = res.json()
        if data["status"] in targets:
            return data
        time.sleep(0.05)
    raise AssertionError(f"Task {task_id} did not reach {targets} within {timeout}s")


def test_parse_retry_after_header() -> None:
    assert parse_retry_after_seconds({"retry-after": "2.5"}) == 2.5
    assert parse_retry_after_seconds({"Retry-After": "999"}) == 20.0
    assert parse_retry_after_seconds({}) is None


def test_bounded_503_retries_with_retry_after_and_recovery(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Mock two 503 UNAVAILABLE errors with Retry-After, then succeed on attempt 3."""
    monkeypatch.setenv("GEMINI_API_KEY", "test-fake-key-abc")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    monkeypatch.setenv("GEMINI_FALLBACK_MODEL", "")
    monkeypatch.setenv("GEMINI_MAX_ATTEMPTS", "3")
    get_settings.cache_clear()

    sleep_calls: list[float] = []
    retry_events: list[dict] = []
    attempts_seen: list[str] = []

    async def fast_sleep(delay: float) -> None:
        sleep_calls.append(delay)

    async def capture_hook(payload: dict) -> None:
        retry_events.append(payload)

    monkeypatch.setattr("services.gemini_client.asyncio.sleep", fast_sleep)

    svc = GeminiClientService()

    class FakeModels:
        def generate_content(self, *, model, contents, config):
            attempts_seen.append(model)
            if len(attempts_seen) < 3:
                raise _make_api_error(503, "Model experiencing high demand", retry_after="0.75")
            return SimpleNamespace(
                text='{"passed": true, "completeness_score": 95, "summary": "Verified after retry"}',
                parsed=VerifierOutput(passed=True, completeness_score=95, summary="Verified after retry"),
                usage_metadata=SimpleNamespace(prompt_token_count=12, candidates_token_count=10, total_token_count=22),
            )

    monkeypatch.setattr(
        svc,
        "_build_client",
        lambda: (
            SimpleNamespace(models=FakeModels()),
            "gemini-3.5-flash-lite",
            "",
            "test-fake-key-abc",
            30,
            3,
        ),
    )

    tok = retry_hook_var.set(capture_hook)
    try:
        parsed, usage, used_model = asyncio.run(
            svc.generate_structured(
                system_instruction="Verify",
                user_prompt="Check",
                schema_cls=VerifierOutput,
            )
        )
    finally:
        retry_hook_var.reset(tok)
        get_settings.cache_clear()

    assert len(attempts_seen) == 3
    assert sleep_calls == [0.75, 0.75]
    assert parsed.passed is True
    assert usage.total_tokens == 22
    assert used_model == "gemini-3.5-flash-lite"
    assert [e["event"] for e in retry_events] == ["retrying", "retrying", "recovered"]


def test_503_exhaustion_uses_optional_verified_fallback_or_fails_honestly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify max 3 primary attempts, optional fallback attempt, and honest failure if all fail."""
    async def fast_sleep(_delay: float) -> None:
        return None

    monkeypatch.setattr("services.gemini_client.asyncio.sleep", fast_sleep)
    svc = GeminiClientService()

    # Case A: Fallback model succeeds after 3 primary 503s
    models_called: list[str] = []

    class FallbackSuccessModels:
        def generate_content(self, *, model, contents, config):
            models_called.append(model)
            if model == "gemini-3.5-flash-lite":
                raise _make_api_error(503, "High demand")
            return SimpleNamespace(
                text="{}",
                parsed=VerifierOutput(passed=True, completeness_score=91, summary="Fallback verified"),
                usage_metadata=SimpleNamespace(prompt_token_count=10, candidates_token_count=8, total_token_count=18),
            )

    monkeypatch.setattr(
        svc,
        "_build_client",
        lambda: (
            SimpleNamespace(models=FallbackSuccessModels()),
            "gemini-3.5-flash-lite",
            "gemini-3.1-flash-lite",
            "secret",
            30,
            3,
        ),
    )
    parsed, _usage, used_model = asyncio.run(
        svc.generate_structured(system_instruction="s", user_prompt="u", schema_cls=VerifierOutput)
    )
    assert models_called == [
        "gemini-3.5-flash-lite",
        "gemini-3.5-flash-lite",
        "gemini-3.5-flash-lite",
        "gemini-3.1-flash-lite",
    ]
    assert used_model == "gemini-3.1-flash-lite"
    assert parsed.passed is True

    # Case B: No fallback and exhausted deadline -> raises GeminiNetworkError cleanly
    d_tok = deadline_var.set(time.monotonic() - 1.0)
    try:
        with pytest.raises(GeminiNetworkError, match="timeout"):
            asyncio.run(
                svc.generate_structured(system_instruction="s", user_prompt="u", schema_cls=VerifierOutput)
            )
    finally:
        deadline_var.reset(d_tok)


def test_verifier_503_preserves_outputs_and_resumes_verification(
    reliability_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When Verifier fails with 503, preserve Planner/Research/Executor outputs and resume safely."""
    verifier_should_fail = {"flag": True}
    agent_calls: list[str] = []

    async def fake_generate_structured(*, schema_cls, **kwargs):
        agent_calls.append(schema_cls.__name__)
        usage = TokenUsage(prompt_tokens=25, candidates_tokens=15, total_tokens=40)
        if schema_cls is PlannerPlan:
            return (
                PlannerPlan(
                    category="Research",
                    complexity="complex",
                    objective_summary="Preserve checkpoint test",
                    steps=["Plan", "Research", "Draft", "Verify"],
                    selected_agents=["planner", "research", "executor", "verifier"],
                ),
                usage,
                "gemini-3.5-flash-lite",
            )
        if schema_cls is ResearchOutput:
            return (
                ResearchOutput(
                    supplied_context_facts=["Fact 1"],
                    model_knowledge_notes=["Background 1"],
                    key_themes=["Resilience"],
                ),
                usage,
                "gemini-3.5-flash-lite",
            )
        if schema_cls is ExecutorOutput:
            return (
                ExecutorOutput(
                    title="Resilient Architecture Brief",
                    summary="Preserved executor draft awaiting verification.",
                    sections=[ReportSection(heading="Checkpoint", content="State preserved cleanly.")],
                    recommendations=["Use bounded retries"],
                ),
                usage,
                "gemini-3.5-flash-lite",
            )
        if verifier_should_fail["flag"]:
            raise GeminiNetworkError("Gemini service temporarily unavailable (503 high demand).")
        return (
            VerifierOutput(
                passed=True,
                completeness_score=97,
                verification_limitations=["Mocked resume verification"],
                summary="Verification passed on resume.",
            ),
            usage,
            "gemini-3.5-flash-lite",
        )

    monkeypatch.setattr("services.gemini_client.gemini_service.generate_structured", fake_generate_structured)

    # 1. Start task; Planner, Research, Executor succeed, Verifier fails with 503
    create_res = reliability_client.post(
        "/api/tasks",
        json={
            "instruction": "Evaluate resilient multi-agent checkpointing",
            "category": "Research",
            "human_approval_required": False,
        },
    )
    assert create_res.status_code == 201
    task_id = create_res.json()["id"]

    failed = _wait_for_status(reliability_client, task_id, {"failed"})
    assert failed["can_resume_verification"] is True
    assert failed["draft_preview"]["title"] == "Resilient Architecture Brief"
    assert failed["verification_result"]["passed"] is False
    assert failed["verification_result"]["status"] == "unverified"
    assert len(failed["reports"]) == 0  # NEVER creates verified report when unverified
    assert "preserved" in (failed["error_message"] or "").lower()

    agent_map = {a["agent_id"]: a["status"] for a in failed["agent_executions"]}
    assert agent_map["planner"] == "completed"
    assert agent_map["research"] == "completed"
    assert agent_map["executor"] == "completed"
    assert agent_map["verifier"] == "failed"

    # 2. Allow Verifier to recover and resume verification ONLY
    verifier_should_fail["flag"] = False
    calls_before_resume = len(agent_calls)

    resume_res = reliability_client.post(f"/api/tasks/{task_id}/resume-verification")
    assert resume_res.status_code == 200

    completed = _wait_for_status(reliability_client, task_id, {"completed"})
    # Verify ONLY VerifierOutput was called on resume (no Planner/Research/Executor restart!)
    assert agent_calls[calls_before_resume:] == ["VerifierOutput"]
    assert completed["status"] == "completed"
    assert completed["progress"] == 100
    assert completed["can_resume_verification"] is False
    assert completed["verification_result"]["passed"] is True
    assert len(completed["reports"]) == 1
    assert completed["reports"][0]["title"] == "Resilient Architecture Brief"
