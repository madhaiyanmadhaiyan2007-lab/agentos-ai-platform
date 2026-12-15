import type {
  AnalysisResults,
  AnalyticsSummary,
  AppSettingItem,
  ApprovalRequestItem,
  AuditLogItem,
  AuthStatus,
  AuthUser,
  BackendHealth,
  ChartMetadata,
  MCPStatus,
  ResearchSource,
  TaskCategory,
  ToolRegistryEntry,
  UserRole,
} from "../types/agentos";

let unauthorizedHandler: (() => void) | null = null;

export function setUnauthorizedHandler(handler: (() => void) | null): void {
  unauthorizedHandler = handler;
}

export interface ApiTaskOut {
  id: string;
  instruction: string;
  category: TaskCategory;
  status: "pending" | "running" | "awaiting_approval" | "completed" | "failed" | "cancelled";
  execution_mode: "demo" | "live";
  progress: number;
  upload_id: string | null;
  attached_file_name: string | null;
  attached_file_size: number | null;
  human_approval_required: boolean;
  selected_agents?: string[] | null;
  selected_tools?: string[] | null;
  research_sources?: ResearchSource[] | null;
  analysis_results?: AnalysisResults | null;
  charts_metadata?: ChartMetadata[] | null;
  verification_result?: {
    passed?: boolean;
    completeness_score?: number;
    summary?: string;
    verification_limitations?: string[];
    issues?: string[];
  } | null;
  model_usage?: {
    model?: string;
    model_calls?: number;
    prompt_tokens?: number;
    candidates_tokens?: number;
    total_tokens?: number;
    revisions?: number;
  } | null;
  approval_reason?: string | null;
  can_resume_verification?: boolean;
  draft_preview?: {
    title?: string;
    summary?: string;
  } | null;
  result_summary: string | null;
  error_message: string | null;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
  duration_seconds: number | null;
}

export interface ApiAgentExecutionOut {
  agent_id: "planner" | "research" | "analysis" | "executor" | "verifier";
  agent_name: string;
  step_order: number;
  status: "idle" | "pending" | "running" | "completed" | "skipped" | "failed" | "cancelled";
  message: string;
  started_at: string | null;
  completed_at: string | null;
  duration_ms: number | null;
}

export interface ApiExecutionLogOut {
  id: number;
  agent: string;
  level: "info" | "success" | "warning" | "error";
  message: string;
  created_at: string;
}

export interface ApiReportOut {
  id: string;
  task_id: string;
  title: string;
  category: TaskCategory;
  format: string;
  file_name: string;
  summary: string;
  sections: { heading: string; content: string }[];
  is_demo: boolean;
  is_unverified?: boolean;
  size_bytes: number;
  created_at: string;
  download_url: string | null;
}

export interface ApiUploadOut {
  id: string;
  original_filename: string;
  content_type: string;
  extension: string;
  size_bytes: number;
  sha256: string;
  preview_lines: string[] | null;
  created_at: string;
}

export interface ApiToolExecutionOut {
  id: number;
  tool_name: string;
  status: "selected" | "running" | "completed" | "failed";
  transport?: string;
  risk_level?: string;
  approval_status?: string | null;
  duration_ms: number | null;
  input_summary: string | null;
  output_summary: string | null;
  error_message: string | null;
  task_id?: string;
  created_at?: string;
}

export interface ApiTaskDetailOut extends ApiTaskOut {
  agent_executions: ApiAgentExecutionOut[];
  tool_executions?: ApiToolExecutionOut[];
  approvals?: ApprovalRequestItem[];
  audit_logs?: AuditLogItem[];
  logs: ApiExecutionLogOut[];
  reports: ApiReportOut[];
  upload: ApiUploadOut | null;
}

async function parseJsonOrThrow<T>(response: Response): Promise<T> {
  if (!response.ok) {
    if (response.status === 401 && !response.url.includes("/api/auth/login")) {
      unauthorizedHandler?.();
    }
    let detail = `HTTP ${response.status}`;
    try {
      const errBody = (await response.json()) as { detail?: string };
      if (errBody?.detail) detail = errBody.detail;
    } catch {
      // ignore non-json error body
    }
    throw new Error(detail);
  }
  return (await response.json()) as T;
}

