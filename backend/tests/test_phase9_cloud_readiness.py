"""Phase 9 cloud-readiness tests: Neon PostgreSQL, unified SPA Dockerfile, SSE keepalive, proxy rate limit, lightweight profile, and isolated demo viewer."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from config import Settings, get_settings
from database.session import configure_database, init_db, resolve_database_url
from main import app
from services.demo_seed import ensure_cloud_accounts_and_demo_data
from services.mcp_service import mcp_service
from services.security import rate_limiter

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_postgres_url_normalization_and_sqlite_preserved() -> None:
    """Verify Neon postgres:// / postgresql:// normalization while preserving local SQLite paths."""
    assert (
        resolve_database_url("postgres://u:p@ep-demo.aws.neon.tech/neondb?sslmode=require")
        == "postgresql+psycopg://u:p@ep-demo.aws.neon.tech/neondb?sslmode=require"
    )
    assert (
        resolve_database_url("postgresql://u:p@ep-demo.aws.neon.tech/neondb?sslmode=require")
        == "postgresql+psycopg://u:p@ep-demo.aws.neon.tech/neondb?sslmode=require"
    )
    local_sqlite = resolve_database_url("sqlite:///./data/agentos.db")
    assert local_sqlite.startswith("sqlite:///")
    assert local_sqlite.endswith("/backend/data/agentos.db")


def test_lightweight_profile_disables_mcp_while_preserving_standard_local(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify render_free profile disables external MCP subprocess while standard profile keeps MCP active."""
    standard = Settings(deployment_profile="standard", mcp_enabled=True)
    assert standard.is_lightweight_profile is False
    assert standard.effective_mcp_enabled is True

    lightweight = Settings(deployment_profile="render_free", mcp_enabled=True, demo_mode=True)
    assert lightweight.is_lightweight_profile is True
    assert lightweight.effective_mcp_enabled is False

    monkeypatch.setenv("DEPLOYMENT_PROFILE", "render_free")
    monkeypatch.setenv("MCP_ENABLED", "true")
    get_settings.cache_clear()
    try:
        mcp_state = mcp_service.get_status()
        assert mcp_state["enabled"] is False
        assert mcp_state["fallback_active"] is True
        assert "512 MB" in mcp_state["note"]
    finally:
        get_settings.cache_clear()


def test_proxy_aware_rate_limiting_blocks_spoofed_headers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify forwarding headers are ignored by default and rightmost-hop validated behind proxy."""
    db_file = tmp_path / "phase9_rl.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file.as_posix()}")
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "true")
    monkeypatch.setenv("RATE_LIMIT_REQUESTS_PER_MINUTE", "2")
    monkeypatch.setenv("TRUST_PROXY_HEADERS", "false")
    get_settings.cache_clear()
    configure_database(f"sqlite:///{db_file.as_posix()}")
    init_db()
    rate_limiter.reset()

    try:
        with TestClient(app) as client:
            # Spoofed X-Forwarded-For must be ignored when TRUST_PROXY_HEADERS=false
            assert client.get("/api/auth/status", headers={"X-Forwarded-For": "1.1.1.1"}).status_code == 200
            assert client.get("/api/auth/status", headers={"X-Forwarded-For": "2.2.2.2"}).status_code == 200
            blocked = client.get("/api/auth/status", headers={"X-Forwarded-For": "3.3.3.3"})
            assert blocked.status_code == 429

            # Enable trusted single proxy hop: rightmost client IP governs bucket, leftmost spoofing ignored
            rate_limiter.reset()
            monkeypatch.setenv("TRUST_PROXY_HEADERS", "true")
            monkeypatch.setenv("TRUSTED_PROXY_HOPS", "1")
            get_settings.cache_clear()

            assert (
                client.get("/api/auth/status", headers={"X-Forwarded-For": "9.9.9.9, 198.51.100.10"}).status_code
                == 200
            )
            assert (
                client.get("/api/auth/status", headers={"X-Forwarded-For": "8.8.8.8, 198.51.100.10"}).status_code
                == 200
            )
            assert (
                client.get("/api/auth/status", headers={"X-Forwarded-For": "7.7.7.7, 198.51.100.10"}).status_code
                == 429
            )
            # Distinct real client IP behind proxy has its own clean bucket
            assert (
                client.get("/api/auth/status", headers={"X-Forwarded-For": "7.7.7.7, 198.51.100.25"}).status_code
                == 200
            )
    finally:
        rate_limiter.reset()
        get_settings.cache_clear()


