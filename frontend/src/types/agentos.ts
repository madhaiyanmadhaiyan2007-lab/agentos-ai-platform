export type AgentId = "planner" | "research" | "analysis" | "executor" | "verifier";

export type UserRole = "admin" | "operator" | "viewer";

export interface AuthUser {
  id: string;
  email: string;
  display_name: string;
  role: UserRole;
  tenant_id: string;
  auth_provider: string;
  is_active: boolean;
  created_at: string;
  last_login_at?: string | null;
}

export interface AuthStatus {
  auth_required: boolean;
  has_users: boolean;
  allow_self_registration: boolean;
  oidc_enabled: boolean;
  oidc_issuer: string;
  oidc_client_id: string;
  demo_viewer_enabled?: boolean;
  demo_viewer_email?: string;
}

export interface AppSettingItem {
  key: string;
  value: string;
  description: string;
  updated_at: string;
}

export type AgentStatus =
  | "idle"
  | "pending"
  | "running"
  | "completed"
  | "skipped"
  | "failed"
  | "cancelled";

export type TaskCategory = "Research" | "Data Analysis" | "Report Generation" | "Project Planning";

export type ExecutionRunStatus =
  | "idle"
  | "pending"
  | "running"
  | "awaiting_approval"
  | "completed"
  | "cancelled"
  | "failed";

export interface AgentDefinition {
  id: AgentId;
  name: string;
  shortName: string;
  role: string;
  description: string;
  capabilities: string[];
  allowedTools: string[];
  accentColor: string;
}

export interface AgentRuntimeState {
  id: AgentId;
  status: AgentStatus;
  progressMessage: string;
  durationMs?: number | null;
}

export interface ToolExecutionState {
  toolName: string;
  status: "selected" | "running" | "completed" | "failed";
  transport?: string;
  riskLevel?: "low" | "medium" | "high" | string;
  approvalStatus?: string | null;
  durationMs?: number | null;
  errorMessage?: string | null;
}

export interface ApprovalRequestItem {
  id: string;
  task_id: string;
  action_name: string;
  tool_name?: string | null;
  purpose: string;
  parameters?: Record<string, unknown> | null;
  risk_level: "low" | "medium" | "high" | string;
  status: "pending" | "approved" | "rejected" | "timed_out" | "cancelled";
  decision_note?: string | null;
  decided_by?: string | null;
  expires_at?: string | null;
  created_at: string;
  decided_at?: string | null;
}

export interface AuditLogItem {
  id: number;
  task_id?: string | null;
  event_type: string;
  actor: string;
  target: string;
  risk_level: string;
  details?: Record<string, unknown> | null;
  created_at: string;
}

export interface MCPStatus {
  enabled: boolean;
  connected: boolean;
  status: "disabled" | "connected" | "degraded" | "error" | string;
  transport: string;
  server_name: string;
  allowed_servers: string[];
  discovered_tools_count: number;
  discovered_tools: {
    name: string;
    description: string;
    input_schema: Record<string, unknown>;
    server: string;
    transport: string;
  }[];
  last_discovered_at?: string | null;
  last_latency_ms?: number | null;
  last_error?: string | null;
  fallback_active: boolean;
  note: string;
}

export interface ToolRegistryEntry {
  name: string;
  description: string;
  category: string;
  risk_level: "low" | "medium" | "high";
  requires_approval: boolean;
  mcp_exposed: boolean;
  mcp_discovered: boolean;
  available: boolean;
  connection_status: string;
  timeout_seconds: number;
  permissions: string[];
  input_fields: string[];
  output_fields: string[];
  input_schema: Record<string, unknown>;
  output_schema: Record<string, unknown>;
  total_executions?: number;
  success_count?: number;
  failure_count?: number;
  avg_duration_ms?: number | null;
}

export interface ResearchSource {
  title: string;
  url: string;
  snippet: string;
  published_date?: string | null;
  provider?: string;
  domain?: string;
}

