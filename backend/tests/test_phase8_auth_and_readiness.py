"""Phase 8 tests: JWT/OIDC auth, RBAC, IDOR & tenant isolation, Redis rate limiting, PDF pagination, and deployment artifacts."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import jwt
import pytest
import yaml
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from pypdf import PdfReader

from config import get_settings
from database.session import configure_database, init_db
from main import app
from services.auth import get_jwt_secret
from services.security import RedisBackedRateLimiter, SlidingWindowRateLimiter, rate_limiter
from tools.chart_generator import ChartGeneratorInput, run_chart_generator
from tools.pdf_generator import PDFReportInput, run_pdf_report_generator

REPO_ROOT = Path(__file__).resolve().parent.parent.parent


@pytest.fixture()
def phase8_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "test_phase8.db"
    upload_dir = tmp_path / "uploads"
    output_dir = tmp_path / "outputs"
    upload_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file.as_posix()}")
    monkeypatch.setenv("UPLOAD_DIR", str(upload_dir))
    monkeypatch.setenv("OUTPUT_DIR", str(output_dir))
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("DEMO_MODE", "true")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("MCP_ENABLED", "false")
    monkeypatch.setenv("AUTH_JWT_SECRET", "phase8-test-ephemeral-signing-secret-32chars-minimum")
    monkeypatch.setenv("AUTH_ALLOW_SELF_REGISTRATION", "true")
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "true")
    monkeypatch.setenv("RATE_LIMIT_REQUESTS_PER_MINUTE", "240")
    monkeypatch.setenv("RATE_LIMIT_WRITE_REQUESTS_PER_MINUTE", "80")
    get_settings.cache_clear()

    configure_database(f"sqlite:///{db_file.as_posix()}")
    init_db()
    rate_limiter.reset()

    try:
        with TestClient(app) as client:
            yield client, upload_dir, output_dir
    finally:
        rate_limiter.reset()
        get_settings.cache_clear()


def test_auth_bootstrap_login_logout_and_revocation(phase8_client) -> None:
    """Verify unauthenticated rejection, initial admin bootstrap, login, logout revocation, and tampered JWT rejection."""
    client, _u, _o = phase8_client

    # Public endpoints work without auth
    assert client.get("/api/health").status_code == 200
    st = client.get("/api/auth/status").json()
    assert st["has_users"] is False

    # Protected endpoints reject unauthenticated callers
    for ep in ("/api/tasks", "/api/uploads", "/api/reports", "/api/approvals", "/api/audit-logs", "/api/settings"):
        assert client.get(ep).status_code == 401

    # First user becomes Admin (zero hardcoded passwords)
    reg_admin = client.post(
        "/api/auth/register",
        json={
            "email": "admin@agentos.test",
            "password": "AdminStrongPassword!2026",
            "display_name": "Workspace Admin",
        },
    )
    assert reg_admin.status_code == 201
    admin_body = reg_admin.json()
    assert admin_body["user"]["role"] == "admin"
    admin_token = admin_body["access_token"]

    # Wrong password rejected
    bad_login = client.post(
        "/api/auth/login",
        json={"email": "admin@agentos.test", "password": "WrongPassword999"},
    )
    assert bad_login.status_code == 401

    # Valid login works and sets cookie + bearer access
    client.cookies.clear()
    ok_login = client.post(
        "/api/auth/login",
        json={"email": "admin@agentos.test", "password": "AdminStrongPassword!2026"},
    )
    assert ok_login.status_code == 200
    fresh_token = ok_login.json()["access_token"]
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {fresh_token}"}).status_code == 200

    # Logout revokes JTI; token cannot be replayed afterward
    out = client.post("/api/auth/logout", headers={"Authorization": f"Bearer {fresh_token}"})
    assert out.status_code == 200
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {fresh_token}"}).status_code == 401

    # Tampered JWT rejected
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {admin_token}tampered"}).status_code == 401


def test_rbac_idor_and_cross_tenant_isolation(phase8_client) -> None:
    """Verify Admin/Operator/Viewer RBAC, IDOR ownership blocking, and strict cross-tenant isolation."""
    client, _u, _o = phase8_client

    # 1. Bootstrap Admin in default tenant
    admin_res = client.post(
        "/api/auth/register",
        json={"email": "admin@default.test", "password": "Password1234!", "display_name": "Admin"},
    )
    assert admin_res.status_code == 201
    admin_hdr = {"Authorization": f"Bearer {admin_res.json()['access_token']}"}
    client.cookies.clear()

    # 2. Register Operator A & Operator B in default tenant, plus Admin C in tenant 'acme'
    op_a = client.post(
        "/api/auth/register",
        json={"email": "opa@default.test", "password": "Password1234!", "display_name": "Op A"},
    ).json()
    client.cookies.clear()
    op_b = client.post(
        "/api/auth/register",
        json={"email": "opb@default.test", "password": "Password1234!", "display_name": "Op B"},
    ).json()
    client.cookies.clear()
    viewer_reg = client.post(
        "/api/auth/register",
        json={"email": "viewer@default.test", "password": "Password1234!", "display_name": "Viewer"},
    ).json()
    client.cookies.clear()
    acme_op = client.post(
        "/api/auth/register",
        json={
            "email": "user@acme.test",
            "password": "Password1234!",
            "display_name": "Acme User",
            "tenant_id": "acme",
        },
    ).json()
    client.cookies.clear()

    # Admin sets viewer_reg role to 'viewer'
    role_upd = client.patch(
        f"/api/auth/users/{viewer_reg['user']['id']}/role",
        headers=admin_hdr,
        json={"role": "viewer"},
    )
    assert role_upd.status_code == 200
    assert role_upd.json()["role"] == "viewer"

    op_a_hdr = {"Authorization": f"Bearer {op_a['access_token']}"}
    op_b_hdr = {"Authorization": f"Bearer {op_b['access_token']}"}
    viewer_hdr = {"Authorization": f"Bearer {viewer_reg['access_token']}"}
    acme_hdr = {"Authorization": f"Bearer {acme_op['access_token']}"}

    # Operator A cannot access Admin-only routes
    assert client.get("/api/auth/users", headers=op_a_hdr).status_code == 403
    assert client.patch("/api/settings/execution_mode", headers=op_a_hdr, json={"value": "demo"}).status_code == 403

    # Viewer can read allowed routes, but is blocked from all write/execution/audit routes
    assert client.get("/api/tasks", headers=viewer_hdr).status_code == 200
    assert client.get("/api/settings", headers=viewer_hdr).status_code == 200
    assert client.post("/api/tasks", headers=viewer_hdr, json={"instruction": "Should fail", "category": "Research"}).status_code == 403
    assert client.post("/api/uploads", headers=viewer_hdr, files={"file": ("v.txt", b"hello", "text/plain")}).status_code == 403
    assert client.post("/api/mcp/discover", headers=viewer_hdr).status_code == 403
    assert client.get("/api/audit-logs", headers=viewer_hdr).status_code == 403

    # Operator A creates upload & task
    upl = client.post("/api/uploads", headers=op_a_hdr, files={"file": ("notes.txt", b"private context", "text/plain")})
    assert upl.status_code == 201
    upl_id = upl.json()["id"]

    task_res = client.post(
        "/api/tasks",
        headers=op_a_hdr,
        json={"instruction": "Summarize private context", "category": "Research", "upload_id": upl_id},
    )
    assert task_res.status_code == 201
    task_id = task_res.json()["id"]

    # Operator B (same tenant) is blocked from Operator A's private upload, task, SSE, and delete (IDOR defense)
    assert client.get(f"/api/tasks/{task_id}", headers=op_b_hdr).status_code == 403
    assert client.get(f"/api/tasks/{task_id}/events", headers=op_b_hdr).status_code == 403
    assert client.post(f"/api/tasks/{task_id}/cancel", headers=op_b_hdr).status_code == 403
    assert client.delete(f"/api/uploads/{upl_id}", headers=op_b_hdr).status_code == 403
    assert (
        client.post(
            "/api/tasks",
            headers=op_b_hdr,
            json={"instruction": "Steal upload", "category": "Research", "upload_id": upl_id},
        ).status_code
        == 403
    )

    # Cross-tenant user (acme) cannot see default tenant task or list it
    assert client.get(f"/api/tasks/{task_id}", headers=acme_hdr).status_code == 403
    assert client.get("/api/tasks", headers=acme_hdr).json()["total"] == 0

    # Admin in same tenant can inspect Operator A's task and update settings
    assert client.get(f"/api/tasks/{task_id}", headers=admin_hdr).status_code == 200
    assert client.patch("/api/settings/human_approval_required", headers=admin_hdr, json={"value": "false"}).status_code == 200


def test_oidc_jwks_verification_and_redis_rate_limiter_fallback(
    phase8_client,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify RS256 OIDC JWT verification via JWKS and Redis sliding-window rate limiter + fallback."""
    client, _u, _o = phase8_client

    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_key = private_key.public_key()
    now = datetime.now(timezone.utc)
    oidc_token = jwt.encode(
        {
            "sub": "oidc-sub-9988",
            "email": "sso.operator@enterprise.example",
            "name": "Enterprise SSO Operator",
            "role": "operator",
            "tenant_id": "enterprise",
            "iss": "https://idp.enterprise.example/",
            "aud": "agentos-api",
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=15)).timestamp()),
        },
        private_key,
        algorithm="RS256",
        headers={"kid": "test-kid-1"},
    )

    monkeypatch.setenv("AUTH_OIDC_ENABLED", "true")
    monkeypatch.setenv("AUTH_OIDC_ISSUER", "https://idp.enterprise.example/")
    monkeypatch.setenv("AUTH_OIDC_CLIENT_ID", "agentos-api")
    monkeypatch.setenv("AUTH_OIDC_AUDIENCE", "agentos-api")
    monkeypatch.setenv("AUTH_OIDC_JWKS_URL", "https://idp.enterprise.example/.well-known/jwks.json")
    get_settings.cache_clear()

    monkeypatch.setattr(
        jwt.PyJWKClient,
        "get_signing_key_from_jwt",
        lambda self, _tok: SimpleNamespace(key=public_key),
    )

    res = client.post("/api/auth/oidc/token", json={"id_token": oidc_token})
    assert res.status_code == 200
    data = res.json()
    assert data["user"]["email"] == "sso.operator@enterprise.example"
    assert data["user"]["role"] == "operator"
    assert data["user"]["tenant_id"] == "enterprise"
    assert data["user"]["auth_provider"] == "oidc"

    # Production mode refuses unset AUTH_JWT_SECRET
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("AUTH_JWT_SECRET", "")
    get_settings.cache_clear()
    with pytest.raises(RuntimeError, match="AUTH_JWT_SECRET"):
        get_jwt_secret()

    # Redis-backed rate limiter: mocked Redis + graceful fallback on Redis failure
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
    get_settings.cache_clear()

    mem = SlidingWindowRateLimiter()
    rl = RedisBackedRateLimiter(mem)

    class FakePipe:
        def __init__(self, count_val: int):
            self.count_val = count_val
        def zremrangebyscore(self, *a, **kw): return self
        def zcard(self, *a, **kw): return self
        def zadd(self, *a, **kw): return self
        def pexpire(self, *a, **kw): return self
        def execute(self): return [0, self.count_val, 1, True]

    class FakeRedis:
        def __init__(self, count_val: int):
            self.count_val = count_val
        def pipeline(self): return FakePipe(self.count_val)
        def zrem(self, *a, **kw): return 1
        def zrange(self, *a, **kw): return [("m", int(datetime.now(timezone.utc).timestamp() * 1000) - 1000)]

    monkeypatch.setattr(rl, "_get_redis", lambda _url: FakeRedis(count_val=5))
    allowed, lim, rem, retry = rl.check("ip:write", limit=5, window_seconds=60.0)
    assert allowed is False and lim == 5 and rem == 0 and retry >= 1

    class FailingRedis:
        def pipeline(self): raise ConnectionError("Redis unreachable")

    monkeypatch.setattr(rl, "_get_redis", lambda _url: FailingRedis())
    allowed_fb, _lim, _rem, _retry = rl.check("ip:write", limit=5, window_seconds=60.0)
    assert allowed_fb is True


