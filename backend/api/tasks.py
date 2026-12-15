"""Task creation, inspection, cancellation, approval, and SSE streaming routes."""

import asyncio
import json
import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy import desc
from sqlalchemy.orm import Session, defer, selectinload

from api.governance import apply_approval_decision
from config import get_settings
from database import session as db_session
from database.models import ApprovalRequest, AuditLog, ExecutionLog, Task, UploadedFile, User
from database.session import get_db
from models.schemas import (
    AgentExecutionOut,
    ApprovalRequestOut,
    AuditLogOut,
    ExecutionLogOut,
    ReportSummaryOut,
    TaskApprovalRequest,
    TaskCancelResponse,
    TaskCreateRequest,
    TaskDetailOut,
    TaskListResponse,
    TaskOut,
    ToolExecutionOut,
    UploadOut,
)
from services.auth import assert_resource_access, get_current_user, require_roles
from services.demo_executor import create_initial_agent_rows, demo_executor
from services.quota_service import consume_daily_live_quota, get_daily_live_quota_status
from services.event_bus import event_bus
from services.live_executor import live_executor
from services.logging_config import logger

router = APIRouter(prefix="/api/tasks", tags=["tasks"])


def _task_to_out(task: Task) -> TaskOut:
    wf = task.workflow_state or {}
    draft = wf.get("draft_output")
    draft_out = None
    if isinstance(draft, dict):
        draft_out = dict(draft)
        raw_arts = wf.get("generated_artifacts") or []
        draft_out["artifacts"] = [
            {
                "id": a.get("id"),
                "format": a.get("format"),
                "file_name": a.get("file_name"),
                "size_bytes": a.get("size_bytes"),
                "title": a.get("title"),
                "download_url": f"/api/tasks/{task.id}/draft-artifacts/{a.get('id')}/download",
            }
            for a in raw_arts
            if isinstance(a, dict) and a.get("id") and a.get("file_name")
        ]
    prior_calls = max(
        int(wf.get("model_calls", 0) or 0),
        int((task.model_usage or {}).get("model_calls", 0) or 0),
    )
    can_resume = bool(
        task.status == "failed"
        and task.execution_mode == "live"
        and isinstance(draft, dict)
        and draft.get("title")
        and prior_calls < get_settings().max_model_calls_per_task
    )
    return TaskOut(
        id=task.id,
        instruction=task.instruction,
        category=task.category,
        status=task.status,
        execution_mode=task.execution_mode,
        progress=task.progress,
        upload_id=task.upload_id,
        attached_file_name=task.upload.original_filename if task.upload else None,
        attached_file_size=task.upload.size_bytes if task.upload else None,
        human_approval_required=task.human_approval_required,
        selected_agents=task.selected_agents,
        selected_tools=task.selected_tools,
        research_sources=task.research_sources,
        analysis_results=task.analysis_results,
        charts_metadata=task.charts_metadata,
        verification_result=task.verification_result,
        model_usage=task.model_usage,
        approval_reason=task.approval_reason,
        can_resume_verification=can_resume,
        draft_preview=draft_out,
        result_summary=task.result_summary,
        error_message=task.error_message,
        created_at=task.created_at,
        started_at=task.started_at,
        completed_at=task.completed_at,
        duration_seconds=task.duration_seconds,
    )


def _task_to_detail(task: Task) -> TaskDetailOut:
    reports = [
        ReportSummaryOut(
            id=r.id,
            task_id=r.task_id,
            title=r.title,
            category=r.category,
            format=r.format,
            file_name=r.file_name,
            summary=r.summary,
            sections=r.sections,
            is_demo=r.is_demo,
            is_unverified="[Unverified Draft]" in (r.title or ""),
            size_bytes=r.size_bytes,
            created_at=r.created_at,
            download_url=f"/api/reports/{r.id}/download",
        )
        for r in task.reports
    ]
    base = _task_to_out(task).model_dump()
    return TaskDetailOut(
        **base,
        result_payload=task.result_payload,
        agent_executions=[AgentExecutionOut.model_validate(a) for a in task.agent_executions],
        tool_executions=[ToolExecutionOut.model_validate(te) for te in task.tool_executions],
        approvals=[ApprovalRequestOut.model_validate(ap) for ap in task.approvals],
        audit_logs=[AuditLogOut.model_validate(al) for al in task.audit_logs],
        logs=[ExecutionLogOut.model_validate(l) for l in task.logs],
        reports=reports,
        upload=UploadOut.model_validate(task.upload) if task.upload else None,
    )


