"""Centralized, allowlisted tool registry for AgentOS with MCP routing, schemas, and backend approval enforcement."""

import asyncio
import contextvars
import time
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Dict, List, Literal, Optional, Type

from pydantic import BaseModel

from config import get_settings
from services.logging_config import logger
from services.mcp_service import MCPUnavailableError, mcp_service

ToolHandler = Callable[[BaseModel], Awaitable[BaseModel]]
ToolLifecycleHook = Callable[[str, str, dict[str, Any]], Awaitable[None]]
DomainEventHook = Callable[[str, dict[str, Any]], Awaitable[None]]
ApprovalCheckHook = Callable[[str, dict[str, Any], str], Awaitable[bool]]

RiskLevel = Literal["low", "medium", "high"]

tool_hook_var: contextvars.ContextVar[Optional[ToolLifecycleHook]] = contextvars.ContextVar(
    "agentos_tool_hook", default=None
)
domain_event_var: contextvars.ContextVar[Optional[DomainEventHook]] = contextvars.ContextVar(
    "agentos_domain_event_hook", default=None
)
approval_check_var: contextvars.ContextVar[Optional[ApprovalCheckHook]] = contextvars.ContextVar(
    "agentos_approval_check", default=None
)


def _summarize_params(raw_input: Dict[str, Any]) -> Dict[str, Any]:
    """Produce a safe, bounded parameter preview for audit logs and approval modals."""
    preview: Dict[str, Any] = {}
    for k, v in raw_input.items():
        if any(secret in k.lower() for secret in ("key", "secret", "token", "password")):
            preview[k] = "[REDACTED]"
        elif isinstance(v, (dict, list)):
            if k in {"analysis_data", "charts", "sections"}:
                preview[k] = f"<{type(v).__name__} len={len(v)}>"
            else:
                text = str(v)
                preview[k] = text[:160] + ("..." if len(text) > 160 else "")
        else:
            text = str(v)
            preview[k] = text[:160] + ("..." if len(text) > 160 else "")
    return preview