def test_pdf_chart_heading_never_orphaned_from_chart_image(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify Phase 8 PDF pagination fix keeps every chart title on the exact same page as its image."""
    output_dir = tmp_path / "outputs"
    output_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("OUTPUT_DIR", str(output_dir))
    get_settings.cache_clear()

    try:
        analysis_data = {
            "ok": True,
            "row_count": 10,
            "column_count": 4,
            "duplicate_rows": 0,
            "business_metrics": {
                "primary_metric": "Revenue",
                "primary_metric_total": 23000.0,
                "primary_metric_average": 2300.0,
                "category_breakdown": [
                    {"group": "AI Software", "sum": 10700.0, "count": 4, "mean": 2675.0},
                    {"group": "Cloud Compute", "sum": 7800.0, "count": 3, "mean": 2600.0},
                    {"group": "Data Tools", "sum": 4500.0, "count": 3, "mean": 1500.0},
                ],
                "top_products": [
                    {"group": "AgentOS Pro", "sum": 6500.0, "count": 2, "mean": 3250.0},
                ],
            },
            "grouped_aggregations": [
                {
                    "group_column": "Category",
                    "metric_column": "Revenue",
                    "rows": [
                        {"group": "AI Software", "count": 4, "sum": 10700.0, "mean": 2675.0},
                        {"group": "Cloud Compute", "count": 3, "sum": 7800.0, "count_pct": 30, "mean": 2600.0},
                    ],
                }
            ],
            "trend_series": {
                "date_column": "Date",
                "metric_column": "Revenue",
                "direction": "downward",
                "points": [
                    {"period": "2026-01", "value": 8400.0},
                    {"period": "2026-02", "value": 7700.0},
                    {"period": "2026-03", "value": 6900.0},
                ],
            },
            "numeric_summaries": [
                {"column": "Revenue", "count": 10, "mean": 2300.0, "min": 900.0, "max": 3500.0, "sum": 23000.0, "outlier_count": 0}
            ],
        }
        charts_out = asyncio.run(
            run_chart_generator(
                ChartGeneratorInput(task_id="AGT-PDF-PAGE", objective="Verify chart pagination", analysis_data=analysis_data)
            )
        )
        assert charts_out.ok is True and len(charts_out.charts) >= 3

        pdf_out = asyncio.run(
            run_pdf_report_generator(
                PDFReportInput(
                    task_id="AGT-PDF-PAGE",
                    title="Pagination Verification Report",
                    objective="Ensure chart headings stay attached to chart images.",
                    category="Data Analysis",
                    summary="Deterministic chart pagination validation.",
                    sections=[{"heading": "Overview", "content": "Checking KeepTogether flowables."}],
                    recommendations=["Keep chart blocks atomic."],
                    analysis_data=analysis_data,
                    charts=[c.model_dump() for c in charts_out.charts],
                    verification_status="Verified (100/100)",
                )
            )
        )
        assert pdf_out.ok is True
        reader = PdfReader(str(output_dir / pdf_out.file_name))
        viz_start_idx = next(
            i for i, p in enumerate(reader.pages) if "Generated Visualizations" in (p.extract_text() or "")
        )
        viz_pages = reader.pages[viz_start_idx:]

        for chart in charts_out.charts:
            matching_pages = [
                page for page in viz_pages if chart.title in (page.extract_text() or "")
            ]
            assert len(matching_pages) == 1, f"Chart title '{chart.title}' not found cleanly in visualizations"
            assert len(matching_pages[0].images) >= 1, (
                f"Chart title '{chart.title}' was orphaned onto a page without its chart image!"
            )
    finally:
        get_settings.cache_clear()


def test_deployment_and_ci_artifacts_valid() -> None:
    """Validate Dockerfiles, docker-compose.yml, Nginx config, CI workflow, and env templates contain no secrets."""
    compose = yaml.safe_load((REPO_ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    assert {"redis", "backend", "frontend"}.issubset(set(compose["services"].keys()))
    assert "healthcheck" in compose["services"]["backend"]
    assert "healthcheck" in compose["services"]["frontend"]
    assert "healthcheck" in compose["services"]["redis"]

    ci = yaml.safe_load((REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))
    assert {"backend-tests", "frontend-checks", "docker-build-validation"}.issubset(set(ci["jobs"].keys()))

    for rel in (
        "backend/Dockerfile",
        "frontend/Dockerfile",
        "frontend/nginx.conf",
        "deploy/nginx-https.conf",
        ".env.example",
        ".env.production.example",
        "README.md",
        "docs/SECURITY.md",
    ):
        p = REPO_ROOT / rel
        assert p.exists(), f"Missing artifact: {rel}"
        content = p.read_text(encoding="utf-8")
        assert "AIzaSy" not in content