@router.post("", response_model=TaskDetailOut, status_code=status.HTTP_201_CREATED)
async def create_task(
    payload: TaskCreateRequest,
    current_user: User = Depends(require_roles("admin", "operator")),
    db: Session = Depends(get_db),
) -> TaskDetailOut:
    """Create a persistent task record owned by the authenticated user and launch execution."""
    settings = get_settings()
    resolved_mode = payload.execution_mode or ("demo" if settings.is_demo_mode else "live")

    if resolved_mode == "live":
        if settings.live_ai_admin_only and current_user.role != "admin":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Live Gemini AI execution is restricted to authorized administrator accounts.",
            )
        if not settings.has_gemini_key:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Live AI mode requested, but GEMINI_API_KEY is not configured.",
            )

    if payload.upload_id:
        upload = db.get(UploadedFile, payload.upload_id)
        if upload is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Referenced upload '{payload.upload_id}' not found.",
            )
        assert_resource_access(
            current_user,
            owner_id=upload.owner_id,
            tenant_id=upload.tenant_id,
            allow_legacy_unowned=True,
            resource_label="upload",
        )

    if resolved_mode == "live":
        allowed, used_today, _ = consume_daily_live_quota(db, settings.max_live_tasks_per_day)
        if not allowed:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=(
                    f"Daily live AI task quota reached ({used_today}/{settings.max_live_tasks_per_day} tasks used today UTC). "
                    "Use Demo Mode or retry tomorrow UTC."
                ),
            )

    year = datetime.now(timezone.utc).year
    prefix = "DEMO" if resolved_mode == "demo" else "AGT"
    task_id = f"{prefix}-{year}-{uuid.uuid4().hex[:6].upper()}"

    task = Task(
        id=task_id,
        owner_id=current_user.id,
        tenant_id=current_user.tenant_id,
        instruction=payload.instruction,
        category=payload.category,
        status="pending",
        execution_mode=resolved_mode,
        progress=0,
        upload_id=payload.upload_id,
        human_approval_required=payload.human_approval_required,
        simulate_failure=payload.simulate_failure if resolved_mode == "demo" else False,
    )
    db.add(task)
    db.flush()

    for agent_row in create_initial_agent_rows(task_id):
        if resolved_mode == "live":
            agent_row.message = "Queued for LangGraph execution"
        db.add(agent_row)

    db.add(
        ExecutionLog(
            task_id=task_id,
            agent="System",
            level="info",
            message=(
                f"Task {task_id} queued in Live AI Mode ({settings.gemini_model})."
                if resolved_mode == "live"
                else f"Task {task_id} queued in Demo Mode."
            ),
        )
    )
    db.commit()

    created = (
        db.query(Task)
        .options(
            selectinload(Task.agent_executions),
            selectinload(Task.tool_executions),
            selectinload(Task.approvals),
            selectinload(Task.audit_logs),
            selectinload(Task.logs),
            selectinload(Task.reports),
            selectinload(Task.upload),
        )
        .filter(Task.id == task_id)
        .one()
    )

    logger.info("Created task %s (category=%s, mode=%s)", task_id, payload.category, resolved_mode)
    if resolved_mode == "live":
        live_executor.start_task(task_id)
    else:
        demo_executor.start_task(task_id)
    return _task_to_detail(created)


@router.get("", response_model=TaskListResponse)
def list_tasks(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    category: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None, max_length=200),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TaskListResponse:
    """List persisted tasks scoped to user tenant & ownership ordered newest first."""
    query = (
        db.query(Task)
        .options(selectinload(Task.upload), defer(Task.result_payload))
        .filter(Task.tenant_id == current_user.tenant_id)
    )
    if current_user.role != "admin":
        query = query.filter((Task.owner_id == current_user.id) | (Task.owner_id.is_(None)))
    if status_filter and status_filter != "all":
        query = query.filter(Task.status == status_filter)
    if category and category != "all":
        query = query.filter(Task.category == category)
    if search and search.strip():
        term = f"%{search.strip()}%"
        query = query.filter((Task.instruction.ilike(term)) | (Task.id.ilike(term)))

    total = query.count()
    rows = query.order_by(desc(Task.created_at)).offset(offset).limit(limit).all()
    return TaskListResponse(tasks=[_task_to_out(t) for t in rows], total=total)


