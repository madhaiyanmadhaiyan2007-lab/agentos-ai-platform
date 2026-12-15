"""Live LangGraph + Gemini multi-agent execution engine with Phase 5 tools, checkpoints, and SSE."""

import asyncio
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Literal, Optional

from config import get_settings
from database.models import (
    AgentExecution,
    ApprovalRequest,
    AuditLog,
    ExecutionLog,
    GeneratedReport,
    Task,
    TaskAnalyticsSnapshot,
    ToolExecution,
    UploadedFile,
)
from database.session import db_session_scope
from services.event_bus import event_bus
from services.gemini_client import ModelCallBudget, deadline_var, model_call_budget_var, retry_hook_var
from services.logging_config import logger
from services.mcp_service import mcp_service
from services.storage import read_upload_excerpt, write_live_report_artifact
from tools import tool_registry
from tools.registry import ToolExecutionError, approval_check_var, domain_event_var, tool_hook_var
from workflows.agentos_graph import build_agentos_graph
from workflows.state import AgentState


def _record_audit_log(
    task_id: Optional[str],
    event_type: str,
    actor: str,
    target: str,
    *,
    risk_level: str = "low",
    details: Optional[dict[str, Any]] = None,
    owner_id: Optional[str] = None,
    tenant_id: str = "default",
) -> None:
    try:
        with db_session_scope() as db:
            resolved_owner = owner_id
            resolved_tenant = tenant_id
            if task_id and resolved_owner is None:
                task_row = db.get(Task, task_id)
                if task_row is not None:
                    resolved_owner = task_row.owner_id
                    resolved_tenant = task_row.tenant_id
            db.add(
                AuditLog(
                    owner_id=resolved_owner,
                    tenant_id=resolved_tenant,
                    task_id=task_id,
                    event_type=event_type,
                    actor=actor,
                    target=target,
                    risk_level=risk_level,
                    details=details,
                )
            )
    except Exception:
        logger.exception("Failed to write AuditLog (%s)", event_type)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _format_user_friendly_error(
    raw_error: str,
    has_draft: bool,
    *,
    can_resume: bool = True,
    used_calls: Optional[int] = None,
    max_calls: Optional[int] = None,
) -> str:
    lower = raw_error.lower()
    is_budget_error = (
        "model call limit" in lower
        or "call cap" in lower
        or "call allowance" in lower
        or "reserved remaining model calls" in lower
    )
    if is_budget_error:
        if used_calls is not None and max_calls is not None:
            base = (
                f"Task model call budget exhausted ({used_calls}/{max_calls} calls including retries). "
                "Earlier Gemini transient errors or retries consumed the per-task allowance."
            )
        else:
            base = "Task model call budget exhausted (per-task call allowance reached after retries)."
    elif "503" in lower or "502" in lower or "504" in lower or "high demand" in lower or "unavailable" in lower:
        base = "Gemini AI is temporarily unavailable (HTTP 503/5xx high demand) and bounded retries were exhausted."
    elif "429" in lower or "rate limit" in lower or "quota" in lower:
        base = "Gemini API rate limit or daily quota was reached (HTTP 429)."
    elif "timed out" in lower or "timeout" in lower or "network communication" in lower:
        base = "Gemini API request failed due to a network timeout or connection error."
    elif "401" in lower or "403" in lower or "authentication" in lower:
        base = "Gemini API authentication failed (HTTP 401/403). Please verify GEMINI_API_KEY in backend .env."
    elif "404" in lower:
        base = f"Configured Gemini model is unavailable (HTTP 404): {raw_error}"
    else:
        base = raw_error

    if has_draft:
        if can_resume:
            return (
                f"{base} Completed earlier agent outputs and any generated draft report were preserved"
                "—you can safely retry verification."
            )
        if used_calls is not None and max_calls is not None:
            return (
                f"{base} Earlier agent outputs and any generated draft report were preserved (unverified), "
                f"and retry verification is disabled because the task budget ({used_calls}/{max_calls}) is full."
            )
        return (
            f"{base} Earlier agent outputs and any generated draft report were preserved (unverified), "
            "and retry verification is disabled because the task budget is full."
        )
    return base


def _record_analytics_snapshot(db, task: Task) -> None:
    existing = db.query(TaskAnalyticsSnapshot).filter(TaskAnalyticsSnapshot.task_id == task.id).first()
    metric_date = (task.completed_at or task.created_at).strftime("%Y-%m-%d")
    if existing is None:
        db.add(
            TaskAnalyticsSnapshot(
                task_id=task.id,
                metric_date=metric_date,
                execution_mode=task.execution_mode,
                category=task.category,
                status=task.status,
                duration_seconds=task.duration_seconds,
                recorded_at=utc_now(),
            )
        )
    else:
        existing.status = task.status
        existing.duration_seconds = task.duration_seconds
        existing.recorded_at = utc_now()