export async function fetchAuthStatus(): Promise<AuthStatus> {
  const response = await fetch("/api/auth/status", { credentials: "include" });
  return parseJsonOrThrow(response);
}

export async function fetchCurrentUser(): Promise<AuthUser | null> {
  const response = await fetch("/api/auth/me", { credentials: "include" });
  if (response.status === 401) return null;
  return parseJsonOrThrow<AuthUser>(response);
}

export async function registerUser(payload: {
  email: string;
  password: string;
  display_name: string;
  tenant_id?: string;
}): Promise<{ access_token: string; user: AuthUser }> {
  const response = await fetch("/api/auth/register", {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return parseJsonOrThrow(response);
}

export async function loginUser(payload: {
  email: string;
  password: string;
}): Promise<{ access_token: string; user: AuthUser }> {
  const response = await fetch("/api/auth/login", {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return parseJsonOrThrow(response);
}

export async function exchangeOidcToken(idToken: string): Promise<{ access_token: string; user: AuthUser }> {
  const response = await fetch("/api/auth/oidc/token", {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ id_token: idToken }),
  });
  return parseJsonOrThrow(response);
}

export async function logoutUser(): Promise<void> {
  await fetch("/api/auth/logout", {
    method: "POST",
    credentials: "include",
  }).catch(() => undefined);
}

export async function fetchTenantUsers(): Promise<{ users: AuthUser[]; total: number }> {
  const response = await fetch("/api/auth/users", { credentials: "include" });
  return parseJsonOrThrow(response);
}

export async function updateUserRole(
  userId: string,
  role: UserRole,
  isActive?: boolean
): Promise<AuthUser> {
  const response = await fetch(`/api/auth/users/${encodeURIComponent(userId)}/role`, {
    method: "PATCH",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ role, is_active: isActive }),
  });
  return parseJsonOrThrow(response);
}

export async function fetchAppSettings(): Promise<{ settings: AppSettingItem[] }> {
  const response = await fetch("/api/settings", { credentials: "include" });
  return parseJsonOrThrow(response);
}

export async function updateAppSetting(key: string, value: string): Promise<AppSettingItem> {
  const response = await fetch(`/api/settings/${encodeURIComponent(key)}`, {
    method: "PATCH",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ value }),
  });
  return parseJsonOrThrow(response);
}

export async function fetchBackendHealth(): Promise<BackendHealth> {
  const startedAt = performance.now();
  try {
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), 4500);
    const response = await fetch("/api/health", {
      method: "GET",
      headers: { Accept: "application/json" },
      signal: controller.signal,
    });
    window.clearTimeout(timeout);

    const latencyMs = Math.round(performance.now() - startedAt);
    if (!response.ok) {
      return { status: "offline", latencyMs, error: `HTTP ${response.status}` };
    }

    const payload = (await response.json()) as {
      status: string;
      service: string;
      environment: string;
      mode: "demo" | "live";
      database?: string;
      gemini_configured: boolean;
      gemini_model?: string;
      langgraph_enabled?: boolean;
      mcp_enabled: boolean;
      timestamp: string;
    };

    return {
      status: payload.status === "ok" ? "ok" : "degraded",
      service: payload.service,
      environment: payload.environment,
      mode: payload.mode,
      database: payload.database,
      gemini_configured: payload.gemini_configured,
      gemini_model: payload.gemini_model,
      langgraph_enabled: payload.langgraph_enabled,
      mcp_enabled: payload.mcp_enabled,
      timestamp: payload.timestamp,
      latencyMs,
    };
  } catch (err) {
    return {
      status: "offline",
      latencyMs: Math.round(performance.now() - startedAt),
      error: err instanceof Error ? err.message : "Backend unreachable",
    };
  }
}