@router.get("/quota")
def get_live_quota(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Return daily live AI quota status and per-user live execution authorization."""
    settings = get_settings()
    quota = get_daily_live_quota_status(db, settings.max_live_tasks_per_day)
    can_run_live = bool(
        settings.has_gemini_key
        and (current_user.role == "admin" or (not settings.live_ai_admin_only and current_user.role == "operator"))
    )
    return {
        **quota,
        "max_model_calls_per_task": settings.max_model_calls_per_task,
        "live_ai_admin_only": settings.live_ai_admin_only,
        "live_ai_authorized": can_run_live,
    }


@router.get("/{task_id}", response_model=TaskDetailOut)
def get_task(
    task_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TaskDetailOut:
    """Retrieve complete task execution state, agent statuses, logs, and reports."""
    task = (
        db.query(Task)
        .options(
            selectinload(Task.agent_executions),
            selectinload(Task.tool_executions),
            selectinload(Task.approvals),
            selectinload(Task.audit_logs),
            selectinload(Task.logs),
            selectinload(Task.reports),
            selectinload(Task.upload),
        )
        .filter(Task.id == task_id)
        .first()
    )
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found.")
    assert_resource_access(
        current_user,
        owner_id=task.owner_id,
        tenant_id=task.tenant_id,
        allow_legacy_unowned=True,
        resource_label="task",
    )
    return _task_to_detail(task)


@router.post("/{task_id}/resume-verification")
async def resume_task_verification(
    task_id: str,
    current_user: User = Depends(require_roles("admin", "operator")),
    db: Session = Depends(get_db),
) -> dict:
    """Safely resume verification on a failed live task with preserved workflow outputs."""
    settings = get_settings()
    task = db.get(Task, task_id)
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found.")
    assert_resource_access(
        current_user,
        owner_id=task.owner_id,
        tenant_id=task.tenant_id,
        allow_legacy_unowned=False,
        resource_label="task",
    )
    if task.execution_mode != "live":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Verification resume is only supported for live AI tasks.",
        )
    if settings.live_ai_admin_only and current_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Live Gemini AI verification resume is restricted to authorized administrator accounts.",
        )
    if not settings.has_gemini_key:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="GEMINI_API_KEY is not configured.",
        )
    if task.status != "failed":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Task '{task_id}' cannot resume verification from status '{task.status}'.",
        )
    wf = task.workflow_state or {}
    prior_calls = max(
        int(wf.get("model_calls", 0) or 0),
        int((task.model_usage or {}).get("model_calls", 0) or 0),
    )
    if prior_calls >= settings.max_model_calls_per_task:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Per-task model call limit reached ({prior_calls}/{settings.max_model_calls_per_task} calls).",
        )
    if not isinstance(wf.get("draft_output"), dict):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No preserved Executor draft output found to verify.",
        )
    if live_executor.is_task_running(task_id):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Task '{task_id}' is already running.",
        )

    live_executor.start_resume_verification(task_id)
    return {
        "task_id": task_id,
        "status": "running",
        "message": "Resuming verification from preserved workflow state.",
    }


@router.get("/{task_id}/draft-artifacts/{report_id}/download")
def download_draft_artifact(
    task_id: str,
    report_id: str,
    inline: bool = False,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Stream a preserved unverified draft PDF/Excel artifact belonging to an authorized task."""
    from api.reports import build_report_file_response

    task = db.get(Task, task_id)
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found.")
    assert_resource_access(
        current_user,
        owner_id=task.owner_id,
        tenant_id=task.tenant_id,
        allow_legacy_unowned=True,
        resource_label="task draft artifact",
    )
    wf = task.workflow_state or {}
    raw_arts = wf.get("generated_artifacts") or []
    match = next(
        (a for a in raw_arts if isinstance(a, dict) and a.get("id") == report_id and a.get("file_name")),
        None,
    )
    if match is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Draft artifact not found.")
    return build_report_file_response(str(match["file_name"]), inline=inline)


@router.post("/{task_id}/approve")
async def approve_task(
    task_id: str,
    payload: TaskApprovalRequest,
    current_user: User = Depends(require_roles("admin", "operator")),
    db: Session = Depends(get_db),
) -> dict:
    """Approve or reject a task paused at a human-in-the-loop checkpoint."""
    task = db.get(Task, task_id)
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found.")
    assert_resource_access(
        current_user,
        owner_id=task.owner_id,
        tenant_id=task.tenant_id,
        allow_legacy_unowned=False,
        resource_label="task",
    )
    if task.status != "awaiting_approval":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Task '{task_id}' is not awaiting approval (status={task.status}).",
        )

    pending_apr = (
        db.query(ApprovalRequest)
        .filter(ApprovalRequest.task_id == task_id, ApprovalRequest.status == "pending")
        .order_by(desc(ApprovalRequest.created_at))
        .first()
    )
    if pending_apr is not None:
        updated = await apply_approval_decision(
            db,
            pending_apr,
            approved=payload.approved,
            note=payload.note,
            decided_by=current_user.display_name or current_user.email,
        )
        return {
            "task_id": task_id,
            "approval_id": updated.id,
            "approved": payload.approved,
            "message": "Approval decision recorded.",
        }

    latest_apr = (
        db.query(ApprovalRequest)
        .filter(ApprovalRequest.task_id == task_id)
        .order_by(desc(ApprovalRequest.created_at))
        .first()
    )
    if latest_apr is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Duplicate approval submission rejected: request is already '{latest_apr.status}'.",
        )

    resolved = await live_executor.resolve_approval(
        task_id, payload.approved, payload.note, decided_by=current_user.display_name or current_user.email
    )
    if not resolved:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No pending approval checkpoint found for this task.",
        )
    return {
        "task_id": task_id,
        "approved": payload.approved,
        "message": "Approval decision recorded.",
    }