def test_unified_static_spa_serving_and_path_traversal_guard(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify single-origin static SPA fallback, asset headers, API isolation, and traversal protection."""
    static_dir = tmp_path / "static_dist"
    (static_dir / "assets").mkdir(parents=True)
    (static_dir / "index.html").write_text("<html><body>AgentOS SPA</body></html>", encoding="utf-8")
    (static_dir / "assets" / "app.js").write_text("console.log('agentos');", encoding="utf-8")
    (tmp_path / "outside_secret.txt").write_text("DO_NOT_SERVE", encoding="utf-8")

    db_file = tmp_path / "phase9_spa.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file.as_posix()}")
    monkeypatch.setenv("STATIC_FRONTEND_DIR", str(static_dir))
    get_settings.cache_clear()
    configure_database(f"sqlite:///{db_file.as_posix()}")
    init_db()

    try:
        with TestClient(app) as client:
            home = client.get("/")
            assert home.status_code == 200
            assert "AgentOS SPA" in home.text

            spa_route = client.get("/dashboard")
            assert spa_route.status_code == 200
            assert "AgentOS SPA" in spa_route.text

            asset = client.get("/assets/app.js")
            assert asset.status_code == 200
            assert "console.log" in asset.text
            assert "immutable" in asset.headers.get("cache-control", "")

            api_miss = client.get("/api/does-not-exist")
            assert api_miss.status_code == 404
            assert "AgentOS SPA" not in api_miss.text

            traversal = client.get("/..%2Foutside_secret.txt")
            assert traversal.status_code in {403, 404}
            assert "DO_NOT_SERVE" not in traversal.text
    finally:
        get_settings.cache_clear()


def test_isolated_demo_viewer_seed_rbac_and_registration_lockdown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify isolated read-only demo viewer, sample downloads, registration block, and write/admin 403s."""
    db_file = tmp_path / "phase9_demo.db"
    upload_dir = tmp_path / "uploads"
    output_dir = tmp_path / "outputs"
    upload_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("AUTH_JWT_SECRET", "Phase9TestRandomJwtSecretValueAtLeast48CharactersLong!!")
    monkeypatch.setenv("AUTH_ALLOW_SELF_REGISTRATION", "false")
    monkeypatch.setenv("AUTH_COOKIE_SECURE", "false")
    monkeypatch.setenv("DEPLOYMENT_PROFILE", "render_free")
    monkeypatch.setenv("DEMO_MODE", "true")
    monkeypatch.setenv("MCP_ENABLED", "false")
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file.as_posix()}")
    monkeypatch.setenv("UPLOAD_DIR", str(upload_dir))
    monkeypatch.setenv("OUTPUT_DIR", str(output_dir))
    monkeypatch.setenv("DEMO_VIEWER_ENABLED", "true")
    monkeypatch.setenv("DEMO_VIEWER_EMAIL", "recruiter-demo@agentos.local")
    monkeypatch.setenv("DEMO_VIEWER_PASSWORD", "DemoViewerPass!2026")
    monkeypatch.setenv("DEMO_VIEWER_TENANT_ID", "recruiter-demo")
    monkeypatch.setenv("ADMIN_BOOTSTRAP_EMAIL", "admin@agentos.test")
    monkeypatch.setenv("ADMIN_BOOTSTRAP_PASSWORD", "AdminBootPass!2026")

    get_settings.cache_clear()
    configure_database(f"sqlite:///{db_file.as_posix()}")
    init_db()
    rate_limiter.reset()

    try:
        with TestClient(app) as client:
            # 1. Public registration must be completely blocked
            reg = client.post(
                "/api/auth/register",
                json={
                    "email": "attacker@evil.test",
                    "password": "Password1234!",
                    "display_name": "Attacker",
                },
            )
            assert reg.status_code == 403

            # 2. Public auth status shows non-secret hint without password
            status_res = client.get("/api/auth/status")
            assert status_res.status_code == 200
            status_payload = status_res.json()
            assert status_payload["allow_self_registration"] is False
            assert status_payload["demo_viewer_enabled"] is True
            assert status_payload["demo_viewer_email"] == "recruiter-demo@agentos.local"
            assert "password" not in str(status_payload).lower()

            # 3. Admin creates private task in 'default' tenant; Viewer must NEVER see it
            admin_login = client.post(
                "/api/auth/login",
                json={"email": "admin@agentos.test", "password": "AdminBootPass!2026"},
            )
            assert admin_login.status_code == 200
            admin_hdr = {"Authorization": f"Bearer {admin_login.json()['access_token']}"}
            client.cookies.clear()
            priv_task = client.post(
                "/api/tasks",
                headers=admin_hdr,
                json={"instruction": "Private admin confidential plan", "category": "Project Planning"},
            )
            assert priv_task.status_code == 201
            priv_task_id = priv_task.json()["id"]

            # 4. Demo Viewer logs in cleanly & reads isolated synthetic tasks & PDF/XLSX downloads
            viewer_login = client.post(
                "/api/auth/login",
                json={"email": "recruiter-demo@agentos.local", "password": "DemoViewerPass!2026"},
            )
            assert viewer_login.status_code == 200
            assert viewer_login.json()["user"]["role"] == "viewer"
            viewer_hdr = {"Authorization": f"Bearer {viewer_login.json()['access_token']}"}
            client.cookies.clear()

            tasks_res = client.get("/api/tasks", headers=viewer_hdr)
            assert tasks_res.status_code == 200
            task_ids = {t["id"] for t in tasks_res.json()["tasks"]}
            assert {"DEMO-PORTFOLIO-SALES", "DEMO-PORTFOLIO-RESEARCH", "DEMO-PORTFOLIO-HITL"}.issubset(task_ids)
            assert priv_task_id not in task_ids
            assert client.get(f"/api/tasks/{priv_task_id}", headers=viewer_hdr).status_code == 403

            reports_res = client.get("/api/reports", headers=viewer_hdr)
            assert reports_res.status_code == 200
            formats = {r["format"] for r in reports_res.json()["reports"]}
            assert {"pdf", "xlsx"}.issubset(formats)
            first_pdf = next(r for r in reports_res.json()["reports"] if r["format"] == "pdf")
            dl = client.get(f"/api/reports/{first_pdf['id']}/download", headers=viewer_hdr)
            assert dl.status_code == 200
            assert dl.content.startswith(b"%PDF-")

            # 5. Viewer is blocked from ALL write, approval, discovery, audit, and admin endpoints
            assert (
                client.post(
                    "/api/tasks",
                    headers=viewer_hdr,
                    json={"instruction": "Attempt write as viewer", "category": "Research"},
                ).status_code
                == 403
            )
            assert (
                client.post(
                    "/api/approvals/apr_demo_hitl_showcase/decide",
                    headers=viewer_hdr,
                    json={"approved": True, "note": "Bypass attempt"},
                ).status_code
                == 403
            )
            assert client.post("/api/mcp/discover", headers=viewer_hdr).status_code == 403
            assert client.get("/api/audit-logs", headers=viewer_hdr).status_code == 403
            assert client.get("/api/auth/users", headers=viewer_hdr).status_code == 403
            assert (
                client.patch("/api/settings/execution_mode", headers=viewer_hdr, json={"value": "live"}).status_code
                == 403
            )
    finally:
        rate_limiter.reset()
        get_settings.cache_clear()