export async function uploadFileToBackend(
  file: File,
  onProgress?: (pct: number) => void
): Promise<ApiUploadOut> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/uploads");
    xhr.withCredentials = true;

    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable && onProgress) {
        onProgress(Math.round((event.loaded / event.total) * 100));
      }
    };

    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        onProgress?.(100);
        try {
          resolve(JSON.parse(xhr.responseText) as ApiUploadOut);
        } catch {
          reject(new Error("Invalid upload response."));
        }
      } else {
        let detail = `Upload failed (HTTP ${xhr.status})`;
        try {
          const parsed = JSON.parse(xhr.responseText) as { detail?: string };
          if (parsed?.detail) detail = parsed.detail;
        } catch {
          // ignore
        }
        reject(new Error(detail));
      }
    };

    xhr.onerror = () => reject(new Error("Network error while uploading file."));
    const formData = new FormData();
    formData.append("file", file);
    xhr.send(formData);
  });
}

export async function fetchUploads(): Promise<{ uploads: ApiUploadOut[]; total: number }> {
  const response = await fetch("/api/uploads");
  return parseJsonOrThrow(response);
}

export async function deleteUploadFromBackend(uploadId: string): Promise<void> {
  const response = await fetch(`/api/uploads/${encodeURIComponent(uploadId)}`, {
    method: "DELETE",
  });
  if (!response.ok && response.status !== 204) {
    throw new Error(`Delete failed (HTTP ${response.status})`);
  }
}

export async function createBackendTask(payload: {
  instruction: string;
  category: TaskCategory;
  upload_id?: string | null;
  human_approval_required?: boolean;
  simulate_failure?: boolean;
  execution_mode?: "demo" | "live";
}): Promise<ApiTaskDetailOut> {
  const response = await fetch("/api/tasks", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return parseJsonOrThrow<ApiTaskDetailOut>(response);
}

export async function resumeTaskVerification(
  taskId: string
): Promise<{ task_id: string; status: string; message: string }> {
  const response = await fetch(`/api/tasks/${encodeURIComponent(taskId)}/resume-verification`, {
    method: "POST",
  });
  return parseJsonOrThrow(response);
}

export async function approveBackendTask(
  taskId: string,
  approved: boolean,
  note = ""
): Promise<{ task_id: string; approved: boolean }> {
  const response = await fetch(`/api/tasks/${encodeURIComponent(taskId)}/approve`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ approved, note }),
  });
  return parseJsonOrThrow(response);
}

export async function fetchTasks(): Promise<{ tasks: ApiTaskOut[]; total: number }> {
  const response = await fetch("/api/tasks");
  return parseJsonOrThrow(response);
}

export async function fetchTaskDetail(taskId: string): Promise<ApiTaskDetailOut> {
  const response = await fetch(`/api/tasks/${encodeURIComponent(taskId)}`);
  return parseJsonOrThrow(response);
}

export async function cancelBackendTask(taskId: string): Promise<{ task_id: string; status: string }> {
  const response = await fetch(`/api/tasks/${encodeURIComponent(taskId)}/cancel`, {
    method: "POST",
  });
  return parseJsonOrThrow(response);
}

export async function fetchAnalytics(): Promise<AnalyticsSummary> {
  const response = await fetch("/api/analytics");
  return parseJsonOrThrow<AnalyticsSummary>(response);
}

export async function fetchReports(): Promise<{ reports: ApiReportOut[]; total: number }> {
  const response = await fetch("/api/reports");
  return parseJsonOrThrow(response);
}

export async function fetchMCPStatus(): Promise<MCPStatus> {
  const response = await fetch("/api/mcp/status");
  return parseJsonOrThrow(response);
}

export async function triggerMCPDiscovery(): Promise<MCPStatus> {
  const response = await fetch("/api/mcp/discover", { method: "POST" });
  return parseJsonOrThrow(response);
}

export async function fetchToolsRegistry(): Promise<{
  tools: ToolRegistryEntry[];
  total: number;
  mcp?: Partial<MCPStatus>;
}> {
  const response = await fetch("/api/tools");
  return parseJsonOrThrow(response);
}

export async function fetchToolHistory(): Promise<{ executions: ApiToolExecutionOut[]; total: number }> {
  const response = await fetch("/api/tools/history");
  return parseJsonOrThrow(response);
}