export interface ChartMetadata {
  id: string;
  chart_type: string;
  title: string;
  subtitle: string;
  image_file: string;
  image_url: string;
  x_key: string;
  y_key: string;
  series_data: Record<string, unknown>[];
}

export interface AnalysisResults {
  ok?: boolean;
  row_count?: number;
  column_count?: number;
  duplicate_rows?: number;
  business_metrics?: Record<string, unknown>;
  numeric_summaries?: {
    column: string;
    count: number;
    mean: number;
    min: number;
    max: number;
    sum: number;
    outlier_count: number;
  }[];
  grouped_aggregations?: {
    group_column: string;
    metric_column: string;
    rows: { group: string; count: number; sum: number; mean: number; max: number }[];
  }[];
  trend_series?: {
    date_column: string;
    metric_column: string;
    direction: string;
    points: { period: string; value: number }[];
  } | null;
  error?: string | null;
}

export interface ExecutionLogEntry {
  id: string;
  timestamp: string;
  agent: string;
  level: "info" | "success" | "warning" | "error";
  message: string;
}

export interface GeneratedOutputArtifact {
  id: string;
  executionId: string;
  title: string;
  category: TaskCategory;
  format: string;
  fileName?: string;
  downloadUrl?: string;
  sizeBytes?: number;
  summary: string;
  sections: { heading: string; content: string }[];
  createdAt: string;
  isDemo: boolean;
  isUnverified?: boolean;
}

export interface ModelUsageMetadata {
  model?: string;
  model_calls?: number;
  max_model_calls?: number;
  prompt_tokens?: number;
  candidates_tokens?: number;
  total_tokens?: number;
  revisions?: number;
}

export interface VerificationSummary {
  passed?: boolean;
  completeness_score?: number;
  summary?: string;
  verification_limitations?: string[];
  issues?: string[];
}

export interface ExecutionRecord {
  id: string;
  prompt: string;
  category: TaskCategory;
  executionMode: "demo" | "live";
  attachedFileName?: string | null;
  attachedFileSize?: number | null;
  status: ExecutionRunStatus;
  startedAt: string;
  completedAt?: string | null;
  durationSeconds?: number | null;
  progress: number;
  isDemo: boolean;
  errorMessage?: string | null;
  approvalReason?: string | null;
  canResumeVerification?: boolean;
  draftPreview?: {
    title?: string;
    summary?: string;
    artifacts?: {
      id: string;
      format: string;
      file_name?: string;
      size_bytes?: number;
      title?: string;
      download_url?: string;
    }[];
  } | null;
  retryNotice?: string | null;
  selectedTools?: string[] | null;
  researchSources?: ResearchSource[] | null;
  analysisResults?: AnalysisResults | null;
  chartsMetadata?: ChartMetadata[] | null;
  modelUsage?: ModelUsageMetadata | null;
  verificationResult?: VerificationSummary | null;
  output?: GeneratedOutputArtifact;
  reports?: GeneratedOutputArtifact[];
}

export interface KnowledgeItem {
  id: string;
  name: string;
  type: string;
  sizeBytes: number;
  uploadedAt: string;
  status: "staged" | "validated";
  previewLines?: string[];
}

export interface BackendHealth {
  status: "ok" | "degraded" | "offline" | "checking";
  service?: string;
  environment?: string;
  mode?: "demo" | "live";
  database?: string;
  gemini_configured?: boolean;
  gemini_model?: string;
  langgraph_enabled?: boolean;
  mcp_enabled?: boolean;
  timestamp?: string;
  latencyMs?: number;
  error?: string;
}

export interface AnalyticsSummary {
  total_agents: number;
  total_tasks: number;
  demo_tasks: number;
  live_tasks: number;
  running_tasks: number;
  completed_tasks: number;
  failed_tasks: number;
  cancelled_tasks: number;
  avg_execution_seconds: number | null;
  success_rate: number | null;
  daily_counts: {
    date: string;
    day: string;
    demo_tasks: number;
    live_tasks: number;
    total_tasks: number;
  }[];
  category_distribution: {
    category: string;
    demo_count: number;
    live_count: number;
    total_count: number;
  }[];
}
