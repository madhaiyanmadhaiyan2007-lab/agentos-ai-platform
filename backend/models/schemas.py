"""Pydantic v2 request and response schemas for AgentOS API."""

from datetime import datetime
import re
from typing import Any, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

TaskCategory = Literal["Research", "Data Analysis", "Report Generation", "Project Planning"]
TaskStatus = Literal["pending", "running", "awaiting_approval", "completed", "failed", "cancelled"]
ExecutionMode = Literal["demo", "live"]
UserRole = Literal["admin", "operator", "viewer"]
SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{3,64}$")
SAFE_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class TaskCreateRequest(BaseModel):
    """Request payload for creating a new task execution."""

    instruction: str = Field(..., min_length=3, max_length=4000, description="Natural-language task prompt")
    category: TaskCategory = Field(default="Research")
    upload_id: Optional[str] = Field(default=None, max_length=64)
    human_approval_required: bool = Field(default=True)
    simulate_failure: bool = Field(default=False)
    execution_mode: Optional[ExecutionMode] = Field(default=None)

    @field_validator("instruction")
    @classmethod
    def strip_and_validate_instruction(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 3:
            raise ValueError("Task instruction must contain at least 3 non-whitespace characters.")
        return cleaned

    @field_validator("upload_id")
    @classmethod
    def validate_upload_id(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = v.strip()
        if not cleaned:
            return None
        if not SAFE_ID_RE.match(cleaned):
            raise ValueError("Invalid upload_id format.")
        return cleaned


class TaskApprovalRequest(BaseModel):
    """Operator decision for human-in-the-loop approval checkpoint."""

    approved: bool
    note: str = Field(default="", max_length=500)


class AgentExecutionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    agent_id: str
    agent_name: str
    step_order: int
    status: str
    message: str
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    duration_ms: Optional[int] = None


class ToolExecutionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tool_name: str
    status: str
    transport: str = "local"
    risk_level: str = "low"
    approval_status: Optional[str] = None
    duration_ms: Optional[int] = None
    input_summary: Optional[str] = None
    output_summary: Optional[str] = None
    error_message: Optional[str] = None
    created_at: datetime
    completed_at: Optional[datetime] = None


class ApprovalRequestOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    task_id: str
    action_name: str
    tool_name: Optional[str] = None
    purpose: str
    parameters: Optional[dict[str, Any]] = None
    risk_level: str
    status: str
    decision_note: Optional[str] = None
    decided_by: Optional[str] = None
    expires_at: Optional[datetime] = None
    created_at: datetime
    decided_at: Optional[datetime] = None


class ApprovalListResponse(BaseModel):
    approvals: List[ApprovalRequestOut]
    pending_count: int
    total: int


class ApprovalDecisionRequest(BaseModel):
    approved: bool
    note: str = Field(default="", max_length=500)
    decided_by: str = Field(default="Operator", max_length=64)


class AuditLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    task_id: Optional[str] = None
    event_type: str
    actor: str
    target: str
    risk_level: str
    details: Optional[dict[str, Any]] = None
    created_at: datetime


class AuditLogListResponse(BaseModel):
    logs: List[AuditLogOut]
    total: int


class MCPStatusOut(BaseModel):
    enabled: bool
    connected: bool
    status: str
    transport: str
    server_name: str
    allowed_servers: List[str]
    discovered_tools_count: int
    discovered_tools: List[dict[str, Any]] = Field(default_factory=list)
    last_discovered_at: Optional[str] = None
    last_latency_ms: Optional[int] = None
    last_error: Optional[str] = None
    fallback_active: bool
    note: str


class ExecutionLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    agent: str
    level: str
    message: str
    created_at: datetime


class UploadOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    original_filename: str
    content_type: str
    extension: str
    size_bytes: int
    sha256: str
    preview_lines: Optional[List[str]] = None
    created_at: datetime


class ReportSummaryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    task_id: str
    title: str
    category: str
    format: str
    file_name: str
    summary: str
    sections: List[dict[str, str]]
    is_demo: bool
    is_unverified: bool = False
    size_bytes: int
    created_at: datetime
    download_url: Optional[str] = None


class TaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    instruction: str
    category: str
    status: str
    execution_mode: str
    progress: int
    upload_id: Optional[str] = None
    attached_file_name: Optional[str] = None
    attached_file_size: Optional[int] = None
    human_approval_required: bool
    selected_agents: Optional[List[str]] = None
    selected_tools: Optional[List[str]] = None
    research_sources: Optional[List[dict[str, Any]]] = None
    analysis_results: Optional[dict[str, Any]] = None
    charts_metadata: Optional[List[dict[str, Any]]] = None
    verification_result: Optional[dict[str, Any]] = None
    model_usage: Optional[dict[str, Any]] = None
    approval_reason: Optional[str] = None
    can_resume_verification: bool = False
    draft_preview: Optional[dict[str, Any]] = None
    result_summary: Optional[str] = None
    error_message: Optional[str] = None
    created_at: datetime
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    duration_seconds: Optional[float] = None


class TaskDetailOut(TaskOut):
    result_payload: Optional[dict[str, Any]] = None
    agent_executions: List[AgentExecutionOut] = Field(default_factory=list)
    tool_executions: List[ToolExecutionOut] = Field(default_factory=list)
    approvals: List[ApprovalRequestOut] = Field(default_factory=list)
    audit_logs: List[AuditLogOut] = Field(default_factory=list)
    logs: List[ExecutionLogOut] = Field(default_factory=list)
    reports: List[ReportSummaryOut] = Field(default_factory=list)
    upload: Optional[UploadOut] = None


class TaskListResponse(BaseModel):
    tasks: List[TaskOut]
    total: int


class TaskCancelResponse(BaseModel):
    task_id: str
    status: str
    message: str


class AgentDefinitionOut(BaseModel):
    id: str
    name: str
    short_name: str
    role: str
    description: str
    capabilities: List[str]
    allowed_tools: List[str]
    accent_color: str
    implementation_status: str
    live_ai_enabled: bool


class AgentRegistryResponse(BaseModel):
    agents: List[AgentDefinitionOut]
    execution_mode: ExecutionMode
    note: str


class DailyMetricPoint(BaseModel):
    date: str
    day: str
    demo_tasks: int
    live_tasks: int
    total_tasks: int


class CategoryMetricPoint(BaseModel):
    category: str
    demo_count: int
    live_count: int
    total_count: int


class AnalyticsOut(BaseModel):
    total_agents: int
    total_tasks: int
    demo_tasks: int
    live_tasks: int
    running_tasks: int
    completed_tasks: int
    failed_tasks: int
    cancelled_tasks: int
    avg_execution_seconds: Optional[float] = None
    success_rate: Optional[float] = None
    daily_counts: List[DailyMetricPoint]
    category_distribution: List[CategoryMetricPoint]


class UploadListResponse(BaseModel):
    uploads: List[UploadOut]
    total: int


class ReportListResponse(BaseModel):
    reports: List[ReportSummaryOut]
    total: int


class HealthResponse(BaseModel):
    status: str
    service: str
    environment: str
    mode: ExecutionMode
    database: str
    gemini_configured: bool
    gemini_model: str
    langgraph_enabled: bool
    mcp_enabled: bool
    timestamp: datetime


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str
    display_name: str
    role: UserRole
    tenant_id: str
    auth_provider: str
    is_active: bool
    created_at: datetime
    last_login_at: Optional[datetime] = None


class UserRegisterRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=255)
    password: str = Field(..., min_length=8, max_length=128)
    display_name: str = Field(..., min_length=2, max_length=120)
    tenant_id: str = Field(default="default", min_length=1, max_length=64)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, v: str) -> str:
        cleaned = v.strip().lower()
        if not SAFE_EMAIL_RE.match(cleaned):
            raise ValueError("Invalid email address format.")
        return cleaned

    @field_validator("tenant_id")
    @classmethod
    def validate_tenant(cls, v: str) -> str:
        cleaned = v.strip()
        if not SAFE_ID_RE.match(cleaned):
            raise ValueError("Invalid tenant_id format.")
        return cleaned


class UserLoginRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=255)
    password: str = Field(..., min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, v: str) -> str:
        return v.strip().lower()


class OIDCTokenExchangeRequest(BaseModel):
    id_token: str = Field(..., min_length=16, max_length=8192)


class RoleUpdateRequest(BaseModel):
    role: UserRole
    is_active: Optional[bool] = None


class AuthTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in_seconds: int
    user: UserOut


class AuthStatusResponse(BaseModel):
    auth_required: bool = True
    has_users: bool
    allow_self_registration: bool
    oidc_enabled: bool
    oidc_issuer: str = ""
    oidc_client_id: str = ""
    demo_viewer_enabled: bool = False
    demo_viewer_email: str = ""


class SettingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    key: str
    value: str
    description: str
    updated_at: datetime


class SettingUpdateRequest(BaseModel):
    value: str = Field(..., min_length=1, max_length=500)
