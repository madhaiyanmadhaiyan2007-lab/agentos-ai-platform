"""Official Model Context Protocol (MCP) client manager for AgentOS."""

from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, AsyncIterator, Dict, List, Optional

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from config import get_settings
from services.logging_config import logger

SERVICE_BACKEND_DIR = Path(__file__).resolve().parent.parent

MCP_TOOL_ALLOWED_SERVER_GROUPS: Dict[str, set[str]] = {
    "web_search": {"web_search", "agentos_tools"},
    "csv_analyzer": {"filesystem", "agentos_tools"},
    "chart_generator": {"filesystem", "agentos_tools"},
    "pdf_report_generator": {"filesystem", "agentos_tools"},
    "excel_report_generator": {"filesystem", "agentos_tools"},
}


class MCPUnavailableError(Exception):
    """Raised when MCP is disabled, unreachable, or returns a protocol error."""


@dataclass
class MCPConnectionState:
    enabled: bool = False
    connected: bool = False
    status: str = "disabled"  # disabled | connected | degraded | error
    transport: str = "stdio"
    server_name: str = "agentos-mcp-server"
    discovered_tools: List[Dict[str, Any]] = field(default_factory=list)
    last_discovered_at: Optional[str] = None
    last_latency_ms: Optional[int] = None
    last_error: Optional[str] = None
    fallback_active: bool = True


