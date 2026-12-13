"""Shared authentication bootstrap helper for isolated Phase 3-7 test clients."""

from __future__ import annotations

from fastapi.testclient import TestClient


def authenticate_test_client(
    client: TestClient,
    *,
    email: str = "operator@agentos.test",
    password: str = "AgentOS-Test-Pass-2026!",
    display_name: str = "Test Operator",
    tenant_id: str = "default",
) -> dict:
    """Register or sign in a test user in an isolated test DB and attach Bearer token to client."""
    reg = client.post(
        "/api/auth/register",
        json={
            "email": email,
            "password": password,
            "display_name": display_name,
            "tenant_id": tenant_id,
        },
    )
    if reg.status_code == 201:
        data = reg.json()
    else:
        login = client.post("/api/auth/login", json={"email": email, "password": password})
        assert login.status_code == 200, f"Test login failed: {login.text}"
        data = login.json()

    client.headers["Authorization"] = f"Bearer {data['access_token']}"
    return data
