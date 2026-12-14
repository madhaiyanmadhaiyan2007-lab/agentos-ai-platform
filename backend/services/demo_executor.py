"""Backend-managed Demo Execution Engine (strictly separated from Phase 4 LangGraph/Gemini)."""

import asyncio
import uuid
from datetime import datetime, timezone
from typing import Dict, Optional

from database.models import (
    AgentExecution,
    ExecutionLog,
    GeneratedReport,
    Task,
    TaskAnalyticsSnapshot,
    UploadedFile,
)
from database.session import db_session_scope
from services.agent_registry import AGENT_CATALOG
from services.event_bus import event_bus
from services.logging_config import logger
from services.storage import write_demo_report_artifact


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _record_analytics_snapshot(db, task: Task) -> None:
    """Persist an analytics ledger record for terminal task state."""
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


class DemoTaskExecutor:
    """Coordinates simulated multi-agent task runs with persistent DB state and SSE events."""

    def __init__(self, step_delay_seconds: float = 0.75) -> None:
        self.step_delay_seconds = step_delay_seconds
        self._running_jobs: Dict[str, asyncio.Task[None]] = {}
        self._cancel_flags: Dict[str, asyncio.Event] = {}

    def start_task(self, task_id: str) -> None:
        """Schedule asynchronous demo execution for an existing DB task."""
        cancel_event = asyncio.Event()
        self._cancel_flags[task_id] = cancel_event
        job = asyncio.create_task(self._execute(task_id, cancel_event))
        self._running_jobs[task_id] = job
        job.add_done_callback(lambda _t: self._cleanup(task_id))

    def _cleanup(self, task_id: str) -> None:
        self._running_jobs.pop(task_id, None)
        self._cancel_flags.pop(task_id, None)

    async def request_cancel(self, task_id: str) -> bool:
        """Signal running task cancellation; returns True if an active job was signaled."""
        flag = self._cancel_flags.get(task_id)
        if flag is None:
            return False
        flag.set()
        return True

    async def _sleep_or_cancel(self, cancel_event: asyncio.Event, delay: float) -> bool:
        """Wait for delay or immediate cancellation. Returns True if cancelled."""
        try:
            await asyncio.wait_for(cancel_event.wait(), timeout=delay)
            return True
        except asyncio.TimeoutError:
            return cancel_event.is_set()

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

    async def _update_task_progress(self, task_id: str, progress: int, status: Optional[str] = None) -> None:
        with db_session_scope() as db:
            task = db.get(Task, task_id)
            if task:
                task.progress = progress
                if status is not None:
                    task.status = status
        await event_bus.publish(
            task_id,
            "progress",
            {"task_id": task_id, "progress": progress, "status": status or "running"},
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
            _record_analytics_snapshot(db, task)
        await self._emit_log(task_id, "System", "warning", f"Demo task {task_id} cancelled by operator.")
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

    async def _execute(self, task_id: str, cancel_event: asyncio.Event) -> None:
        started_at = utc_now()
        instruction = ""
        category = "Research"
        simulate_failure = False
        attached_filename: Optional[str] = None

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
                category = task.category
                simulate_failure = task.simulate_failure
                if task.upload_id:
                    upl = db.get(UploadedFile, task.upload_id)
                    if upl:
                        attached_filename = upl.original_filename

            await event_bus.publish(
                task_id,
                "task_status",
                {
                    "task_id": task_id,
                    "status": "running",
                    "execution_mode": "demo",
                    "progress": 5,
                    "started_at": started_at.isoformat(),
                },
            )
            await self._emit_log(
                task_id,
                "Planner",
                "info",
                f'[Demo Engine] Received task: "{instruction[:100]}"',
            )
            if attached_filename:
                await self._emit_log(
                    task_id,
                    "System",
                    "info",
                    f"Attached validated file: {attached_filename}",
                )

            stages = [
                ("planner", 20, "Parsing task intent & routing plan...", "Execution plan structured (4 stages)"),
                ("research", 42, "Simulating source retrieval step...", "Demo reference outline collected"),
                (
                    "analysis",
                    64,
                    f"Inspecting {attached_filename}..." if attached_filename else "Synthesizing demo observations...",
                    "Structured demo insights prepared",
                ),
                ("executor", 84, "Writing demo artifact draft to report storage...", "Demo report artifact stored"),
                ("verifier", 96, "Validating demo output schema...", "Demo schema verification passed"),
            ]

            for agent_id, target_progress, running_msg, done_msg in stages:
                if cancel_event.is_set():
                    await self._finalize_cancelled(task_id, started_at)
                    return

                stage_start = utc_now()
                await self._update_agent(task_id, agent_id, "running", running_msg, started_at=stage_start)

                if await self._sleep_or_cancel(cancel_event, self.step_delay_seconds):
                    await self._finalize_cancelled(task_id, started_at)
                    return

                # Support deterministic failure simulation for testing error paths
                if simulate_failure and agent_id == "analysis":
                    stage_end = utc_now()
                    dur_ms = int((stage_end - stage_start).total_seconds() * 1000)
                    await self._update_agent(
                        task_id,
                        agent_id,
                        "failed",
                        "Simulated validation threshold error (demo test)",
                        completed_at=stage_end,
                        duration_ms=dur_ms,
                    )
                    completed_at = utc_now()
                    total_dur = round((completed_at - started_at).total_seconds(), 2)
                    with db_session_scope() as db:
                        task = db.get(Task, task_id)
                        if task:
                            task.status = "failed"
                            task.error_message = "Simulated validation threshold error (demo test)."
                            task.completed_at = completed_at
                            task.duration_seconds = total_dur
                            for ag in task.agent_executions:
                                if ag.agent_id in {"executor", "verifier"}:
                                    ag.status = "idle"
                                    ag.message = "Skipped due to upstream failure"
                            _record_analytics_snapshot(db, task)
                    await self._emit_log(
                        task_id,
                        "Analysis",
                        "error",
                        "Simulated failure triggered for error-handling verification.",
                    )
                    await event_bus.publish(
                        task_id,
                        "failed",
                        {
                            "task_id": task_id,
                            "status": "failed",
                            "error_message": "Simulated validation threshold error (demo test).",
                            "duration_seconds": total_dur,
                        },
                    )
                    return

                stage_end = utc_now()
                dur_ms = int((stage_end - stage_start).total_seconds() * 1000)
                await self._update_agent(
                    task_id,
                    agent_id,
                    "completed",
                    done_msg,
                    completed_at=stage_end,
                    duration_ms=dur_ms,
                )
                await self._update_task_progress(task_id, target_progress)
                await self._emit_log(task_id, agent_id.capitalize(), "success", done_msg)

            # Persist demo report artifact file
            completed_at = utc_now()
            total_dur = round((completed_at - started_at).total_seconds(), 2)
            report_id = f"rpt_{uuid.uuid4().hex[:12]}"
            title = f"{category} Brief (Demo Preview)"
            summary = (
                f"Deterministic portfolio demo workflow completed for '{instruction}'. "
                "Sign in as an authorized administrator with Live AI enabled for real Gemini synthesis and dynamically generated PDF reports."
            )
            sections = [
                {"heading": "Task Instruction", "content": instruction},
                {
                    "heading": "Execution Context",
                    "content": (
                        f"Processed attached file '{attached_filename}'."
                        if attached_filename
                        else "Executed without external file attachment in deterministic Demo Mode."
                    ),
                },
                {
                    "heading": "Verification Note",
                    "content": "Completed by DemoTaskExecutor with persistent database telemetry and synthetic preview output. Enable Live AI Mode (Admin only) for dynamic Gemini reasoning.",
                },
            ]
            file_name, size_bytes = write_demo_report_artifact(
                report_id=report_id,
                task_id=task_id,
                title=title,
                category=category,
                summary=summary,
                sections=sections,
            )

            with db_session_scope() as db:
                task = db.get(Task, task_id)
                if task:
                    task.status = "completed"
                    task.progress = 100
                    task.completed_at = completed_at
                    task.duration_seconds = total_dur
                    task.result_summary = summary
                    task.result_payload = {"report_id": report_id, "execution_mode": "demo"}
                    db.add(
                        GeneratedReport(
                            id=report_id,
                            owner_id=task.owner_id,
                            tenant_id=task.tenant_id,
                            task_id=task_id,
                            title=title,
                            category=category,
                            format="Markdown (Demo)",
                            file_name=file_name,
                            summary=summary,
                            sections=sections,
                            is_demo=True,
                            size_bytes=size_bytes,
                            created_at=completed_at,
                        )
                    )
                    _record_analytics_snapshot(db, task)

            await self._emit_log(
                task_id,
                "Verifier",
                "success",
                f"Demo execution {task_id} completed in {total_dur}s. Artifact {report_id} saved.",
            )
            await event_bus.publish(
                task_id,
                "completed",
                {
                    "task_id": task_id,
                    "status": "completed",
                    "progress": 100,
                    "duration_seconds": total_dur,
                    "report_id": report_id,
                },
            )
        except Exception as exc:
            logger.exception("DemoTaskExecutor error for task %s", task_id)
            completed_at = utc_now()
            total_dur = round((completed_at - started_at).total_seconds(), 2)
            with db_session_scope() as db:
                task = db.get(Task, task_id)
                if task:
                    task.status = "failed"
                    task.error_message = "Internal execution engine error."
                    task.completed_at = completed_at
                    task.duration_seconds = total_dur
                    _record_analytics_snapshot(db, task)
            await event_bus.publish(
                task_id,
                "failed",
                {"task_id": task_id, "status": "failed", "error_message": str(exc)},
            )


def create_initial_agent_rows(task_id: str) -> list[AgentExecution]:
    """Build initial pending AgentExecution rows for the 5 specialized agents."""
    return [
        AgentExecution(
            task_id=task_id,
            agent_id=item["id"],
            agent_name=item["name"],
            step_order=idx + 1,
            status="pending",
            message="Queued for demo execution",
        )
        for idx, item in enumerate(AGENT_CATALOG)
    ]


demo_executor = DemoTaskExecutor()
