"""FastAPI entry point for AgentOS backend."""

from contextlib import asynccontextmanager
import ipaddress
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from api.agents import router as agents_router
from api.analytics import router as analytics_router
from api.auth import router as auth_router
from api.governance import router as governance_router
from api.health import router as health_router
from api.reports import router as reports_router
from api.settings import router as settings_router
from api.tasks import router as tasks_router
from api.uploads import router as uploads_router
from config import get_settings
from database.session import init_db
from services.demo_seed import ensure_cloud_accounts_and_demo_data
from services.logging_config import logger
from services.mcp_service import mcp_service
from services.security import rate_limiter, redact_secrets

settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize database schema, optional demo workspace, rate limiter, and MCP on startup."""
    init_db()
    await ensure_cloud_accounts_and_demo_data()
    rate_limiter.reset()
    active_settings = get_settings()
    mcp_service.enter_managed_lifecycle()
    try:
        if active_settings.effective_mcp_enabled:
            await mcp_service.discover_tools(timeout_seconds=20.0)
        logger.info(
            "AgentOS backend initialized (mode=%s, profile=%s, mcp_enabled=%s)",
            "demo" if active_settings.is_demo_mode else "live",
            active_settings.deployment_profile,
            active_settings.effective_mcp_enabled,
        )
        yield
    finally:
        await mcp_service.shutdown()


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Attach defensive HTTP security headers to all API responses."""

    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault(
            "Permissions-Policy", "camera=(), microphone=(), geolocation=()"
        )
        return response


class RequestSizeLimitMiddleware(BaseHTTPMiddleware):
    """Enforce bounded request body limits on JSON and multipart endpoints."""

    async def dispatch(self, request: Request, call_next):
        if request.method in {"POST", "PUT", "PATCH"}:
            active_settings = get_settings()
            content_type = (request.headers.get("content-type") or "").lower()
            is_multipart = "multipart/form-data" in content_type
            max_allowed = (
                (active_settings.max_upload_size_mb + 2) * 1024 * 1024
                if is_multipart
                else active_settings.max_json_body_bytes
            )
            raw_len = request.headers.get("content-length")
            if raw_len:
                try:
                    if int(raw_len) > max_allowed:
                        return JSONResponse(
                            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                            content={"detail": "Request payload exceeds allowed size limit."},
                        )
                except ValueError:
                    return JSONResponse(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        content={"detail": "Invalid Content-Length header."},
                    )
            elif not is_multipart:
                body = await request.body()
                if len(body) > max_allowed:
                    return JSONResponse(
                        status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                        content={"detail": "Request payload exceeds allowed size limit."},
                    )
        return await call_next(request)


def _resolve_rate_limit_client_ip(request: Request, active_settings) -> str:
    """Resolve client IP without trusting spoofable forwarding headers by default."""
    direct_ip = request.client.host if request.client else "unknown"
    if not getattr(active_settings, "trust_proxy_headers", False):
        return direct_ip

    xff = (request.headers.get("x-forwarded-for") or "").strip()
    if xff:
        candidates: list[str] = []
        for raw_part in xff.split(","):
            candidate = raw_part.strip()
            if not candidate:
                continue
            try:
                candidates.append(str(ipaddress.ip_address(candidate)))
            except ValueError:
                continue
        if candidates:
            hops = max(1, int(getattr(active_settings, "trusted_proxy_hops", 1)))
            idx = max(0, len(candidates) - hops)
            return candidates[idx]

    x_real_ip = (request.headers.get("x-real-ip") or "").strip()
    if x_real_ip:
        try:
            return str(ipaddress.ip_address(x_real_ip))
        except ValueError:
            pass
    return direct_ip


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Configurable sliding-window rate limiter protecting API endpoints."""

    async def dispatch(self, request: Request, call_next):
        active_settings = get_settings()
        path = request.url.path
        if (
            not active_settings.rate_limit_enabled
            or request.method == "OPTIONS"
            or path in {"/", "/api/health"}
            or path.endswith("/events")
            or (not path.startswith("/api/"))
        ):
            return await call_next(request)

        client_ip = _resolve_rate_limit_client_ip(request, active_settings)
        is_write = request.method in {"POST", "PUT", "PATCH", "DELETE"}
        bucket = "write" if is_write else "read"
        limit = (
            active_settings.rate_limit_write_requests_per_minute
            if is_write
            else active_settings.rate_limit_requests_per_minute
        )
        allowed, max_limit, remaining, reset_sec = rate_limiter.check(
            f"{client_ip}:{bucket}", limit=limit, window_seconds=60.0
        )
        if not allowed:
            return JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                content={
                    "detail": f"Rate limit exceeded ({max_limit} requests/min). Please retry shortly."
                },
                headers={
                    "Retry-After": str(reset_sec),
                    "X-RateLimit-Limit": str(max_limit),
                    "X-RateLimit-Remaining": "0",
                    "X-RateLimit-Reset": str(reset_sec),
                },
            )

        response = await call_next(request)
        response.headers.setdefault("X-RateLimit-Limit", str(max_limit))
        response.headers.setdefault("X-RateLimit-Remaining", str(remaining))
        response.headers.setdefault("X-RateLimit-Reset", str(reset_sec))
        return response


app = FastAPI(
    title="AgentOS API",
    description="Autonomous Multi-Agent AI System for Intelligent Task Automation",
    version="0.4.0",
    lifespan=lifespan,
)

app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(RateLimitMiddleware)
app.add_middleware(RequestSizeLimitMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "Accept", "X-Requested-With", "Cache-Control"],
)


@app.exception_handler(Exception)
async def unhandled_exception_handler(_request: Request, exc: Exception) -> JSONResponse:
    """Never leak raw stack traces, internal file paths, or secrets in HTTP 500 responses."""
    logger.error("Unhandled API exception: %s: %s", type(exc).__name__, redact_secrets(str(exc)))
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": "Internal server error."},
    )

app.include_router(health_router)
app.include_router(auth_router)
app.include_router(settings_router)
app.include_router(tasks_router)
app.include_router(agents_router)
app.include_router(analytics_router)
app.include_router(governance_router)
app.include_router(uploads_router)
app.include_router(reports_router)


def _get_static_frontend_root() -> Path | None:
    raw = (get_settings().static_frontend_dir or "").strip()
    if not raw:
        return None
    candidate = Path(raw).resolve()
    if candidate.is_dir() and (candidate / "index.html").is_file():
        return candidate
    return None


@app.get("/")
def root():
    """Serve unified SPA index when configured; otherwise return API metadata."""
    static_root = _get_static_frontend_root()
    if static_root is not None:
        return FileResponse(static_root / "index.html")
    active = get_settings()
    return {
        "name": active.app_name,
        "version": "0.3.0",
        "mode": "demo" if active.is_demo_mode else "live",
        "docs": "/docs",
        "health": "/api/health",
    }


@app.get("/{full_path:path}")
def spa_static_fallback(full_path: str):
    """Serve built frontend static assets and SPA routes under unified container mode."""
    static_root = _get_static_frontend_root()
    if static_root is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")

    cleaned = full_path.lstrip("/")
    if (
        cleaned == "api"
        or cleaned.startswith("api/")
        or cleaned in {"docs", "openapi.json", "redoc"}
    ):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")

    target = (static_root / cleaned).resolve()
    if not target.is_relative_to(static_root):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid asset path")

    if cleaned and target.is_file():
        headers = (
            {"Cache-Control": "public, max-age=604800, immutable"}
            if cleaned.startswith("assets/")
            else {}
        )
        return FileResponse(target, headers=headers)

    return FileResponse(static_root / "index.html")