export async function fetchApprovals(statusFilter = "all"): Promise<{
  approvals: ApprovalRequestItem[];
  pending_count: number;
  total: number;
}> {
  const response = await fetch(`/api/approvals?status=${encodeURIComponent(statusFilter)}`);
  return parseJsonOrThrow(response);
}

export async function decideApproval(
  approvalId: string,
  approved: boolean,
  note = ""
): Promise<ApprovalRequestItem> {
  const response = await fetch(`/api/approvals/${encodeURIComponent(approvalId)}/decide`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ approved, note, decided_by: "Operator" }),
  });
  return parseJsonOrThrow(response);
}

export async function fetchAuditLogs(limit = 100): Promise<{ logs: AuditLogItem[]; total: number }> {
  const response = await fetch(`/api/audit-logs?limit=${limit}`);
  return parseJsonOrThrow(response);
}

export function subscribeTaskEvents(
  taskId: string,
  handlers: {
    onSnapshot?: (data: ApiTaskDetailOut) => void;
    onTaskStatus?: (data: { status: string; progress?: number }) => void;
    onAgentStatus?: (data: {
      agent_id: ApiAgentExecutionOut["agent_id"];
      status: ApiAgentExecutionOut["status"];
      message: string;
      duration_ms?: number | null;
    }) => void;
    onProgress?: (data: { progress: number; status: string }) => void;
    onLog?: (data: ApiExecutionLogOut) => void;
    onToolDiscovered?: (data: {
      mcp_enabled?: boolean;
      connected?: boolean;
      transport?: string;
      tools?: string[];
      fallback_active?: boolean;
    }) => void;
    onToolEvent?: (
      eventName: "tool_selected" | "tool_started" | "tool_completed" | "tool_failed",
      data: {
        tool_name: string;
        duration_ms?: number;
        error?: string;
        transport?: string;
        risk_level?: string;
      }
    ) => void;
    onSearchRetrieved?: (data: { sources: ResearchSource[]; count: number }) => void;
    onAnalysisCompleted?: (data: AnalysisResults) => void;
    onChartGenerated?: (data: { charts: ChartMetadata[] }) => void;
    onRetryStatus?: (data: { event: string; message: string; agent_id?: string }) => void;
    onApprovalRequired?: (data: {
      id?: string;
      task_id?: string;
      action_name?: string;
      tool_name?: string | null;
      purpose?: string;
      parameters?: Record<string, unknown> | null;
      risk_level?: string;
      status?: string;
      expires_at?: string | null;
      reason: string;
    }) => void;
    onApprovalDecisionEvent?: (
      eventName: "approval_granted" | "approval_rejected",
      data: { task_id?: string; approval_id?: string; status?: string; reason?: string }
    ) => void;
    onWorkflowStateEvent?: (
      eventName: "workflow_paused" | "workflow_resumed" | "workflow_completed",
      data: Record<string, unknown>
    ) => void;
    onTerminal?: (type: "completed" | "failed" | "cancelled", data: Record<string, unknown>) => void;
    onError?: (err: Event) => void;
  }
): () => void {
  const source = new EventSource(`/api/tasks/${encodeURIComponent(taskId)}/events`, {
    withCredentials: true,
  });
  let closedIntentionally = false;

  const safeParse = <T,>(raw: string): T | null => {
    try {
      return JSON.parse(raw) as T;
    } catch {
      return null;
    }
  };

  source.addEventListener("snapshot", (ev) => {
    const parsed = safeParse<ApiTaskDetailOut>((ev as MessageEvent).data);
    if (parsed) handlers.onSnapshot?.(parsed);
  });

  source.addEventListener("task_status", (ev) => {
    const parsed = safeParse<{ status: string; progress?: number }>((ev as MessageEvent).data);
    if (parsed) handlers.onTaskStatus?.(parsed);
  });

  source.addEventListener("agent_status", (ev) => {
    const parsed = safeParse<{
      agent_id: ApiAgentExecutionOut["agent_id"];
      status: ApiAgentExecutionOut["status"];
      message: string;
      duration_ms?: number | null;
    }>((ev as MessageEvent).data);
    if (parsed) handlers.onAgentStatus?.(parsed);
  });

  source.addEventListener("progress", (ev) => {
    const parsed = safeParse<{ progress: number; status: string }>((ev as MessageEvent).data);
    if (parsed) handlers.onProgress?.(parsed);
  });

  source.addEventListener("log", (ev) => {
    const parsed = safeParse<ApiExecutionLogOut>((ev as MessageEvent).data);
    if (parsed) handlers.onLog?.(parsed);
  });

  source.addEventListener("tool_discovered", (ev) => {
    const parsed = safeParse<{
      mcp_enabled?: boolean;
      connected?: boolean;
      transport?: string;
      tools?: string[];
      fallback_active?: boolean;
    }>((ev as MessageEvent).data);
    if (parsed) handlers.onToolDiscovered?.(parsed);
  });

  (["tool_selected", "tool_started", "tool_completed", "tool_failed"] as const).forEach((evName) => {
    source.addEventListener(evName, (ev) => {
      const parsed = safeParse<{
        tool_name: string;
        duration_ms?: number;
        error?: string;
        transport?: string;
        risk_level?: string;
      }>((ev as MessageEvent).data);
      if (parsed) handlers.onToolEvent?.(evName, parsed);
    });
  });

  source.addEventListener("search_results_retrieved", (ev) => {
    const parsed = safeParse<{ sources: ResearchSource[]; count: number }>((ev as MessageEvent).data);
    if (parsed) handlers.onSearchRetrieved?.(parsed);
  });

  source.addEventListener("analysis_completed", (ev) => {
    const parsed = safeParse<AnalysisResults>((ev as MessageEvent).data);
    if (parsed) handlers.onAnalysisCompleted?.(parsed);
  });

  source.addEventListener("chart_generated", (ev) => {
    const parsed = safeParse<{ charts: ChartMetadata[] }>((ev as MessageEvent).data);
    if (parsed) handlers.onChartGenerated?.(parsed);
  });

  source.addEventListener("retry_status", (ev) => {
    const parsed = safeParse<{ event: string; message: string; agent_id?: string }>(
      (ev as MessageEvent).data
    );
    if (parsed) handlers.onRetryStatus?.(parsed);
  });

  (["approval_requested", "approval_required"] as const).forEach((evName) => {
    source.addEventListener(evName, (ev) => {
      const parsed = safeParse<{
        id?: string;
        task_id?: string;
        action_name?: string;
        tool_name?: string | null;
        purpose?: string;
        parameters?: Record<string, unknown> | null;
        risk_level?: string;
        status?: string;
        expires_at?: string | null;
        reason: string;
      }>((ev as MessageEvent).data);
      if (parsed) handlers.onApprovalRequired?.(parsed);
    });
  });

  (["approval_granted", "approval_rejected"] as const).forEach((evName) => {
    source.addEventListener(evName, (ev) => {
      const parsed = safeParse<{ task_id?: string; approval_id?: string; status?: string; reason?: string }>(
        (ev as MessageEvent).data
      );
      if (parsed) handlers.onApprovalDecisionEvent?.(evName, parsed);
    });
  });

  (["workflow_paused", "workflow_resumed", "workflow_completed"] as const).forEach((evName) => {
    source.addEventListener(evName, (ev) => {
      const parsed = safeParse<Record<string, unknown>>((ev as MessageEvent).data) ?? {};
      handlers.onWorkflowStateEvent?.(evName, parsed);
    });
  });

  (["completed", "failed", "cancelled"] as const).forEach((terminalEvent) => {
    source.addEventListener(terminalEvent, (ev) => {
      const parsed = safeParse<Record<string, unknown>>((ev as MessageEvent).data) ?? {};
      closedIntentionally = true;
      source.close();
      handlers.onTerminal?.(terminalEvent, parsed);
    });
  });

  source.onerror = (err) => {
    if (!closedIntentionally) {
      handlers.onError?.(err);
    }
  };

  return () => {
    closedIntentionally = true;
    source.close();
  };
}
