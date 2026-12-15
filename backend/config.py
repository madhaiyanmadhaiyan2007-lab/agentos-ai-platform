"""Application configuration loaded safely from environment variables."""

from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Centralized backend settings for AgentOS."""

    app_name: str = "AgentOS"
    app_env: str = "development"
    app_host: str = "127.0.0.1"
    app_port: int = 8000
    log_level: str = "INFO"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Execution & AI configuration
    demo_mode: bool = True
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_fallback_model: str = ""

    # Web search configuration
    search_provider: str = "duckduckgo"
    search_fallback_enabled: bool = True
    tavily_api_key: str = ""
    serper_api_key: str = ""
    search_timeout_seconds: int = 12
    max_search_results: int = 8

    # Storage & Database
    database_url: str = "sqlite:///./data/agentos.db"
    upload_dir: str = "./uploads"
    output_dir: str = "./outputs"
    max_upload_size_mb: int = 10
    allowed_upload_extensions: str = ".csv,.txt,.md,.json"

    # Safety & Orchestration
    live_ai_admin_only: bool = True
    max_live_tasks_per_day: int = 15
    max_workflow_retries: int = 2
    max_model_calls_per_task: int = 10
    gemini_max_attempts: int = 3
    request_timeout_seconds: int = 45
    workflow_timeout_seconds: int = 120
    enable_human_approval: bool = True
    approval_timeout_seconds: int = 300

    # MCP
    mcp_enabled: bool = False
    mcp_transport: str = "stdio"
    mcp_tool_timeout_seconds: int = 30
    mcp_allowed_servers: str = "agentos_tools,filesystem,web_search"

    # Deployment profile & proxy/static settings
    deployment_profile: str = "standard"  # standard | render_free | lightweight
    trust_proxy_headers: bool = False
    trusted_proxy_hops: int = 1
    sse_keepalive_seconds: float = 15.0
    static_frontend_dir: str = ""

    # Security & Rate Limiting
    rate_limit_enabled: bool = True
    rate_limit_requests_per_minute: int = 180
    rate_limit_write_requests_per_minute: int = 45
    max_json_body_bytes: int = 1_048_576
    redis_url: str = ""

    # Restricted Portfolio Demo Viewer & Optional Admin Bootstrap (env-only, never hardcoded)
    demo_viewer_enabled: bool = False
    demo_viewer_email: str = "recruiter-demo@agentos.local"
    demo_viewer_password: str = ""
    demo_viewer_tenant_id: str = "recruiter-demo"
    admin_bootstrap_email: str = ""
    admin_bootstrap_password: str = ""

    # Authentication & Authorization (JWT / OIDC)
    auth_jwt_secret: str = ""
    auth_jwt_algorithm: str = "HS256"
    auth_access_token_minutes: int = 120
    auth_cookie_name: str = "agentos_session"
    auth_cookie_secure: bool = False
    auth_allow_self_registration: bool = True
    auth_oidc_enabled: bool = False
    auth_oidc_issuer: str = ""
    auth_oidc_client_id: str = ""
    auth_oidc_jwks_url: str = ""
    auth_oidc_audience: str = ""
    auth_oidc_role_claim: str = "role"
    auth_oidc_tenant_claim: str = "tenant_id"

    model_config = SettingsConfigDict(
        env_file=str(ROOT_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def cors_origin_list(self) -> List[str]:
        """Parse comma-separated CORS origins, rejecting wildcard '*' when credentials are enabled."""
        origins = [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]
        return [origin for origin in origins if origin != "*"]

    @property
    def has_gemini_key(self) -> bool:
        """Return True when a non-placeholder Gemini API key is configured."""
        key = (self.gemini_api_key or "").strip()
        return bool(key and key != "your_gemini_api_key_here")

    @property
    def is_demo_mode(self) -> bool:
        """Return True when explicitly enabled or when no real Gemini API key is configured."""
        if self.demo_mode:
            return True
        return not self.has_gemini_key

    @property
    def is_lightweight_profile(self) -> bool:
        """Return True when running under a constrained 512 MB cloud deployment profile."""
        return (self.deployment_profile or "").strip().lower() in {"render_free", "lightweight"}

    @property
    def effective_mcp_enabled(self) -> bool:
        """Disable external MCP child process in lightweight 512 MB profile; preserve locally."""
        if self.is_lightweight_profile:
            return False
        return bool(self.mcp_enabled)


@lru_cache
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