@router.post("/{task_id}/cancel", response_model=TaskCancelResponse)
async def cancel_task(
    task_id: str,
    current_user: User = Depends(require_roles("admin", "operator")),
    db: Session = Depends(get_db),
) -> TaskCancelResponse:
    """Request cancellation of a pending, running, or awaiting_approval task."""
    task = db.get(Task, task_id)
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found.")
    assert_resource_access(
        current_user,
        owner_id=task.owner_id,
        tenant_id=task.tenant_id,
        allow_legacy_unowned=False,
        resource_label="task",
    )

    if task.status in {"completed", "failed", "cancelled"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Task '{task_id}' is already in terminal state '{task.status}'.",
        )

    signaled = False
    if task.execution_mode == "live":
        signaled = await live_executor.request_cancel(task_id)
    else:
        signaled = await demo_executor.request_cancel(task_id)

    if not signaled:
        now = datetime.now(timezone.utc)
        task.status = "cancelled"
        task.completed_at = now
        for ag in task.agent_executions:
            if ag.status in {"pending", "running"}:
                ag.status = "cancelled"
                ag.message = "Cancelled by operator"
                ag.completed_at = now
        db.add(
            ExecutionLog(
                task_id=task_id,
                agent="System",
                level="warning",
                message=f"Task {task_id} cancelled before worker start.",
            )
        )
        db.commit()
        await event_bus.publish(
            task_id,
            "cancelled",
            {"task_id": task_id, "status": "cancelled", "completed_at": now.isoformat()},
        )

    return TaskCancelResponse(
        task_id=task_id,
        status="cancelled",
        message="Cancellation requested.",
    )


def _format_sse(event_name: str, payload: dict) -> str:
    return f"event: {event_name}\ndata: {json.dumps(payload)}\n\n"


@router.get("/{task_id}/events")
async def stream_task_events(
    task_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
) -> StreamingResponse:
    """Stream real-time Server-Sent Events (SSE) for authorized task progress, logs, and agent states."""
    with db_session.SessionLocal() as db:
        task_meta = db.query(Task.id, Task.owner_id, Task.tenant_id).filter(Task.id == task_id).first()
    if task_meta is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found.")
    assert_resource_access(
        current_user,
        owner_id=task_meta[1],
        tenant_id=task_meta[2],
        allow_legacy_unowned=True,
        resource_label="task",
    )

    async def event_generator():
        queue, sticky_events = event_bus.subscribe_with_sticky(task_id)
        try:
            with db_session.SessionLocal() as db:
                task = (
                    db.query(Task)
                    .options(
                        selectinload(Task.agent_executions),
                        selectinload(Task.tool_executions),
                        selectinload(Task.logs),
                        selectinload(Task.reports),
                        selectinload(Task.upload),
                    )
                    .filter(Task.id == task_id)
                    .first()
                )
                if task is None:
                    yield _format_sse("error", {"detail": "Task not found."})
                    return

                snapshot = _task_to_detail(task).model_dump(mode="json")
                yield _format_sse("snapshot", snapshot)

                if task.status not in {"completed", "failed", "cancelled"}:
                    if "tool_discovered" in sticky_events:
                        yield _format_sse("tool_discovered", sticky_events["tool_discovered"])
                    if task.selected_tools:
                        for tool_name in task.selected_tools:
                            yield _format_sse("tool_selected", {"task_id": task.id, "tool_name": tool_name})

                if task.status == "awaiting_approval":
                    pending_aprs = [a for a in task.approvals if a.status == "pending"]
                    if pending_aprs:
                        ap_data = ApprovalRequestOut.model_validate(pending_aprs[-1]).model_dump(mode="json")
                        ap_data["reason"] = pending_aprs[-1].purpose
                        yield _format_sse("approval_requested", ap_data)

                if task.status in {"completed", "failed", "cancelled"}:
                    yield _format_sse(
                        task.status,
                        {
                            "task_id": task.id,
                            "status": task.status,
                            "progress": task.progress,
                            "duration_seconds": task.duration_seconds,
                        },
                    )
                    return

            keepalive_sec = max(1.0, float(get_settings().sse_keepalive_seconds or 15.0))
            while True:
                if await request.is_disconnected():
                    break
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=keepalive_sec)
                    yield _format_sse(item["event"], item["data"])
                    if item["event"] in {"completed", "failed", "cancelled"}:
                        break
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
                    yield _format_sse("ping", {"task_id": task_id})
        finally:
            event_bus.unsubscribe(task_id, queue)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