class LiveLangGraphExecutor:
    """Runs real Gemini-backed LangGraph workflows with allowlisted tools, retries, and checkpoints."""

    def __init__(self) -> None:
        self._running_jobs: Dict[str, asyncio.Task[None]] = {}
        self._cancel_flags: Dict[str, asyncio.Event] = {}
        self._approval_gates: Dict[str, asyncio.Event] = {}
        self._approval_decisions: Dict[str, bool] = {}

    def start_task(self, task_id: str) -> None:
        cancel_event = asyncio.Event()
        self._cancel_flags[task_id] = cancel_event
        job = asyncio.create_task(self._execute(task_id, cancel_event))
        self._running_jobs[task_id] = job
        job.add_done_callback(lambda _t: self._cleanup(task_id))

    def start_resume_verification(self, task_id: str) -> None:
        cancel_event = asyncio.Event()
        self._cancel_flags[task_id] = cancel_event
        job = asyncio.create_task(self._execute_resume_verification(task_id, cancel_event))
        self._running_jobs[task_id] = job
        job.add_done_callback(lambda _t: self._cleanup(task_id))

    def start_resume_after_approval(self, task_id: str) -> None:
        cancel_event = asyncio.Event()
        self._cancel_flags[task_id] = cancel_event
        job = asyncio.create_task(self._execute_resume_after_approval(task_id, cancel_event))
        self._running_jobs[task_id] = job
        job.add_done_callback(lambda _t: self._cleanup(task_id))

    def has_active_gate(self, task_id: str) -> bool:
        return task_id in self._approval_gates

    def is_task_running(self, task_id: str) -> bool:
        job = self._running_jobs.get(task_id)
        return job is not None and not job.done()

    def _cleanup(self, task_id: str) -> None:
        self._running_jobs.pop(task_id, None)
        self._cancel_flags.pop(task_id, None)
        self._approval_gates.pop(task_id, None)
        self._approval_decisions.pop(task_id, None)

    async def request_cancel(self, task_id: str) -> bool:
        flag = self._cancel_flags.get(task_id)
        if flag is None:
            return False
        flag.set()
        gate = self._approval_gates.get(task_id)
        if gate is not None:
            self._approval_decisions[task_id] = False
            gate.set()
        return True

    async def resolve_approval(
        self,
        task_id: str,
        approved: bool,
        note: str = "",
        *,
        decided_by: str = "Operator",
    ) -> bool:
        gate = self._approval_gates.get(task_id)
        if gate is None:
            return False
        self._approval_decisions[task_id] = approved
        await self._emit_log(
            task_id,
            decided_by,
            "success" if approved else "warning",
            f"{decided_by} {'approved' if approved else 'rejected'} execution checkpoint."
            + (f" Note: {note}" if note else ""),
        )
        gate.set()
        return True

    async def _emit_log(self, task_id: str, agent: str, level: str, message: str) -> None:
        with db_session_scope() as db:
            row = ExecutionLog(task_id=task_id, agent=agent, level=level, message=message)
            db.add(row)
            db.flush()
            payload = {
                "id": row.id,
                "task_id": task_id,
                "agent": row.agent,
                "level": row.level,
                "message": row.message,
                "created_at": row.created_at.isoformat(),
            }
        await event_bus.publish(task_id, "log", payload)

    async def _update_agent(
        self,
        task_id: str,
        agent_id: str,
        status: str,
        message: str,
        *,
        started_at: Optional[datetime] = None,
        completed_at: Optional[datetime] = None,
        duration_ms: Optional[int] = None,
    ) -> None:
        with db_session_scope() as db:
            row = (
                db.query(AgentExecution)
                .filter(AgentExecution.task_id == task_id, AgentExecution.agent_id == agent_id)
                .first()
            )
            if row:
                row.status = status
                row.message = message
                if started_at is not None:
                    row.started_at = started_at
                if completed_at is not None:
                    row.completed_at = completed_at
                if duration_ms is not None:
                    row.duration_ms = duration_ms
        await event_bus.publish(
            task_id,
            "agent_status",
            {
                "task_id": task_id,
                "agent_id": agent_id,
                "status": status,
                "message": message,
                "duration_ms": duration_ms,
            },
        )

    async def _update_progress(self, task_id: str, progress: int, status: str = "running") -> None:
        with db_session_scope() as db:
            task = db.get(Task, task_id)
            if task:
                task.progress = progress
                task.status = status
        await event_bus.publish(
            task_id,
            "progress",
            {"task_id": task_id, "progress": progress, "status": status},
        )

    async def _finalize_cancelled(self, task_id: str, started_at: datetime) -> None:
        completed_at = utc_now()
        duration = round((completed_at - started_at).total_seconds(), 2)
        with db_session_scope() as db:
            task = db.get(Task, task_id)
            if not task:
                return
            task.status = "cancelled"
            task.completed_at = completed_at
            task.duration_seconds = duration
            for ag in task.agent_executions:
                if ag.status in {"pending", "running"}:
                    ag.status = "cancelled"
                    ag.message = "Cancelled by operator"
                    ag.completed_at = completed_at
            pending_approvals = (
                db.query(ApprovalRequest)
                .filter(ApprovalRequest.task_id == task_id, ApprovalRequest.status == "pending")
                .all()
            )
            for apr in pending_approvals:
                apr.status = "cancelled"
                apr.decided_at = completed_at
                apr.decided_by = "System"
                apr.decision_note = apr.decision_note or "Task cancelled"
            _record_analytics_snapshot(db, task)
        _record_audit_log(task_id, "workflow_cancelled", "System", task_id, risk_level="low")
        await self._emit_log(task_id, "System", "warning", f"Live task {task_id} cancelled.")
        await event_bus.publish(
            task_id,
            "cancelled",
            {
                "task_id": task_id,
                "status": "cancelled",
                "duration_seconds": duration,
                "completed_at": completed_at.isoformat(),
            },
        )

    async def _refresh_artifacts(
        self,
        *,
        task_id: str,
        state_data: dict[str, Any],
        title: str,
        resolved_category: str,
        summary: str,
        sections: list[dict[str, Any]],
        recommendations: list[str],
        artifacts_list: list[dict[str, Any]],
        verification_status: str,
        verification_notes: list[str],
        verification_score: Any,
        verification_summary: str,
        model_name: str,
    ) -> None:
        sources_list = state_data.get("research_sources") or []
        analysis_data = state_data.get("analysis_results")
        charts_list = state_data.get("charts_metadata") or []
        stored_csv = state_data.get("attached_stored_filename")
        objective = state_data.get("instruction") or ""

        for art in artifacts_list:
            fmt = art.get("format")
            if fmt == "PDF":
                try:
                    pdf_out, _ = await tool_registry.invoke(
                        "pdf_report_generator",
                        {
                            "task_id": task_id,
                            "report_id": art["id"],
                            "title": title,
                            "objective": objective,
                            "category": resolved_category,
                            "summary": summary,
                            "sections": sections,
                            "recommendations": recommendations,
                            "sources": sources_list,
                            "analysis_data": analysis_data,
                            "charts": charts_list,
                            "verification_status": verification_status,
                            "verification_notes": verification_notes,
                            "model_name": model_name,
                        },
                    )
                    if getattr(pdf_out, "ok", False):
                        art["size_bytes"] = pdf_out.size_bytes
                except ToolExecutionError:
                    logger.warning("Failed to refresh PDF %s with status %s", art["id"], verification_status)
            elif fmt == "XLSX":
                try:
                    xlsx_out, _ = await tool_registry.invoke(
                        "excel_report_generator",
                        {
                            "task_id": task_id,
                            "report_id": art["id"],
                            "title": title,
                            "objective": objective,
                            "category": resolved_category,
                            "summary": summary,
                            "recommendations": recommendations,
                            "sources": sources_list,
                            "analysis_data": analysis_data,
                            "stored_csv_filename": stored_csv,
                            "verification_status": verification_status,
                            "verification_score": verification_score,
                            "verification_summary": verification_summary,
                            "model_name": model_name,
                        },
                    )
                    if getattr(xlsx_out, "ok", False):
                        art["size_bytes"] = xlsx_out.size_bytes
                except ToolExecutionError:
                    logger.warning("Failed to refresh Excel %s with status %s", art["id"], verification_status)

    def _upsert_reports(
        self,
        db: Any,
        task: Task,
        artifacts_list: list[dict[str, Any]],
        *,
        title: str,
        summary: str,
        sections: list[dict[str, Any]],
        completed_at: Any,
        mark_unverified: bool,
    ) -> None:
        stored_summary = (
            summary
            if not mark_unverified or summary.startswith("[UNVERIFIED DRAFT]")
            else f"[UNVERIFIED DRAFT] {summary}"
        )
        for art in artifacts_list:
            base_title = (art.get("title") or title).replace(" [Unverified Draft]", "").strip() or title
            stored_title = f"{base_title} [Unverified Draft]" if mark_unverified else base_title
            existing = db.get(GeneratedReport, art["id"])
            if existing is not None and existing.task_id == task.id:
                existing.title = stored_title
                existing.category = task.category
                existing.format = art["format"]
                existing.file_name = art["file_name"]
                existing.summary = stored_summary
                existing.sections = sections
                existing.is_demo = False
                existing.size_bytes = art["size_bytes"]
                existing.created_at = completed_at
            else:
                db.add(
                    GeneratedReport(
                        id=art["id"],
                        owner_id=task.owner_id,
                        tenant_id=task.tenant_id,
                        task_id=task.id,
                        title=stored_title,
                        category=task.category,
                        format=art["format"],
                        file_name=art["file_name"],
                        summary=stored_summary,
                        sections=sections,
                        is_demo=False,
                        size_bytes=art["size_bytes"],
                        created_at=completed_at,
                    )
                )

    async def _run_graph_pipeline(
        self,
        *,
        task_id: str,
        initial_state: AgentState,
        cancel_event: asyncio.Event,
        started_at: datetime,
        entry_point: Literal["planner", "executor", "verifier"],
    ) -> None:
        settings = get_settings()
        agent_start_times: Dict[str, datetime] = {}
        active_agent_ref: Dict[str, str] = {"id": entry_point}

        # Discover MCP tools cleanly at workflow start when starting from planner
        if entry_point == "planner":
            mcp_state = await mcp_service.discover_tools(timeout_seconds=10.0)
            discovered_names = [t["name"] for t in (mcp_state.get("discovered_tools") or [])]
            _record_audit_log(
                task_id,
                "mcp_discovery",
                "MCPClient",
                mcp_state.get("server_name", "agentos-mcp-server"),
                risk_level="low",
                details={
                    "enabled": mcp_state.get("enabled"),
                    "connected": mcp_state.get("connected"),
                    "status": mcp_state.get("status"),
                    "transport": mcp_state.get("transport"),
                    "tools": discovered_names,
                    "fallback_active": mcp_state.get("fallback_active"),
                },
            )
            await event_bus.publish(
                task_id,
                "tool_discovered",
                {
                    "task_id": task_id,
                    "mcp_enabled": mcp_state.get("enabled"),
                    "connected": mcp_state.get("connected"),
                    "transport": mcp_state.get("transport"),
                    "tools": discovered_names,
                    "fallback_active": mcp_state.get("fallback_active"),
                },
            )

        async def retry_hook(info: dict) -> None:
            agent_label = active_agent_ref["id"].capitalize()
            ev = info.get("event")
            if ev == "retrying":
                msg = (
                    f"Transient Gemini error on {info.get('model')} "
                    f"(attempt {info.get('attempt')}/{info.get('max_attempts')}); "
                    f"retrying in {info.get('delay_seconds')}s..."
                )
                await self._emit_log(task_id, agent_label, "warning", msg)
                await event_bus.publish(
                    task_id,
                    "retry_status",
                    {"task_id": task_id, "agent_id": active_agent_ref["id"], **info, "message": msg},
                )
            elif ev == "fallback_model":
                msg = (
                    f"Primary model {info.get('from_model')} unavailable after retries; "
                    f"switching once to verified fallback {info.get('to_model')}."
                )
                await self._emit_log(task_id, agent_label, "warning", msg)
                await event_bus.publish(
                    task_id,
                    "retry_status",
                    {"task_id": task_id, "agent_id": active_agent_ref["id"], **info, "message": msg},
                )
            elif ev == "recovered":
                msg = f"Recovered cleanly on attempt {info.get('attempt')} using {info.get('model')}."
                await self._emit_log(task_id, agent_label, "success", msg)
                await event_bus.publish(
                    task_id,
                    "retry_status",
                    {"task_id": task_id, "agent_id": active_agent_ref["id"], **info, "message": msg},
                )

        async def tool_hook(event_name: str, tool_name: str, meta: dict[str, Any]) -> None:
            now = utc_now()
            transport = str(meta.get("transport") or "local")
            risk_level = str(meta.get("risk_level") or "low")
            input_preview = meta.get("input_preview")
            preview_str = str(input_preview)[:300] if input_preview else ", ".join(meta.get("permissions", []))

            with db_session_scope() as db:
                row = (
                    db.query(ToolExecution)
                    .filter(ToolExecution.task_id == task_id, ToolExecution.tool_name == tool_name)
                    .order_by(ToolExecution.id.desc())
                    .first()
                )
                if event_name == "tool_started":
                    if row is None or row.status != "selected":
                        db.add(
                            ToolExecution(
                                task_id=task_id,
                                tool_name=tool_name,
                                status="running",
                                transport=transport,
                                risk_level=risk_level,
                                approval_status="not_required",
                                input_summary=preview_str,
                            )
                        )
                    else:
                        row.status = "running"
                        row.transport = transport
                        row.risk_level = risk_level
                        if preview_str:
                            row.input_summary = preview_str
                elif event_name == "tool_completed":
                    if row is not None:
                        row.status = "completed"
                        row.transport = transport
                        row.risk_level = risk_level
                        row.duration_ms = meta.get("duration_ms")
                        row.output_summary = (
                            f"Completed via {transport}"
                            + (f" (fallback: {meta['fallback_reason']})" if meta.get("fallback_reason") else "")
                        )
                        row.completed_at = now
                elif event_name == "tool_failed":
                    if row is not None:
                        row.status = "failed"
                        row.transport = transport
                        row.risk_level = risk_level
                        row.duration_ms = meta.get("duration_ms")
                        row.error_message = meta.get("error")
                        row.completed_at = now

            _record_audit_log(
                task_id,
                event_name,
                "ToolRegistry",
                tool_name,
                risk_level=risk_level,
                details={
                    "transport": transport,
                    "duration_ms": meta.get("duration_ms"),
                    "error": meta.get("error"),
                    "fallback_reason": meta.get("fallback_reason"),
                },
            )

            level = "error" if event_name == "tool_failed" else "success" if event_name == "tool_completed" else "info"
            msg = (
                f"Tool '{tool_name}' {event_name.replace('tool_', '')} [{transport}]"
                + (f" ({meta['duration_ms']} ms)" if meta.get("duration_ms") is not None else "")
                + (f": {meta['error']}" if meta.get("error") else "")
            )
            await self._emit_log(task_id, "ToolRegistry", level, msg)
            await event_bus.publish(task_id, event_name, {"task_id": task_id, "tool_name": tool_name, **meta})

        async def domain_event_hook(event_name: str, payload: dict[str, Any]) -> None:
            with db_session_scope() as db:
                t = db.get(Task, task_id)
                if t is not None:
                    if event_name == "search_results_retrieved":
                        t.research_sources = payload.get("sources", [])
                    elif event_name == "analysis_completed":
                        t.analysis_results = payload
                    elif event_name == "chart_generated":
                        t.charts_metadata = payload.get("charts", [])
            await event_bus.publish(task_id, event_name, {"task_id": task_id, **payload})

        async def on_event(event_name: str, agent_id: str, payload: dict) -> None:
            now = utc_now()
            if event_name == "agent_start":
                active_agent_ref["id"] = agent_id
                agent_start_times[agent_id] = now
                await self._update_agent(task_id, agent_id, "running", payload["message"], started_at=now)
                await self._emit_log(task_id, agent_id.capitalize(), "info", payload["message"])
            elif event_name == "tool_selected":
                tool_name = payload["tool_name"]
                tool_meta = tool_registry.get(tool_name) if tool_registry.is_allowed(tool_name) else None
                with db_session_scope() as db:
                    db.add(
                        ToolExecution(
                            task_id=task_id,
                            tool_name=tool_name,
                            status="selected",
                            risk_level=tool_meta.risk_level if tool_meta else "low",
                            approval_status="required" if (tool_meta and (tool_meta.requires_approval or tool_meta.risk_level == "high")) else "not_required",
                            input_summary="Selected by Planner Agent",
                        )
                    )
                await event_bus.publish(
                    task_id,
                    "tool_selected",
                    {
                        "task_id": task_id,
                        "tool_name": tool_name,
                        "risk_level": tool_meta.risk_level if tool_meta else "low",
                    },
                )
            elif event_name == "agent_done":
                st = agent_start_times.get(agent_id, now)
                dur_ms = int((now - st).total_seconds() * 1000)
                await self._update_agent(
                    task_id,
                    agent_id,
                    "completed",
                    payload["message"],
                    completed_at=now,
                    duration_ms=dur_ms,
                )
                snapshot = payload.get("state_snapshot")
                with db_session_scope() as db:
                    t = db.get(Task, task_id)
                    if t:
                        if "selected_agents" in payload:
                            t.selected_agents = payload["selected_agents"]
                        if "selected_tools" in payload:
                            t.selected_tools = payload["selected_tools"]
                        if snapshot is not None:
                            t.workflow_state = snapshot
                            if snapshot.get("research_sources"):
                                t.research_sources = snapshot["research_sources"]
                            if snapshot.get("analysis_results"):
                                t.analysis_results = snapshot["analysis_results"]
                            if snapshot.get("charts_metadata"):
                                t.charts_metadata = snapshot["charts_metadata"]
                            draft = snapshot.get("draft_output")
                            if draft and not t.result_summary:
                                t.result_summary = draft.get("summary")
                await self._update_progress(task_id, payload.get("progress", 50))
                await self._emit_log(task_id, agent_id.capitalize(), "success", payload["message"])
            elif event_name == "agent_skipped":
                await self._update_agent(task_id, agent_id, "skipped", payload["message"], completed_at=now)
                await self._emit_log(task_id, agent_id.capitalize(), "info", payload["message"])
            elif event_name == "agent_revision":
                st = agent_start_times.get(agent_id, now)
                dur_ms = int((now - st).total_seconds() * 1000)
                await self._update_agent(
                    task_id,
                    agent_id,
                    "running",
                    payload["message"],
                    duration_ms=dur_ms,
                )
                await self._update_progress(task_id, payload.get("progress", 76))
                await self._emit_log(task_id, "Verifier", "warning", payload["message"])
            elif event_name == "agent_failed":
                await self._update_agent(task_id, agent_id, "failed", payload["message"], completed_at=now)
                await self._emit_log(task_id, agent_id.capitalize(), "error", payload["message"])

        async def wait_for_approval(request_info: Any) -> bool:
            if isinstance(request_info, dict):
                action_name = str(request_info.get("action_name") or "executor_deliverable")
                tool_name = request_info.get("tool_name")
                purpose = str(request_info.get("purpose") or "Sensitive or external action requires operator approval.")
                risk_level = str(request_info.get("risk_level") or "medium")
                parameters = request_info.get("parameters") or {}
            else:
                action_name = "executor_deliverable"
                tool_name = None
                purpose = str(request_info)
                risk_level = "medium"
                parameters = {}

            approval_id = f"apr_{uuid.uuid4().hex[:12]}"
            timeout_sec = max(10, int(settings.approval_timeout_seconds))
            now = utc_now()
            expires_at = now + timedelta(seconds=timeout_sec)

            gate = asyncio.Event()
            self._approval_gates[task_id] = gate
            self._approval_decisions.pop(task_id, None)

            with db_session_scope() as db:
                t = db.get(Task, task_id)
                if t:
                    t.status = "awaiting_approval"
                    t.approval_reason = purpose
                db.add(
                    ApprovalRequest(
                        id=approval_id,
                        owner_id=t.owner_id if t else None,
                        tenant_id=t.tenant_id if t else "default",
                        task_id=task_id,
                        action_name=action_name,
                        tool_name=tool_name,
                        purpose=purpose,
                        parameters=parameters,
                        risk_level=risk_level,
                        status="pending",
                        expires_at=expires_at,
                        created_at=now,
                    )
                )

            _record_audit_log(
                task_id,
                "approval_requested",
                "System",
                approval_id,
                risk_level=risk_level,
                details={"action_name": action_name, "tool_name": tool_name, "purpose": purpose, "parameters": parameters},
            )
            _record_audit_log(
                task_id,
                "workflow_paused",
                "System",
                task_id,
                risk_level=risk_level,
                details={"approval_id": approval_id, "reason": purpose},
            )
            await self._emit_log(task_id, "System", "warning", f"Awaiting approval [{risk_level.upper()}]: {purpose}")

            approval_payload = {
                "id": approval_id,
                "task_id": task_id,
                "action_name": action_name,
                "tool_name": tool_name,
                "purpose": purpose,
                "parameters": parameters,
                "risk_level": risk_level,
                "status": "pending",
                "expires_at": expires_at.isoformat(),
                "reason": purpose,
            }
            await event_bus.publish(task_id, "approval_requested", approval_payload)
            await event_bus.publish(
                task_id,
                "approval_required",
                {"task_id": task_id, "status": "awaiting_approval", "reason": purpose, **approval_payload},
            )
            await event_bus.publish(
                task_id,
                "workflow_paused",
                {"task_id": task_id, "status": "awaiting_approval", "approval_id": approval_id, "reason": purpose},
            )

            try:
                await asyncio.wait_for(gate.wait(), timeout=float(timeout_sec))
            except asyncio.TimeoutError:
                timed_out_at = utc_now()
                with db_session_scope() as db:
                    apr = db.get(ApprovalRequest, approval_id)
                    if apr and apr.status == "pending":
                        apr.status = "timed_out"
                        apr.decided_at = timed_out_at
                        apr.decided_by = "System"
                        apr.decision_note = f"Approval expired after {timeout_sec}s timeout."
                _record_audit_log(
                    task_id,
                    "approval_timed_out",
                    "System",
                    approval_id,
                    risk_level=risk_level,
                    details={"timeout_seconds": timeout_sec},
                )
                await self._emit_log(task_id, "System", "warning", "Approval checkpoint timed out.")
                await event_bus.publish(
                    task_id,
                    "approval_rejected",
                    {"task_id": task_id, "approval_id": approval_id, "status": "timed_out", "reason": "Timed out"},
                )
                return False
            finally:
                self._approval_gates.pop(task_id, None)

            if cancel_event.is_set():
                return False
            approved = bool(self._approval_decisions.get(task_id, False))
            if approved:
                with db_session_scope() as db:
                    t = db.get(Task, task_id)
                    if t:
                        t.status = "running"
                _record_audit_log(
                    task_id,
                    "workflow_resumed",
                    "System",
                    task_id,
                    risk_level=risk_level,
                    details={"approval_id": approval_id},
                )
                await event_bus.publish(
                    task_id,
                    "approval_granted",
                    {"task_id": task_id, "approval_id": approval_id, "status": "approved"},
                )
                await event_bus.publish(
                    task_id,
                    "workflow_resumed",
                    {"task_id": task_id, "approval_id": approval_id, "status": "running"},
                )
                await event_bus.publish(task_id, "task_status", {"task_id": task_id, "status": "running"})
            else:
                await event_bus.publish(
                    task_id,
                    "approval_rejected",
                    {"task_id": task_id, "approval_id": approval_id, "status": "rejected"},
                )
            return approved

        async def approval_checker(tool_name: str, param_preview: dict[str, Any], risk_level: str) -> bool:
            with db_session_scope() as db:
                already = (
                    db.query(ApprovalRequest)
                    .filter(
                        ApprovalRequest.task_id == task_id,
                        ApprovalRequest.status == "approved",
                        ApprovalRequest.action_name.in_([tool_name, "executor_deliverable"]),
                    )
                    .first()
                )
                if already is not None:
                    return True
            return await wait_for_approval(
                {
                    "action_name": tool_name,
                    "tool_name": tool_name,
                    "purpose": f"Policy requires operator approval before executing '{tool_name}'.",
                    "risk_level": risk_level,
                    "parameters": param_preview,
                }
            )

        compiled = build_agentos_graph(
            on_event=on_event,
            is_cancelled=cancel_event.is_set,
            wait_for_approval=wait_for_approval,
            entry_point=entry_point,
        )

        overall_timeout = max(20, settings.workflow_timeout_seconds)
        budget = ModelCallBudget(
            used=int(initial_state.get("model_calls", 0) or 0),
            limit=int(initial_state.get("max_model_calls", settings.max_model_calls_per_task) or settings.max_model_calls_per_task),
        )
        hook_token = retry_hook_var.set(retry_hook)
        deadline_token = deadline_var.set(time.monotonic() + overall_timeout)
        budget_token = model_call_budget_var.set(budget)
        tool_token = tool_hook_var.set(tool_hook)
        domain_token = domain_event_var.set(domain_event_hook)
        approval_token = approval_check_var.set(approval_checker)
        try:
            final_state = await asyncio.wait_for(compiled.ainvoke(initial_state), timeout=overall_timeout)
        except asyncio.TimeoutError:
            final_state = {
                **initial_state,
                "error_message": f"Overall workflow execution exceeded {overall_timeout}s timeout.",
            }
        finally:
            retry_hook_var.reset(hook_token)
            deadline_var.reset(deadline_token)
            model_call_budget_var.reset(budget_token)
            tool_hook_var.reset(tool_token)
            domain_event_var.reset(domain_token)
            approval_check_var.reset(approval_token)

        if final_state.get("cancelled") or cancel_event.is_set():
            await self._finalize_cancelled(task_id, started_at)
            return

        if final_state.get("error_message"):
            raw_err = str(final_state["error_message"])
            completed_at = utc_now()
            total_dur = round((completed_at - started_at).total_seconds(), 2)
            used_calls = max(int(final_state.get("model_calls", 0) or 0), budget.used)
            model_name = final_state.get("model_name", settings.gemini_model)
            usage_payload = {
                "model": model_name,
                "model_calls": used_calls,
                "max_model_calls": settings.max_model_calls_per_task,
                "prompt_tokens": final_state.get("prompt_tokens", 0),
                "candidates_tokens": final_state.get("candidates_tokens", 0),
                "total_tokens": final_state.get("total_tokens", 0),
                "revisions": final_state.get("revision_count", 0),
            }

            with db_session_scope() as db:
                task = db.get(Task, task_id)
                saved_wf = dict(task.workflow_state) if (task and task.workflow_state) else {}
            preserved_draft = saved_wf.get("draft_output") or final_state.get("draft_output")
            draft_artifacts = list(
                final_state.get("generated_artifacts") or saved_wf.get("generated_artifacts") or []
            )
            has_draft = bool(preserved_draft)
            budget_hit = used_calls >= settings.max_model_calls_per_task
            can_resume = bool(has_draft and not budget_hit)
            friendly_err = _format_user_friendly_error(
                raw_err,
                has_draft=has_draft,
                can_resume=can_resume,
                used_calls=used_calls,
                max_calls=settings.max_model_calls_per_task,
            )

            # Stamp preserved PDF/Excel artifacts honestly as Unverified Draft so they can be inspected/downloaded
            resolved_cat = (
                final_state.get("classified_category")
                or saved_wf.get("classified_category")
                or final_state.get("requested_category")
                or "Research"
            )
            if has_draft and draft_artifacts and isinstance(preserved_draft, dict):
                draft_title = preserved_draft.get("title") or "Execution Draft"
                draft_summary = preserved_draft.get("summary") or "Unverified execution draft."
                draft_sections = preserved_draft.get("sections") or [{"heading": "Summary", "content": draft_summary}]
                draft_recs = preserved_draft.get("recommendations") or []
                draft_ver_status = (
                    "Unverified Draft (Model Budget Exhausted)"
                    if budget_hit
                    else "Unverified Draft (Verification Halted)"
                )
                draft_ver_notes = [
                    friendly_err,
                    "Automated Verifier audit has NOT signed off on this draft.",
                ]
                await self._refresh_artifacts(
                    task_id=task_id,
                    state_data={**saved_wf, **final_state},
                    title=draft_title,
                    resolved_category=resolved_cat,
                    summary=draft_summary,
                    sections=draft_sections,
                    recommendations=draft_recs,
                    artifacts_list=draft_artifacts,
                    verification_status=draft_ver_status,
                    verification_notes=draft_ver_notes,
                    verification_score=None,
                    verification_summary=draft_ver_status,
                    model_name=model_name,
                )

            with db_session_scope() as db:
                task = db.get(Task, task_id)
                if task:
                    task.status = "failed"
                    task.error_message = friendly_err
                    task.model_usage = usage_payload
                    if task.workflow_state:
                        wf_copy = dict(task.workflow_state)
                        wf_copy["model_calls"] = used_calls
                        if draft_artifacts:
                            wf_copy["generated_artifacts"] = draft_artifacts
                        task.workflow_state = wf_copy
                    task.completed_at = completed_at
                    task.duration_seconds = total_dur
                    if has_draft:
                        task.verification_result = {
                            "passed": False,
                            "status": "unverified",
                            "can_resume": can_resume,
                            "issues": [friendly_err],
                            "verification_limitations": [
                                (
                                    f"Per-task model call cap ({used_calls}/{settings.max_model_calls_per_task}) reached; resume disabled."
                                    if budget_hit
                                    else "Verification failed due to temporary API unavailability; draft remains unverified."
                                )
                            ],
                            "summary": (
                                "Unverified draft preserved; per-task model call limit reached."
                                if budget_hit
                                else "Unverified draft preserved. Retry verification when Gemini recovers."
                            ),
                        }
                        if draft_artifacts and isinstance(preserved_draft, dict):
                            task.result_payload = {
                                "report_ids": [a["id"] for a in draft_artifacts],
                                "execution_mode": "live",
                                "unverified_draft": True,
                                "plan_steps": saved_wf.get("plan_steps", []),
                            }
                    for ag in task.agent_executions:
                        if ag.status in {"pending", "running"}:
                            ag.status = "idle"
                            ag.message = (
                                "Halted: task model call budget exhausted"
                                if budget_hit
                                else "Halted due to upstream error"
                            )
                    _record_analytics_snapshot(db, task)

            await event_bus.publish(
                task_id,
                "failed",
                {
                    "task_id": task_id,
                    "status": "failed",
                    "error_message": friendly_err,
                    "can_resume_verification": can_resume,
                    "budget_exhausted": budget_hit,
                    "model_usage": usage_payload,
                    "report_ids": [a["id"] for a in draft_artifacts] if has_draft else [],
                    "duration_seconds": total_dur,
                },
            )
            return

        # Completed cleanly with Verifier sign-off
        completed_at = utc_now()
        total_dur = round((completed_at - started_at).total_seconds(), 2)
        draft = final_state.get("draft_output") or {}
        ver = final_state.get("verification_result") or {}
        model_name = final_state.get("model_name", settings.gemini_model)

        title = draft.get("title") or "Execution Output"
        summary = draft.get("summary") or "Completed multi-agent workflow."
        sections = draft.get("sections") or [{"heading": "Summary", "content": summary}]
        recommendations = draft.get("recommendations") or []
        verification_summary = ver.get("summary") or "Verification completed."
        resolved_category = final_state.get("classified_category") or final_state.get("requested_category") or "Research"

        artifacts_list = list(final_state.get("generated_artifacts") or [])

        # Refresh PDF / Excel artifacts with the actual final Verifier status & score before download
        ver_passed = bool(ver.get("passed"))
        ver_score = ver.get("completeness_score")
        if ver_passed:
            final_ver_status = (
                f"Verified ({ver_score}/100)" if ver_score is not None else "Verified"
            )
        else:
            final_ver_status = (
                f"Unverified / Issues Flagged ({ver_score}/100)"
                if ver_score is not None
                else "Unverified / Issues Flagged"
            )

        ver_notes = [verification_summary]
        for issue in ver.get("issues") or []:
            ver_notes.append(f"Issue: {issue}")
        for lim in ver.get("verification_limitations") or []:
            ver_notes.append(f"Limitation: {lim}")

        await self._refresh_artifacts(
            task_id=task_id,
            state_data=final_state,
            title=title,
            resolved_category=resolved_category,
            summary=summary,
            sections=sections,
            recommendations=recommendations,
            artifacts_list=artifacts_list,
            verification_status=final_ver_status,
            verification_notes=ver_notes,
            verification_score=ver_score,
            verification_summary=verification_summary,
            model_name=model_name,
        )

        # If neither PDF nor XLSX was generated by tools, emit structured Markdown deliverable
        if not artifacts_list:
            report_id = f"rpt_{uuid.uuid4().hex[:12]}"
            file_name, size_bytes = write_live_report_artifact(
                report_id=report_id,
                task_id=task_id,
                title=title,
                category=resolved_category,
                summary=summary,
                sections=sections,
                recommendations=recommendations,
                verification_summary=verification_summary,
                model_name=model_name,
            )
            artifacts_list.append(
                {
                    "id": report_id,
                    "format": "Markdown (AI)",
                    "file_name": file_name,
                    "size_bytes": size_bytes,
                    "title": title,
                }
            )

        usage_payload = {
            "model": model_name,
            "model_calls": max(int(final_state.get("model_calls", 0) or 0), budget.used),
            "max_model_calls": settings.max_model_calls_per_task,
            "prompt_tokens": final_state.get("prompt_tokens", 0),
            "candidates_tokens": final_state.get("candidates_tokens", 0),
            "total_tokens": final_state.get("total_tokens", 0),
            "revisions": final_state.get("revision_count", 0),
        }

        with db_session_scope() as db:
            task = db.get(Task, task_id)
            if task:
                task.category = resolved_category
                task.status = "completed"
                task.progress = 100
                task.error_message = None
                task.completed_at = completed_at
                task.duration_seconds = total_dur
                task.result_summary = summary
                task.verification_result = ver
                task.model_usage = usage_payload
                task.selected_agents = final_state.get("selected_agents")
                task.selected_tools = final_state.get("selected_tools")
                task.research_sources = final_state.get("research_sources")
                task.analysis_results = final_state.get("analysis_results")
                task.charts_metadata = final_state.get("charts_metadata")
                task.result_payload = {
                    "report_ids": [a["id"] for a in artifacts_list],
                    "execution_mode": "live",
                    "unverified_draft": False,
                    "plan_steps": final_state.get("plan_steps", []),
                }
                self._upsert_reports(
                    db,
                    task,
                    artifacts_list,
                    title=title,
                    summary=summary,
                    sections=sections,
                    completed_at=completed_at,
                    mark_unverified=False,
                )
                _record_analytics_snapshot(db, task)

        _record_audit_log(
            task_id,
            "workflow_completed",
            "System",
            task_id,
            risk_level="low",
            details={
                "duration_seconds": total_dur,
                "report_count": len(artifacts_list),
                "verification_passed": ver_passed,
                "verification_score": ver_score,
            },
        )
        await self._emit_log(
            task_id,
            "System",
            "success",
            f"Live task {task_id} verified & completed in {total_dur}s ({usage_payload['total_tokens']} tokens, {len(artifacts_list)} artifact(s)).",
        )
        await event_bus.publish(
            task_id,
            "workflow_completed",
            {
                "task_id": task_id,
                "status": "completed",
                "progress": 100,
                "duration_seconds": total_dur,
                "report_ids": [a["id"] for a in artifacts_list],
            },
        )
        await event_bus.publish(
            task_id,
            "completed",
            {
                "task_id": task_id,
                "status": "completed",
                "progress": 100,
                "duration_seconds": total_dur,
                "report_ids": [a["id"] for a in artifacts_list],
                "model_usage": usage_payload,
            },
        )

    async def _execute(self, task_id: str, cancel_event: asyncio.Event) -> None:
        started_at = utc_now()
        settings = get_settings()
        try:
            with db_session_scope() as db:
                task = db.get(Task, task_id)
                if not task:
                    return
                if task.status == "cancelled" or cancel_event.is_set():
                    await self._finalize_cancelled(task_id, started_at)
                    return

                task.status = "running"
                task.started_at = started_at
                task.progress = 5
                instruction = task.instruction
                requested_category = task.category
                human_approval_required = task.human_approval_required
                attached_file_name = None
                attached_stored_filename = None
                attached_excerpt = None
                if task.upload_id:
                    upl = db.get(UploadedFile, task.upload_id)
                    if upl:
                        attached_file_name = upl.original_filename
                        attached_stored_filename = upl.stored_filename
                        attached_excerpt = read_upload_excerpt(upl.stored_filename)

            await event_bus.publish(
                task_id,
                "task_status",
                {
                    "task_id": task_id,
                    "status": "running",
                    "execution_mode": "live",
                    "progress": 5,
                    "started_at": started_at.isoformat(),
                },
            )
            await self._emit_log(
                task_id,
                "System",
                "info",
                f"Started LangGraph workflow on Gemini ({settings.gemini_model}).",
            )

            initial_state: AgentState = {
                "task_id": task_id,
                "instruction": instruction,
                "requested_category": requested_category,
                "attached_file_name": attached_file_name,
                "attached_stored_filename": attached_stored_filename,
                "attached_file_excerpt": attached_excerpt,
                "human_approval_required": human_approval_required,
                "approval_granted": False,
                "revision_count": 0,
                "max_revisions": settings.max_workflow_retries,
                "needs_revision": False,
                "model_calls": 0,
                "max_model_calls": settings.max_model_calls_per_task,
                "prompt_tokens": 0,
                "candidates_tokens": 0,
                "total_tokens": 0,
                "model_name": settings.gemini_model,
                "cancelled": False,
            }

            await self._run_graph_pipeline(
                task_id=task_id,
                initial_state=initial_state,
                cancel_event=cancel_event,
                started_at=started_at,
                entry_point="planner",
            )
        except Exception as exc:
            logger.exception("LiveLangGraphExecutor unexpected error for %s", task_id)
            completed_at = utc_now()
            total_dur = round((completed_at - started_at).total_seconds(), 2)
            with db_session_scope() as db:
                task = db.get(Task, task_id)
                if task:
                    task.status = "failed"
                    task.error_message = "Unexpected workflow execution error."
                    task.completed_at = completed_at
                    task.duration_seconds = total_dur
                    _record_analytics_snapshot(db, task)
            await self._emit_log(task_id, "System", "error", "Unexpected workflow execution error.")
            await event_bus.publish(
                task_id,
                "failed",
                {"task_id": task_id, "status": "failed", "error_message": str(exc)},
            )

    async def _execute_resume_verification(self, task_id: str, cancel_event: asyncio.Event) -> None:
        settings = get_settings()
        started_at = utc_now()
        try:
            with db_session_scope() as db:
                task = db.get(Task, task_id)
                if not task or not task.workflow_state:
                    return
                saved = dict(task.workflow_state)
                prior_calls = max(
                    int(saved.get("model_calls", 0) or 0),
                    int((task.model_usage or {}).get("model_calls", 0) or 0),
                )
                task.status = "running"
                task.error_message = None
                task.progress = 84
                for ag in task.agent_executions:
                    if ag.agent_id == "verifier":
                        ag.status = "pending"
                        ag.message = "Resuming verification from preserved workflow state"

            await event_bus.publish(
                task_id,
                "task_status",
                {"task_id": task_id, "status": "running", "execution_mode": "live", "progress": 84},
            )
            await self._emit_log(
                task_id,
                "System",
                "info",
                "Resuming verification stage using preserved Planner/Research/Analysis/Executor outputs.",
            )

            resume_state: AgentState = {
                **saved,  # type: ignore[typeddict-item]
                "model_calls": prior_calls,
                "max_model_calls": settings.max_model_calls_per_task,
                "needs_revision": False,
                "cancelled": False,
                "error_message": None,
            }

            await self._run_graph_pipeline(
                task_id=task_id,
                initial_state=resume_state,
                cancel_event=cancel_event,
                started_at=started_at,
                entry_point="verifier",
            )
        except Exception as exc:
            logger.exception("Resume verification unexpected error for %s", task_id)
            await event_bus.publish(
                task_id,
                "failed",
                {"task_id": task_id, "status": "failed", "error_message": str(exc)},
            )

    async def _execute_resume_after_approval(self, task_id: str, cancel_event: asyncio.Event) -> None:
        settings = get_settings()
        started_at = utc_now()
        try:
            with db_session_scope() as db:
                task = db.get(Task, task_id)
                if not task or not task.workflow_state:
                    return
                saved = dict(task.workflow_state)
                prior_calls = max(
                    int(saved.get("model_calls", 0) or 0),
                    int((task.model_usage or {}).get("model_calls", 0) or 0),
                )
                task.status = "running"
                task.error_message = None

            _record_audit_log(task_id, "workflow_resumed", "System", task_id, risk_level="medium")
            await event_bus.publish(
                task_id,
                "workflow_resumed",
                {"task_id": task_id, "status": "running", "execution_mode": "live"},
            )
            await event_bus.publish(
                task_id,
                "task_status",
                {"task_id": task_id, "status": "running", "execution_mode": "live"},
            )
            await self._emit_log(
                task_id,
                "System",
                "info",
                "Resuming workflow directly at Executor from persisted checkpoint without repeating prior stages.",
            )

            resume_state: AgentState = {
                **saved,  # type: ignore[typeddict-item]
                "model_calls": prior_calls,
                "max_model_calls": settings.max_model_calls_per_task,
                "approval_granted": True,
                "requires_approval_pause": False,
                "cancelled": False,
                "error_message": None,
            }

            await self._run_graph_pipeline(
                task_id=task_id,
                initial_state=resume_state,
                cancel_event=cancel_event,
                started_at=started_at,
                entry_point="executor",
            )
        except Exception as exc:
            logger.exception("Resume after approval unexpected error for %s", task_id)
            await event_bus.publish(
                task_id,
                "failed",
                {"task_id": task_id, "status": "failed", "error_message": str(exc)},
            )


live_executor = LiveLangGraphExecutor()
