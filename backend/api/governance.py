"""Governance endpoints: MCP status/discovery, tool execution history, HITL approvals, and audit logs."""

from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import desc, update
from sqlalchemy.orm import Session

from database.models import AgentExecution, ApprovalRequest, AuditLog, ExecutionLog, Task, ToolExecution, User
from database.session import get_db
from models.schemas import (
    ApprovalDecisionRequest,
    ApprovalListResponse,
    ApprovalRequestOut,
    AuditLogListResponse,
    AuditLogOut,
    MCPStatusOut,
    ToolExecutionOut,
)
from services.auth import assert_resource_access, get_current_user, require_roles
from services.event_bus import event_bus
from services.live_executor import _record_analytics_snapshot, _record_audit_log, live_executor
from services.mcp_service import mcp_service

router = APIRouter(prefix="/api", tags=["governance"])


@router.get("/mcp/status", response_model=MCPStatusOut)
def get_mcp_status(_current_user: User = Depends(get_current_user)) -> MCPStatusOut:
    """Return current Model Context Protocol (MCP) server status, discovered tools, and fallback state."""
    return MCPStatusOut(**mcp_service.get_status())


@router.post("/mcp/discover", response_model=MCPStatusOut)
async def discover_mcp_tools(
    current_user: User = Depends(require_roles("admin", "operator")),
) -> MCPStatusOut:
    """Connect to configured MCP server, run tool discovery, and record audit trail."""
    status_payload = await mcp_service.discover_tools()
    _record_audit_log(
        None,
        "mcp_discovery",
        current_user.email,
        status_payload.get("server_name", "agentos-mcp-server"),
        risk_level="low",
        owner_id=current_user.id,
        tenant_id=current_user.tenant_id,
        details={
            "enabled": status_payload.get("enabled"),
            "connected": status_payload.get("connected"),
            "tools": [t["name"] for t in (status_payload.get("discovered_tools") or [])],
            "latency_ms": status_payload.get("last_latency_ms"),
            "error": status_payload.get("last_error"),
        },
    )
    return MCPStatusOut(**status_payload)