@dataclass
class RegisteredTool:
    """Metadata and execution contract for a single allowlisted tool."""

    name: str
    description: str
    input_schema: Type[BaseModel]
    output_schema: Type[BaseModel]
    timeout_seconds: float
    permissions: List[str]
    handler: ToolHandler
    category: str = "general"
    risk_level: RiskLevel = "low"
    requires_approval: bool = False
    mcp_exposed: bool = True

    def metadata(self, *, mcp_status: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        mcp_discovered = False
        connection_status = "local_only"
        if self.mcp_exposed:
            if mcp_status and mcp_status.get("enabled"):
                discovered_names = {
                    t.get("name") for t in (mcp_status.get("discovered_tools") or [])
                }
                mcp_discovered = self.name in discovered_names
                if mcp_status.get("connected") and mcp_discovered:
                    connection_status = "mcp_connected"
                elif mcp_status.get("fallback_active"):
                    connection_status = "mcp_fallback"
                else:
                    connection_status = "mcp_degraded"
            else:
                connection_status = "local_fallback"

        return {
            "name": self.name,
            "description": self.description,
            "category": self.category,
            "risk_level": self.risk_level,
            "requires_approval": self.requires_approval,
            "mcp_exposed": self.mcp_exposed,
            "mcp_discovered": mcp_discovered,
            "available": True,
            "connection_status": connection_status,
            "timeout_seconds": self.timeout_seconds,
            "permissions": self.permissions,
            "input_fields": list(self.input_schema.model_fields.keys()),
            "output_fields": list(self.output_schema.model_fields.keys()),
            "input_schema": self.input_schema.model_json_schema(),
            "output_schema": self.output_schema.model_json_schema(),
        }


class ToolExecutionError(Exception):
    """Raised when an allowlisted tool fails validation, approval, permission, or execution."""


class ToolRegistry:
    """Allowlisted registry enforcing schemas, backend approval policy, MCP routing, timeouts, and audit logging."""

    def __init__(self) -> None:
        self._tools: Dict[str, RegisteredTool] = {}

    def register(self, tool: RegisteredTool) -> None:
        self._tools[tool.name] = tool

    def is_allowed(self, name: str) -> bool:
        return name in self._tools

    def get(self, name: str) -> RegisteredTool:
        if name not in self._tools:
            raise ToolExecutionError(f"Tool '{name}' is not in the AgentOS allowlist.")
        return self._tools[name]

    def list_tools(self, *, mcp_status: Optional[dict[str, Any]] = None) -> List[dict[str, Any]]:
        status_snapshot = mcp_status if mcp_status is not None else mcp_service.get_status()
        return [tool.metadata(mcp_status=status_snapshot) for tool in self._tools.values()]

    async def invoke(
        self,
        name: str,
        raw_input: Dict[str, Any],
        *,
        on_lifecycle: Optional[ToolLifecycleHook] = None,
        use_mcp: Optional[bool] = None,
    ) -> tuple[BaseModel, dict[str, Any]]:
        """Validate input, enforce backend approval, route via MCP or fallback, and validate output."""
        settings = get_settings()
        tool = self.get(name)
        hook = on_lifecycle or tool_hook_var.get()
        approval_checker = approval_check_var.get()
        started = time.perf_counter()

        try:
            validated_input = tool.input_schema.model_validate(raw_input)
        except Exception as exc:
            raise ToolExecutionError(f"Invalid input for tool '{name}': {exc}") from exc

        param_preview = _summarize_params(raw_input)

        # Enforce approval policy strictly on the backend before tool execution
        if tool.requires_approval or tool.risk_level == "high":
            if approval_checker is None:
                err_msg = (
                    f"Tool '{name}' (risk={tool.risk_level}) requires operator approval, "
                    "and no approved checkpoint is active on the backend."
                )
                if hook is not None:
                    await hook(
                        "tool_failed",
                        name,
                        {"duration_ms": 0, "error": err_msg, "risk_level": tool.risk_level},
                    )
                raise ToolExecutionError(err_msg)
            approved = await approval_checker(name, param_preview, tool.risk_level)
            if not approved:
                err_msg = f"Operator rejected or timed out approval for tool '{name}'."
                if hook is not None:
                    await hook(
                        "tool_failed",
                        name,
                        {"duration_ms": 0, "error": err_msg, "risk_level": tool.risk_level},
                    )
                raise ToolExecutionError(err_msg)

        should_use_mcp = (settings.effective_mcp_enabled if use_mcp is None else use_mcp) and tool.mcp_exposed
        planned_transport = "mcp_stdio" if should_use_mcp else "local_fallback"

        if hook is not None:
            await hook(
                "tool_started",
                name,
                {
                    "permissions": tool.permissions,
                    "risk_level": tool.risk_level,
                    "transport": planned_transport,
                    "input_preview": param_preview,
                },
            )

        actual_transport = planned_transport
        fallback_reason: Optional[str] = None
        try:
            raw_output: Any = None
            if should_use_mcp:
                try:
                    mcp_timeout = max(tool.timeout_seconds, float(settings.mcp_tool_timeout_seconds))
                    raw_output, _mcp_ms = await mcp_service.call_tool(
                        name,
                        validated_input.model_dump(),
                        timeout_seconds=mcp_timeout,
                    )
                    actual_transport = "mcp_stdio"
                except MCPUnavailableError as mcp_exc:
                    fallback_reason = str(mcp_exc)
                    actual_transport = "local_fallback"
                    logger.warning(
                        "MCP invocation unavailable for '%s'; falling back to local allowlisted tool: %s",
                        name,
                        fallback_reason,
                    )
                    raw_output = await asyncio.wait_for(
                        tool.handler(validated_input),
                        timeout=tool.timeout_seconds,
                    )
            else:
                actual_transport = "local_fallback"
                raw_output = await asyncio.wait_for(
                    tool.handler(validated_input),
                    timeout=tool.timeout_seconds,
                )

            validated_output = tool.output_schema.model_validate(raw_output)
            duration_ms = int((time.perf_counter() - started) * 1000)
            meta = {
                "tool_name": name,
                "status": "completed",
                "duration_ms": duration_ms,
                "permissions": tool.permissions,
                "risk_level": tool.risk_level,
                "transport": actual_transport,
                "fallback_reason": fallback_reason,
            }
            if hook is not None:
                await hook("tool_completed", name, meta)
            return validated_output, meta
        except asyncio.TimeoutError as exc:
            duration_ms = int((time.perf_counter() - started) * 1000)
            err_msg = f"Tool '{name}' timed out after {tool.timeout_seconds}s."
            logger.warning("%s", err_msg)
            if hook is not None:
                await hook(
                    "tool_failed",
                    name,
                    {
                        "duration_ms": duration_ms,
                        "error": err_msg,
                        "risk_level": tool.risk_level,
                        "transport": actual_transport,
                    },
                )
            raise ToolExecutionError(err_msg) from exc
        except ToolExecutionError as exc:
            duration_ms = int((time.perf_counter() - started) * 1000)
            if hook is not None:
                await hook(
                    "tool_failed",
                    name,
                    {
                        "duration_ms": duration_ms,
                        "error": str(exc),
                        "risk_level": tool.risk_level,
                        "transport": actual_transport,
                    },
                )
            raise
        except Exception as exc:
            duration_ms = int((time.perf_counter() - started) * 1000)
            err_msg = f"Tool '{name}' execution failed: {exc}"
            logger.exception("Tool execution error in %s", name)
            if hook is not None:
                await hook(
                    "tool_failed",
                    name,
                    {
                        "duration_ms": duration_ms,
                        "error": err_msg,
                        "risk_level": tool.risk_level,
                        "transport": actual_transport,
                    },
                )
            raise ToolExecutionError(err_msg) from exc


tool_registry = ToolRegistry()
