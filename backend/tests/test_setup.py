"""Phase 1 smoke tests verifying FastAPI bootstrap and configuration."""

from fastapi.testclient import TestClient

from main import app

client = TestClient(app)


def test_root_endpoint() -> None:
    response = client.get("/")
    assert response.status_code == 200
    payload = response.json()
    assert payload["name"] == "AgentOS"
    assert payload["health"] == "/api/health"


def test_health_endpoint() -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["mode"] in {"demo", "live"}
    assert "gemini_api_key" not in payload
