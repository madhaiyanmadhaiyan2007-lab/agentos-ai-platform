"""FastAPI entry point for AgentOS backend."""

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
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
from services.logging_config import logger
from services.mcp_service import mcp_service
from services.security import rate_limiter, redact_secrets

settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize SQLite schema, default settings, rate limiter, and initial MCP discovery on startup."""
    init_db()
    rate_limiter.reset()
    active_settings = get_settings()
    mcp_service.enter_managed_lifecycle()
    try:
        if active_settings.mcp_enabled:
            await mcp_service.discover_tools(timeout_seconds=20.0)
        logger.info(
            "AgentOS backend initialized (mode=%s, mcp_enabled=%s)",
            "demo" if active_settings.is_demo_mode else "live",
            active_settings.mcp_enabled,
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
        ):
            return await call_next(request)

        client_ip = request.client.host if request.client else "unknown"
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


@app.get("/")
def root() -> dict:
    """Root metadata endpoint."""
    return {
        "name": settings.app_name,
        "version": "0.3.0",
        "mode": "demo" if settings.is_demo_mode else "live",
        "docs": "/docs",
        "health": "/api/health",
    }