class MCPClientService:
    """Connects to the AgentOS MCP server via official stdio transport with persistent session reuse and cleanup."""

    def __init__(self) -> None:
        self._state = MCPConnectionState()
        self._lock: Optional[asyncio.Lock] = None
        self._lock_loop: Optional[asyncio.AbstractEventLoop] = None
        self._managed_loop: Optional[asyncio.AbstractEventLoop] = None
        self._owner_task: Optional[asyncio.Task[None]] = None
        self._stop_event: Optional[asyncio.Event] = None
        self._session: Optional[ClientSession] = None
        self._session_loop: Optional[asyncio.AbstractEventLoop] = None
        self._session_signature: Optional[tuple[str, ...]] = None

    def _get_lock(self) -> asyncio.Lock:
        loop = asyncio.get_running_loop()
        if self._lock is None or self._lock_loop is not loop:
            self._lock = asyncio.Lock()
            self._lock_loop = loop
        return self._lock

    def enter_managed_lifecycle(self) -> None:
        """Enable persistent stdio session reuse for the active FastAPI event loop."""
        self._managed_loop = asyncio.get_running_loop()

    def _is_managed_on_current_loop(self) -> bool:
        try:
            return self._managed_loop is not None and self._managed_loop is asyncio.get_running_loop()
        except RuntimeError:
            return False

    def _session_env_signature(self) -> tuple[str, ...]:
        settings = get_settings()
        return (
            os.environ.get("UPLOAD_DIR", settings.upload_dir),
            os.environ.get("OUTPUT_DIR", settings.output_dir),
            os.environ.get("DATABASE_URL", settings.database_url),
            os.environ.get("SEARCH_PROVIDER", settings.search_provider),
            str(settings.search_timeout_seconds),
            str(settings.max_search_results),
        )

    async def _close_persistent_session(self) -> None:
        owner_task = self._owner_task
        stop_event = self._stop_event
        session_loop = self._session_loop
        self._owner_task = None
        self._stop_event = None
        self._session = None
        self._session_loop = None
        self._session_signature = None
        if owner_task is None:
            return
        try:
            if session_loop is None or session_loop is asyncio.get_running_loop():
                if stop_event is not None:
                    stop_event.set()
                try:
                    await asyncio.wait_for(asyncio.shield(owner_task), timeout=5.0)
                except asyncio.TimeoutError:
                    owner_task.cancel()
                    try:
                        await owner_task
                    except BaseException:
                        pass
        except Exception as exc:
            logger.warning("Error closing persistent MCP stdio session: %s", exc)

    async def _ensure_persistent_session(self) -> ClientSession:
        running_loop = asyncio.get_running_loop()
        sig = self._session_env_signature()
        if (
            self._session is not None
            and self._owner_task is not None
            and not self._owner_task.done()
            and self._session_loop is running_loop
            and self._session_signature == sig
        ):
            return self._session

        await self._close_persistent_session()
        ready: asyncio.Future[ClientSession] = running_loop.create_future()
        stop_event = asyncio.Event()

        async def _session_runner() -> None:
            try:
                async with self._open_session() as session:
                    if not ready.done():
                        ready.set_result(session)
                    await stop_event.wait()
            except BaseException as exc:
                if not ready.done():
                    ready.set_exception(exc)

        owner_task = running_loop.create_task(_session_runner())
        try:
            session = await ready
        except BaseException:
            stop_event.set()
            if not owner_task.done():
                owner_task.cancel()
                try:
                    await owner_task
                except BaseException:
                    pass
            raise

        self._owner_task = owner_task
        self._stop_event = stop_event
        self._session = session
        self._session_loop = running_loop
        self._session_signature = sig
        return session

    async def shutdown(self) -> None:
        """Terminate any persistent MCP stdio child process cleanly on application shutdown."""
        self._managed_loop = None
        try:
            lock = self._get_lock()
            async with lock:
                await self._close_persistent_session()
        except RuntimeError:
            self._owner_task = None
            self._stop_event = None
            self._session = None
            self._session_loop = None
            self._session_signature = None

    def _build_server_params(self) -> StdioServerParameters:
        settings = get_settings()
        safe_keys = (
            "PATH",
            "PATHEXT",
            "SYSTEMROOT",
            "COMSPEC",
            "TEMP",
            "TMP",
            "WINDIR",
            "LOCALAPPDATA",
            "USERPROFILE",
            "HOME",
            "LOG_LEVEL",
            "SEARCH_PROVIDER",
            "SEARCH_TIMEOUT_SECONDS",
            "MAX_SEARCH_RESULTS",
            "TAVILY_API_KEY",
            "SERPER_API_KEY",
        )
        env: Dict[str, str] = {k: os.environ[k] for k in safe_keys if k in os.environ}
        # Propagate active storage/DB settings without exposing GEMINI_API_KEY
        env["AGENTOS_LOG_STREAM"] = "stderr"
        # Bound BLAS/OpenMP thread pools in child MCP processes to avoid virtual memory spikes
        env.setdefault("OPENBLAS_NUM_THREADS", "1")
        env.setdefault("OMP_NUM_THREADS", "1")
        env.setdefault("MKL_NUM_THREADS", "1")
        env.setdefault("NUMEXPR_NUM_THREADS", "1")
        env["PYTHONPATH"] = str(SERVICE_BACKEND_DIR)
        env["UPLOAD_DIR"] = os.environ.get("UPLOAD_DIR", settings.upload_dir)
        env["OUTPUT_DIR"] = os.environ.get("OUTPUT_DIR", settings.output_dir)
        env["DATABASE_URL"] = os.environ.get("DATABASE_URL", settings.database_url)
        env["SEARCH_PROVIDER"] = os.environ.get("SEARCH_PROVIDER", settings.search_provider)
        env["SEARCH_TIMEOUT_SECONDS"] = str(settings.search_timeout_seconds)
        env["MAX_SEARCH_RESULTS"] = str(settings.max_search_results)
        return StdioServerParameters(
            command=sys.executable,
            args=["-m", "mcp_server.server"],
            cwd=str(SERVICE_BACKEND_DIR),
            env=env,
        )

    @asynccontextmanager
    async def _open_session(self) -> AsyncIterator[ClientSession]:
        params = self._build_server_params()
        async with stdio_client(params) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                yield session

    def get_status(self) -> Dict[str, Any]:
        settings = get_settings()
        allowed_servers = [s.strip() for s in settings.mcp_allowed_servers.split(",") if s.strip()]
        if not settings.effective_mcp_enabled:
            note = (
                "Lightweight 512 MB cloud profile active; external MCP subprocess disabled and tools run via allowlisted local execution."
                if settings.is_lightweight_profile
                else "MCP_ENABLED=false; tools run directly via local allowlisted fallback."
            )
            return {
                "enabled": False,
                "connected": False,
                "status": "disabled",
                "transport": settings.mcp_transport,
                "server_name": "agentos-mcp-server",
                "allowed_servers": allowed_servers,
                "discovered_tools_count": len(self._state.discovered_tools),
                "discovered_tools": [],
                "last_discovered_at": self._state.last_discovered_at,
                "last_latency_ms": self._state.last_latency_ms,
                "last_error": None,
                "fallback_active": True,
                "note": note,
            }
        return {
            "enabled": True,
            "connected": self._state.connected,
            "status": self._state.status,
            "transport": settings.mcp_transport,
            "server_name": self._state.server_name,
            "allowed_servers": allowed_servers,
            "discovered_tools_count": len(self._state.discovered_tools),
            "discovered_tools": self._state.discovered_tools,
            "last_discovered_at": self._state.last_discovered_at,
            "last_latency_ms": self._state.last_latency_ms,
            "last_error": self._state.last_error,
            "fallback_active": self._state.fallback_active,
            "note": (
                f"Connected to {self._state.server_name} via stdio ({len(self._state.discovered_tools)} tools discovered)."
                if self._state.connected
                else f"MCP enabled; {self._state.last_error or 'awaiting initial tool discovery.'}"
            ),
        }

    async def discover_tools(self, *, timeout_seconds: float = 20.0) -> Dict[str, Any]:
        """Connect to the configured MCP server, initialize session, and discover tool schemas."""
        settings = get_settings()
        if not settings.effective_mcp_enabled:
            if self._is_managed_on_current_loop():
                async with self._get_lock():
                    await self._close_persistent_session()
            self._state = MCPConnectionState(
                enabled=False,
                connected=False,
                status="disabled",
                transport=settings.mcp_transport,
                fallback_active=True,
            )
            return self.get_status()

        started = time.perf_counter()
        managed = self._is_managed_on_current_loop()
        async with self._get_lock():
            try:
                async with asyncio.timeout(timeout_seconds):
                    if managed:
                        session = await self._ensure_persistent_session()
                        tools_resp = await session.list_tools()
                    else:
                        async with self._open_session() as session:
                            tools_resp = await session.list_tools()
                    discovered = [
                        {
                            "name": t.name,
                            "description": t.description or "",
                            "input_schema": t.inputSchema or {},
                            "server": "agentos-mcp-server",
                            "transport": settings.mcp_transport,
                        }
                        for t in tools_resp.tools
                    ]
                latency_ms = int((time.perf_counter() - started) * 1000)
                self._state = MCPConnectionState(
                    enabled=True,
                    connected=True,
                    status="connected",
                    transport=settings.mcp_transport,
                    server_name="agentos-mcp-server",
                    discovered_tools=discovered,
                    last_discovered_at=datetime.now(timezone.utc).isoformat(),
                    last_latency_ms=latency_ms,
                    last_error=None,
                    fallback_active=False,
                )
                logger.info("MCP discovery succeeded: %d tool(s) in %d ms", len(discovered), latency_ms)
            except Exception as exc:
                if managed:
                    await self._close_persistent_session()
                latency_ms = int((time.perf_counter() - started) * 1000)
                detail = str(exc) or type(exc).__name__
                err_msg = f"MCP discovery failed: {detail}"
                logger.warning("%s", err_msg)
                self._state = MCPConnectionState(
                    enabled=True,
                    connected=False,
                    status="degraded",
                    transport=settings.mcp_transport,
                    server_name="agentos-mcp-server",
                    discovered_tools=[],
                    last_discovered_at=datetime.now(timezone.utc).isoformat(),
                    last_latency_ms=latency_ms,
                    last_error=detail,
                    fallback_active=True,
                )
        return self.get_status()

    async def call_tool(
        self,
        tool_name: str,
        arguments: Dict[str, Any],
        *,
        timeout_seconds: float = 30.0,
    ) -> tuple[Dict[str, Any], int]:
        """Invoke a discovered/allowlisted MCP tool via ClientSession.call_tool."""
        settings = get_settings()
        if not settings.effective_mcp_enabled:
            raise MCPUnavailableError("MCP is disabled (MCP_ENABLED=false).")

        allowed_groups = MCP_TOOL_ALLOWED_SERVER_GROUPS.get(tool_name)
        if allowed_groups is None:
            raise MCPUnavailableError(f"Tool '{tool_name}' is not in the MCP tool allowlist.")
        configured_servers = {
            s.strip().lower() for s in settings.mcp_allowed_servers.split(",") if s.strip()
        }
        if not configured_servers.intersection(allowed_groups):
            raise MCPUnavailableError(
                f"MCP tool '{tool_name}' blocked: required server group {sorted(allowed_groups)} "
                f"is not in MCP_ALLOWED_SERVERS={sorted(configured_servers)}."
            )

        started = time.perf_counter()
        managed = self._is_managed_on_current_loop()
        try:
            if managed:
                async with self._get_lock():
                    deadline = time.perf_counter() + timeout_seconds
                    had_warm_session = self._session is not None
                    for attempt in range(2 if had_warm_session else 1):
                        remaining = max(0.1, deadline - time.perf_counter())
                        try:
                            async with asyncio.timeout(remaining):
                                session = await self._ensure_persistent_session()
                                result = await session.call_tool(tool_name, arguments=arguments)
                            break
                        except Exception:
                            await self._close_persistent_session()
                            if attempt == 0 and had_warm_session and time.perf_counter() < deadline:
                                had_warm_session = False
                                continue
                            raise
            else:
                async with asyncio.timeout(timeout_seconds):
                    async with self._open_session() as session:
                        result = await session.call_tool(tool_name, arguments=arguments)
        except Exception as exc:
            self._state.connected = False
            self._state.status = "degraded"
            self._state.last_error = str(exc)
            self._state.fallback_active = True
            raise MCPUnavailableError(f"MCP transport error calling '{tool_name}': {exc}") from exc

        latency_ms = int((time.perf_counter() - started) * 1000)
        self._state.connected = True
        self._state.status = "connected"
        self._state.last_latency_ms = latency_ms
        self._state.last_error = None
        self._state.fallback_active = False

        if getattr(result, "isError", False):
            err_parts = [getattr(c, "text", str(c)) for c in (result.content or [])]
            raise MCPUnavailableError(f"MCP tool '{tool_name}' returned error: {' '.join(err_parts)}")

        structured = getattr(result, "structuredContent", None)
        if isinstance(structured, dict):
            if set(structured.keys()) == {"result"} and isinstance(structured["result"], dict):
                return structured["result"], latency_ms
            return structured, latency_ms

        for block in result.content or []:
            text = getattr(block, "text", None)
            if isinstance(text, str):
                try:
                    parsed = json.loads(text)
                    if isinstance(parsed, dict):
                        return parsed, latency_ms
                except json.JSONDecodeError:
                    continue

        raise MCPUnavailableError(f"MCP tool '{tool_name}' returned no parseable structured response.")


mcp_service = MCPClientService()