@router.get("/tools/history")
def list_tool_execution_history(
    task_id: Optional[str] = Query(default=None),
    tool_name: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """List persisted tool execution history scoped to user tenant & ownership."""
    query = (
        db.query(ToolExecution)
        .join(Task, ToolExecution.task_id == Task.id)
        .filter(Task.tenant_id == current_user.tenant_id)
    )
    if current_user.role != "admin":
        query = query.filter((Task.owner_id == current_user.id) | (Task.owner_id.is_(None)))
    if task_id:
        query = query.filter(ToolExecution.task_id == task_id)
    if tool_name:
        query = query.filter(ToolExecution.tool_name == tool_name)
    total = query.count()
    rows = query.order_by(desc(ToolExecution.id)).limit(limit).all()
    items = []
    for row in rows:
        out = ToolExecutionOut.model_validate(row).model_dump(mode="json")
        out["task_id"] = row.task_id
        items.append(out)
    return {"executions": items, "total": total}


@router.get("/approvals", response_model=ApprovalListResponse)
def list_approvals(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    task_id: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ApprovalListResponse:
    """List persistent Human-in-the-Loop approval requests scoped to tenant & ownership."""
    base_query = db.query(ApprovalRequest).filter(ApprovalRequest.tenant_id == current_user.tenant_id)
    if current_user.role != "admin":
        base_query = base_query.filter(
            (ApprovalRequest.owner_id == current_user.id) | (ApprovalRequest.owner_id.is_(None))
        )
    pending_count = base_query.filter(ApprovalRequest.status == "pending").count()
    query = base_query
    if status_filter and status_filter != "all":
        query = query.filter(ApprovalRequest.status == status_filter)
    if task_id:
        query = query.filter(ApprovalRequest.task_id == task_id)
    total = query.count()
    rows = query.order_by(desc(ApprovalRequest.created_at)).limit(limit).all()
    return ApprovalListResponse(
        approvals=[ApprovalRequestOut.model_validate(r) for r in rows],
        pending_count=pending_count,
        total=total,
    )


async def apply_approval_decision(
    db: Session,
    approval: ApprovalRequest,
    *,
    approved: bool,
    note: str = "",
    decided_by: str = "Operator",
) -> ApprovalRequest:
    """Atomically record a single approval/rejection decision (rejecting duplicates) and resume/halt workflow."""
    now = datetime.now(timezone.utc)
    if approval.expires_at is not None:
        exp = approval.expires_at
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        if exp < now and approval.status == "pending":
            db.execute(
                update(ApprovalRequest)
                .where(ApprovalRequest.id == approval.id, ApprovalRequest.status == "pending")
                .values(status="timed_out", decided_at=now, decided_by="System", decision_note="Expired before decision")
            )
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Approval request has already expired.",
            )

    new_status = "approved" if approved else "rejected"
    result = db.execute(
        update(ApprovalRequest)
        .where(ApprovalRequest.id == approval.id, ApprovalRequest.status == "pending")
        .values(
            status=new_status,
            decision_note=note,
            decided_by=decided_by,
            decided_at=now,
        )
    )
    db.commit()

    if result.rowcount == 0:
        db.refresh(approval)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Duplicate approval submission rejected: request is already '{approval.status}'.",
        )

    db.refresh(approval)
    task = db.get(Task, approval.task_id)
    _record_audit_log(
        approval.task_id,
        "approval_granted" if approved else "approval_rejected",
        decided_by,
        approval.id,
        risk_level=approval.risk_level,
        details={
            "action_name": approval.action_name,
            "tool_name": approval.tool_name,
            "note": note,
        },
    )

    if live_executor.has_active_gate(approval.task_id):
        await live_executor.resolve_approval(approval.task_id, approved, note, decided_by=decided_by)
        return approval

    # Recover or finalize persisted task when no in-memory gate holds the coroutine
    if task is not None and task.status == "awaiting_approval":
        if approved and task.workflow_state:
            db.add(
                ExecutionLog(
                    task_id=task.id,
                    agent=decided_by,
                    level="success",
                    message=f"Operator approved checkpoint {approval.id}. Resuming persisted workflow.",
                )
            )
            db.commit()
            live_executor.start_resume_after_approval(task.id)
        else:
            task.status = "cancelled"
            task.completed_at = now
            task.error_message = note or "Rejected by operator at approval checkpoint."
            for ag in task.agent_executions:
                if ag.status in {"pending", "running"}:
                    ag.status = "cancelled"
                    ag.message = "Stopped: approval rejected"
                    ag.completed_at = now
            _record_analytics_snapshot(db, task)
            db.add(
                ExecutionLog(
                    task_id=task.id,
                    agent=decided_by,
                    level="warning",
                    message=f"Operator rejected checkpoint {approval.id}. Action prevented.",
                )
            )
            db.commit()
            await event_bus.publish(
                task.id,
                "approval_rejected",
                {"task_id": task.id, "approval_id": approval.id, "status": "rejected", "note": note},
            )
            await event_bus.publish(
                task.id,
                "cancelled",
                {"task_id": task.id, "status": "cancelled", "completed_at": now.isoformat()},
            )

    return approval


@router.post("/approvals/{approval_id}/decide", response_model=ApprovalRequestOut)
async def decide_approval(
    approval_id: str,
    payload: ApprovalDecisionRequest,
    current_user: User = Depends(require_roles("admin", "operator")),
    db: Session = Depends(get_db),
) -> ApprovalRequestOut:
    """Approve or reject a pending HITL approval request (enforcing ownership and duplicate rejection)."""
    approval = db.get(ApprovalRequest, approval_id)
    if approval is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Approval request not found.")
    assert_resource_access(
        current_user,
        owner_id=approval.owner_id,
        tenant_id=approval.tenant_id,
        allow_legacy_unowned=False,
        resource_label="approval request",
    )
    updated = await apply_approval_decision(
        db,
        approval,
        approved=payload.approved,
        note=payload.note,
        decided_by=current_user.display_name or current_user.email,
    )
    return ApprovalRequestOut.model_validate(updated)


@router.get("/audit-logs", response_model=AuditLogListResponse)
def list_audit_logs(
    task_id: Optional[str] = Query(default=None),
    event_type: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    current_user: User = Depends(require_roles("admin", "operator")),
    db: Session = Depends(get_db),
) -> AuditLogListResponse:
    """Return persistent security & governance audit logs (Admin sees tenant-wide; Operator sees own)."""
    query = db.query(AuditLog).filter(AuditLog.tenant_id == current_user.tenant_id)
    if current_user.role != "admin":
        query = query.filter(AuditLog.owner_id == current_user.id)
    if task_id:
        query = query.filter(AuditLog.task_id == task_id)
    if event_type:
        query = query.filter(AuditLog.event_type == event_type)
    total = query.count()
    rows = query.order_by(desc(AuditLog.id)).limit(limit).all()
    return AuditLogListResponse(
        logs=[AuditLogOut.model_validate(r) for r in rows],
        total=total,
    )