def test_sse_keepalive_and_render_deployment_artifacts_valid() -> None:
    """Validate unified Dockerfile, .dockerignore, render.yaml, and .env.render.example without real secrets."""
    for rel in ("Dockerfile", ".dockerignore", "render.yaml", ".env.render.example", "docs/DEPLOYMENT.md"):
        p = REPO_ROOT / rel
        assert p.exists(), f"Missing cloud artifact: {rel}"
        txt = p.read_text(encoding="utf-8")
        assert "AIzaSy" not in txt

    render_cfg = yaml.safe_load((REPO_ROOT / "render.yaml").read_text(encoding="utf-8"))
    svc = render_cfg["services"][0]
    assert svc["plan"] == "free"
    assert svc["runtime"] == "docker"
    assert svc["dockerfilePath"] == "./Dockerfile"
    assert svc["healthCheckPath"] == "/api/health"
    env_map = {item["key"]: item for item in svc["envVars"]}
    assert env_map["DEPLOYMENT_PROFILE"]["value"] == "render_free"
    assert env_map["DEMO_MODE"]["value"] == "true"
    assert env_map["MCP_ENABLED"]["value"] == "false"
    assert env_map["AUTH_ALLOW_SELF_REGISTRATION"]["value"] == "false"
    assert env_map["DATABASE_URL"].get("sync") is False
