import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { AGENT_DEFINITIONS, ALLOWED_UPLOAD_EXTENSIONS, MAX_UPLOAD_BYTES } from "../data/agents";
import {
  type ApiExecutionLogOut,
  type ApiReportOut,
  type ApiTaskDetailOut,
  type ApiTaskOut,
  type ApiToolExecutionOut,
  type ApiUploadOut,
  approveBackendTask,
  cancelBackendTask,
  createBackendTask,
  decideApproval,
  deleteUploadFromBackend,
  exchangeOidcToken,
  fetchAnalytics,
  fetchApprovals,
  fetchAuditLogs,
  fetchAuthStatus,
  fetchBackendHealth,
  fetchCurrentUser,
  fetchMCPStatus,
  fetchReports,
  fetchTaskDetail,
  fetchTasks,
  fetchToolHistory,
  fetchToolsRegistry,
  fetchUploads,
  loginUser,
  logoutUser,
  registerUser,
  resumeTaskVerification,
  setUnauthorizedHandler,
  subscribeTaskEvents,
  triggerMCPDiscovery,
  uploadFileToBackend,
} from "../services/api";
import type {
  AgentId,
  AgentRuntimeState,
  AgentStatus,
  AnalyticsSummary,
  ApprovalRequestItem,
  AuditLogItem,
  AuthStatus,
  AuthUser,
  BackendHealth,
  ExecutionLogEntry,
  ExecutionRecord,
  GeneratedOutputArtifact,
  KnowledgeItem,
  MCPStatus,
  TaskCategory,
  ToolExecutionState,
  ToolRegistryEntry,
} from "../types/agentos";

interface AgentOSContextValue {
  authUser: AuthUser | null;
  authStatus: AuthStatus | null;
  authLoading: boolean;
  canOperate: boolean;
  isAdmin: boolean;
  login: (email: string, password: string) => Promise<{ ok: boolean; error?: string }>;
  register: (params: {
    email: string;
    password: string;
    display_name: string;
    tenant_id?: string;
  }) => Promise<{ ok: boolean; error?: string }>;
  loginWithOidc: (idToken: string) => Promise<{ ok: boolean; error?: string }>;
  logout: () => Promise<void>;
  refreshAuth: () => Promise<void>;
  health: BackendHealth;
  refreshHealth: () => Promise<void>;
  refreshWorkspaceData: () => Promise<void>;
  mcpStatus: MCPStatus | null;
  runMCPDiscovery: () => Promise<void>;
  toolsCatalog: ToolRegistryEntry[];
  toolHistory: ApiToolExecutionOut[];
  approvals: ApprovalRequestItem[];
  pendingApprovalCount: number;
  activeApprovalModal: ApprovalRequestItem | null;
  setActiveApprovalModal: (approval: ApprovalRequestItem | null) => void;
  submitApprovalDecision: (approvalId: string, approved: boolean, note?: string) => Promise<{ ok: boolean; error?: string }>;
  auditLogs: AuditLogItem[];
  agentStates: Record<AgentId, AgentRuntimeState>;
  toolStates: ToolExecutionState[];
  uploadProgress: number | null;
  setSingleAgentState: (id: AgentId, status: AgentStatus, message?: string) => void;
  resetAllAgentStates: () => void;
  activeRun: ExecutionRecord | null;
  history: ExecutionRecord[];
  logs: ExecutionLogEntry[];
  artifacts: GeneratedOutputArtifact[];
  knowledgeItems: KnowledgeItem[];
  analytics: AnalyticsSummary | null;
  lastError: string | null;
  addKnowledgeFile: (file: File) => Promise<{ ok: boolean; error?: string }>;
  removeKnowledgeFile: (id: string) => Promise<void>;
  executeDemoTask: (params: {
    prompt: string;
    category: TaskCategory;
    file?: File | null;
    simulateFailure?: boolean;
    executionMode?: "demo" | "live";
  }) => Promise<{ ok: boolean; error?: string }>;
  approveActiveRun: (approved: boolean, note?: string) => Promise<void>;
  resumeActiveVerification: () => Promise<void>;
  cancelActiveRun: () => Promise<void>;
  humanApprovalRequired: boolean;
  setHumanApprovalRequired: (value: boolean) => void;
  reducedMotionOverride: boolean;
  setReducedMotionOverride: (value: boolean) => void;
  stats: {
    totalAgents: number;
    tasksExecuted: number;
    demoTasks: number;
    liveTasks: number;
    avgExecutionSeconds: number | null;
    successRate: number | null;
  };
}

const initialAgentStates = (): Record<AgentId, AgentRuntimeState> => ({
  planner: { id: "planner", status: "idle", progressMessage: "Standing by for task intent" },
  research: { id: "research", status: "idle", progressMessage: "Ready for source retrieval" },
  analysis: { id: "analysis", status: "idle", progressMessage: "Ready for Pandas & insight pass" },
  executor: { id: "executor", status: "idle", progressMessage: "Ready for artifact generation" },
  verifier: { id: "verifier", status: "idle", progressMessage: "Ready for quality validation" },
});

const AgentOSContext = createContext<AgentOSContextValue | undefined>(undefined);

function formatTimestamp(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso.slice(0, 8);
  return date.toTimeString().slice(0, 8);
}

function mapReport(r: ApiReportOut): GeneratedOutputArtifact {
  return {
    id: r.id,
    executionId: r.task_id,
    title: r.title,
    category: r.category,
    format: r.format,
    fileName: r.file_name,
    downloadUrl: r.download_url ?? `/api/reports/${r.id}/download`,
    sizeBytes: r.size_bytes,
    summary: r.summary,
    sections: r.sections,
    createdAt: r.created_at,
    isDemo: r.is_demo,
    isUnverified: Boolean(r.is_unverified || r.title.includes("[Unverified Draft]")),
  };
}

function mapTask(t: ApiTaskOut, reports?: GeneratedOutputArtifact[]): ExecutionRecord {
  return {
    id: t.id,
    prompt: t.instruction,
    category: t.category,
    executionMode: t.execution_mode,
    attachedFileName: t.attached_file_name,
    attachedFileSize: t.attached_file_size,
    status: t.status,
    startedAt: t.started_at ?? t.created_at,
    completedAt: t.completed_at,
    durationSeconds: t.duration_seconds,
    progress: t.progress,
    isDemo: t.execution_mode === "demo",
    errorMessage: t.error_message,
    approvalReason: t.approval_reason,
    canResumeVerification: Boolean(t.can_resume_verification),
    draftPreview: t.draft_preview ?? null,
    selectedTools: t.selected_tools ?? null,
    researchSources: t.research_sources ?? null,
    analysisResults: t.analysis_results ?? null,
    chartsMetadata: t.charts_metadata ?? null,
    modelUsage: t.model_usage,
    verificationResult: t.verification_result,
    output: reports?.[0],
    reports,
  };
}

function mapLog(l: ApiExecutionLogOut): ExecutionLogEntry {
  return {
    id: String(l.id),
    timestamp: formatTimestamp(l.created_at),
    agent: l.agent,
    level: l.level,
    message: l.message,
  };
}

function mapUpload(u: ApiUploadOut): KnowledgeItem {
  return {
    id: u.id,
    name: u.original_filename,
    type: u.extension.replace(".", "").toUpperCase() || "FILE",
    sizeBytes: u.size_bytes,
    uploadedAt: formatTimestamp(u.created_at),
    status: "validated",
    previewLines: u.preview_lines ?? [],
  };
}

export function validateAttachment(file: File): { valid: boolean; error?: string } {
  const lower = file.name.toLowerCase();
  const hasAllowedExt = ALLOWED_UPLOAD_EXTENSIONS.some((ext) => lower.endsWith(ext));
  if (!hasAllowedExt) {
    return {
      valid: false,
      error: `Unsupported file type. Allowed: ${ALLOWED_UPLOAD_EXTENSIONS.join(", ")}`,
    };
  }
  if (file.size > MAX_UPLOAD_BYTES) {
    return {
      valid: false,
      error: `File exceeds ${MAX_UPLOAD_BYTES / (1024 * 1024)} MB upload limit.`,
    };
  }
  if (file.size === 0) {
    return {
      valid: false,
      error: "Selected file is empty.",
    };
  }
  return { valid: true };
}

export const AgentOSProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [authUser, setAuthUser] = useState<AuthUser | null>(null);
  const [authStatus, setAuthStatus] = useState<AuthStatus | null>(null);
  const [authLoading, setAuthLoading] = useState(true);
  const [health, setHealth] = useState<BackendHealth>({ status: "checking" });
  const [mcpStatus, setMcpStatus] = useState<MCPStatus | null>(null);
  const [toolsCatalog, setToolsCatalog] = useState<ToolRegistryEntry[]>([]);
  const [toolHistory, setToolHistory] = useState<ApiToolExecutionOut[]>([]);
  const [approvals, setApprovals] = useState<ApprovalRequestItem[]>([]);
  const [activeApprovalModal, setActiveApprovalModal] = useState<ApprovalRequestItem | null>(null);
  const [auditLogs, setAuditLogs] = useState<AuditLogItem[]>([]);
  const [agentStates, setAgentStates] = useState<Record<AgentId, AgentRuntimeState>>(initialAgentStates);
  const [toolStates, setToolStates] = useState<ToolExecutionState[]>([]);
  const [uploadProgress, setUploadProgress] = useState<number | null>(null);
  const [activeRun, setActiveRun] = useState<ExecutionRecord | null>(null);
  const [history, setHistory] = useState<ExecutionRecord[]>([]);
  const [logs, setLogs] = useState<ExecutionLogEntry[]>([]);
  const [artifacts, setArtifacts] = useState<GeneratedOutputArtifact[]>([]);
  const [knowledgeItems, setKnowledgeItems] = useState<KnowledgeItem[]>([]);
  const [analytics, setAnalytics] = useState<AnalyticsSummary | null>(null);
  const [lastError, setLastError] = useState<string | null>(null);
  const [humanApprovalRequired, setHumanApprovalRequired] = useState(true);
  const [reducedMotionOverride, setReducedMotionOverride] = useState(false);

  const sseCleanupRef = useRef<(() => void) | null>(null);
  const authUserRef = useRef<AuthUser | null>(null);
  authUserRef.current = authUser;

  const closeActiveStream = useCallback(() => {
    if (sseCleanupRef.current) {
      sseCleanupRef.current();
      sseCleanupRef.current = null;
    }
  }, []);

  const applyTaskDetail = useCallback((detail: ApiTaskDetailOut) => {
    const mappedReports = detail.reports.map(mapReport);
    const mappedRun = mapTask(detail, mappedReports);
    setActiveRun(mappedRun);
    setLogs(detail.logs.map(mapLog));

    const nextAgents = initialAgentStates();
    detail.agent_executions.forEach((ag) => {
      nextAgents[ag.agent_id] = {
        id: ag.agent_id,
        status: ag.status,
        progressMessage: ag.message,
        durationMs: ag.duration_ms,
      };
    });
    setAgentStates(nextAgents);

    const toolMap = new Map<string, ToolExecutionState>();
    (detail.tool_executions ?? []).forEach((te) => {
      toolMap.set(te.tool_name, {
        toolName: te.tool_name,
        status: te.status,
        transport: te.transport,
        riskLevel: te.risk_level,
        approvalStatus: te.approval_status,
        durationMs: te.duration_ms,
        errorMessage: te.error_message,
      });
    });
    setToolStates(Array.from(toolMap.values()));

    if (detail.approvals?.length) {
      const pending = detail.approvals.find((a) => a.status === "pending");
      if (pending) {
        setActiveApprovalModal(pending);
      }
    }
  }, []);

  const refreshWorkspaceData = useCallback(async (roleOverride?: AuthUser["role"]) => {
    try {
      const effectiveRole = roleOverride ?? authUserRef.current?.role;
      const canReadAudits = effectiveRole !== "viewer";
      const [tasksRes, analyticsRes, uploadsRes, reportsRes, mcpRes, toolsRes, historyRes, approvalsRes, auditRes] =
        await Promise.all([
          fetchTasks(),
          fetchAnalytics(),
          fetchUploads(),
          fetchReports(),
          fetchMCPStatus().catch(() => null),
          fetchToolsRegistry().catch(() => null),
          fetchToolHistory().catch(() => null),
          fetchApprovals("all").catch(() => null),
          canReadAudits ? fetchAuditLogs(100).catch(() => null) : Promise.resolve(null),
        ]);

      if (mcpRes) setMcpStatus(mcpRes);
      if (toolsRes) setToolsCatalog(toolsRes.tools);
      if (historyRes) setToolHistory(historyRes.executions);
      if (approvalsRes) setApprovals(approvalsRes.approvals);
      if (auditRes) setAuditLogs(auditRes.logs);

      const mappedReports = reportsRes.reports.map(mapReport);
      setArtifacts(mappedReports);
      setAnalytics(analyticsRes);
      setKnowledgeItems(uploadsRes.uploads.map(mapUpload));

      const reportByTask = new Map<string, GeneratedOutputArtifact[]>();
      mappedReports.forEach((r) => {
        const list = reportByTask.get(r.executionId) ?? [];
        list.push(r);
        reportByTask.set(r.executionId, list);
      });

      const mappedTasks = tasksRes.tasks.map((t) => mapTask(t, reportByTask.get(t.id)));
      setHistory(mappedTasks);
      setLastError(null);

      // Hydrate latest task state on page load / refresh
      if (mappedTasks.length > 0 && !sseCleanupRef.current) {
        const latest = mappedTasks[0];
        try {
          const detail = await fetchTaskDetail(latest.id);
          applyTaskDetail(detail);
          if (detail.status === "pending" || detail.status === "running" || detail.status === "awaiting_approval") {
            attachTaskStream(detail.id);
          }
        } catch {
          // ignore transient hydration error
        }
      }
    } catch (err) {
      setLastError(err instanceof Error ? err.message : "Failed to load backend workspace state");
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [applyTaskDetail]);

  const attachTaskStream = useCallback(
    (taskId: string) => {
      closeActiveStream();
      sseCleanupRef.current = subscribeTaskEvents(taskId, {
        onSnapshot: (snapshot) => {
          applyTaskDetail(snapshot);
        },
        onTaskStatus: (payload) => {
          setActiveRun((prev) =>
            prev
              ? {
                  ...prev,
                  status: payload.status as ExecutionRecord["status"],
                  progress: payload.progress ?? prev.progress,
                }
              : prev
          );
        },
        onAgentStatus: (payload) => {
          setAgentStates((prev) => ({
            ...prev,
            [payload.agent_id]: {
              id: payload.agent_id,
              status: payload.status,
              progressMessage: payload.message,
              durationMs: payload.duration_ms,
            },
          }));
        },
        onProgress: (payload) => {
          setActiveRun((prev) =>
            prev
              ? {
                  ...prev,
                  progress: payload.progress,
                  status: payload.status as ExecutionRecord["status"],
                }
              : prev
          );
        },
        onLog: (logRow) => {
          const mapped = mapLog(logRow);
          setLogs((prev) => (prev.some((l) => l.id === mapped.id) ? prev : [...prev, mapped]));
        },
        onToolDiscovered: () => {
          void fetchMCPStatus().then(setMcpStatus).catch(() => undefined);
          void fetchToolsRegistry().then((res) => setToolsCatalog(res.tools)).catch(() => undefined);
        },
        onToolEvent: (evName, payload) => {
          const nextStatus: ToolExecutionState["status"] =
            evName === "tool_selected"
              ? "selected"
              : evName === "tool_started"
                ? "running"
                : evName === "tool_completed"
                  ? "completed"
                  : "failed";
          setToolStates((prev) => {
            const idx = prev.findIndex((t) => t.toolName === payload.tool_name);
            const existing = idx >= 0 ? prev[idx] : undefined;
            const item: ToolExecutionState = {
              toolName: payload.tool_name,
              status: nextStatus,
              transport: payload.transport ?? existing?.transport,
              riskLevel: payload.risk_level ?? existing?.riskLevel,
              durationMs: payload.duration_ms ?? null,
              errorMessage: payload.error ?? null,
            };
            if (idx === -1) return [...prev, item];
            const copy = [...prev];
            copy[idx] = item;
            return copy;
          });
        },
        onSearchRetrieved: (payload) => {
          setActiveRun((prev) => (prev ? { ...prev, researchSources: payload.sources } : prev));
        },
        onAnalysisCompleted: (payload) => {
          setActiveRun((prev) =>
            prev ? { ...prev, analysisResults: { ok: true, ...payload } } : prev
          );
        },
        onChartGenerated: (payload) => {
          setActiveRun((prev) => (prev ? { ...prev, chartsMetadata: payload.charts } : prev));
        },
        onRetryStatus: (payload) => {
          setActiveRun((prev) =>
            prev
              ? {
                  ...prev,
                  retryNotice: payload.event === "recovered" ? null : payload.message,
                }
              : prev
          );
        },
        onApprovalRequired: (payload) => {
          setActiveRun((prev) =>
            prev
              ? {
                  ...prev,
                  status: "awaiting_approval",
                  approvalReason: payload.purpose ?? payload.reason,
                }
              : prev
          );
          if (payload.id) {
            const aprItem: ApprovalRequestItem = {
              id: payload.id,
              task_id: payload.task_id ?? taskId,
              action_name: payload.action_name ?? "executor_deliverable",
              tool_name: payload.tool_name ?? null,
              purpose: payload.purpose ?? payload.reason,
              parameters: payload.parameters ?? null,
              risk_level: payload.risk_level ?? "medium",
              status: "pending",
              expires_at: payload.expires_at ?? null,
              created_at: new Date().toISOString(),
            };
            setApprovals((prev) => [aprItem, ...prev.filter((a) => a.id !== aprItem.id)]);
            setActiveApprovalModal(aprItem);
          } else {
            void fetchApprovals("all").then((r) => setApprovals(r.approvals)).catch(() => undefined);
          }
        },
        onApprovalDecisionEvent: (evName) => {
          setActiveApprovalModal((prev) => (prev && prev.task_id === taskId ? null : prev));
          setActiveRun((prev) =>
            prev
              ? {
                  ...prev,
                  status: evName === "approval_granted" ? "running" : prev.status,
                }
              : prev
          );
          void fetchApprovals("all").then((r) => setApprovals(r.approvals)).catch(() => undefined);
        },
        onWorkflowStateEvent: (evName, payload) => {
          if (evName === "workflow_paused") {
            setActiveRun((prev) => (prev ? { ...prev, status: "awaiting_approval" } : prev));
          } else if (evName === "workflow_resumed") {
            setActiveRun((prev) => (prev ? { ...prev, status: "running" } : prev));
          } else if (evName === "workflow_completed") {
            setActiveRun((prev) =>
              prev
                ? {
                    ...prev,
                    status: "completed",
                    progress: typeof payload.progress === "number" ? payload.progress : 100,
                  }
                : prev
            );
          }
        },
        onTerminal: () => {
          sseCleanupRef.current = null;
          void (async () => {
            try {
              const detail = await fetchTaskDetail(taskId);
              applyTaskDetail(detail);
            } finally {
              await refreshWorkspaceData();
            }
          })();
        },
        onError: () => {
          // Browser EventSource retries automatically; refresh snapshot cleanly if needed
        },
      });
    },
    [applyTaskDetail, closeActiveStream, refreshWorkspaceData]
  );

  const refreshHealth = useCallback(async () => {
    const result = await fetchBackendHealth();
    setHealth(result);
  }, []);

  const clearWorkspaceState = useCallback(() => {
    closeActiveStream();
    setActiveRun(null);
    setHistory([]);
    setLogs([]);
    setArtifacts([]);
    setKnowledgeItems([]);
    setAnalytics(null);
    setApprovals([]);
    setActiveApprovalModal(null);
    setAuditLogs([]);
    setToolHistory([]);
    setToolsCatalog([]);
    setMcpStatus(null);
    setAgentStates(initialAgentStates());
    setToolStates([]);
  }, [closeActiveStream]);

  const refreshAuth = useCallback(async () => {
    setAuthLoading(true);
    try {
      const [statusRes, meRes] = await Promise.all([
        fetchAuthStatus().catch(() => null),
        fetchCurrentUser().catch(() => null),
      ]);
      if (statusRes) setAuthStatus(statusRes);
      setAuthUser(meRes);
      if (meRes) {
        await refreshWorkspaceData(meRes.role);
      } else {
        clearWorkspaceState();
      }
    } finally {
      setAuthLoading(false);
    }
  }, [clearWorkspaceState, refreshWorkspaceData]);

  const login = useCallback(
    async (email: string, password: string): Promise<{ ok: boolean; error?: string }> => {
      try {
        const res = await loginUser({ email, password });
        setAuthUser(res.user);
        const statusRes = await fetchAuthStatus().catch(() => null);
        if (statusRes) setAuthStatus(statusRes);
        await refreshWorkspaceData(res.user.role);
        return { ok: true };
      } catch (err) {
        return { ok: false, error: err instanceof Error ? err.message : "Sign-in failed." };
      }
    },
    [refreshWorkspaceData]
  );

  const register = useCallback(
    async (params: {
      email: string;
      password: string;
      display_name: string;
      tenant_id?: string;
    }): Promise<{ ok: boolean; error?: string }> => {
      try {
        const res = await registerUser(params);
        setAuthUser(res.user);
        const statusRes = await fetchAuthStatus().catch(() => null);
        if (statusRes) setAuthStatus(statusRes);
        await refreshWorkspaceData(res.user.role);
        return { ok: true };
      } catch (err) {
        return { ok: false, error: err instanceof Error ? err.message : "Registration failed." };
      }
    },
    [refreshWorkspaceData]
  );

  const loginWithOidc = useCallback(
    async (idToken: string): Promise<{ ok: boolean; error?: string }> => {
      try {
        const res = await exchangeOidcToken(idToken);
        setAuthUser(res.user);
        await refreshWorkspaceData(res.user.role);
        return { ok: true };
      } catch (err) {
        return { ok: false, error: err instanceof Error ? err.message : "OIDC sign-in failed." };
      }
    },
    [refreshWorkspaceData]
  );

  const logout = useCallback(async () => {
    await logoutUser();
    setAuthUser(null);
    clearWorkspaceState();
    const statusRes = await fetchAuthStatus().catch(() => null);
    if (statusRes) setAuthStatus(statusRes);
  }, [clearWorkspaceState]);

  useEffect(() => {
    setUnauthorizedHandler(() => {
      setAuthUser(null);
      clearWorkspaceState();
    });
    return () => setUnauthorizedHandler(null);
  }, [clearWorkspaceState]);

  useEffect(() => {
    void refreshHealth();
    void refreshAuth();
    const interval = window.setInterval(() => {
      void refreshHealth();
    }, 30000);
    return () => {
      window.clearInterval(interval);
      closeActiveStream();
    };
  }, [refreshHealth, refreshAuth, closeActiveStream]);

  const setSingleAgentState = useCallback((id: AgentId, status: AgentStatus, message?: string) => {
    setAgentStates((prev) => ({
      ...prev,
      [id]: {
        id,
        status,
        progressMessage: message ?? prev[id].progressMessage,
      },
    }));
  }, []);

  const resetAllAgentStates = useCallback(() => {
    setAgentStates(initialAgentStates());
  }, []);

  const addKnowledgeFile = useCallback(
    async (file: File): Promise<{ ok: boolean; error?: string }> => {
      const check = validateAttachment(file);
      if (!check.valid) {
        return { ok: false, error: check.error };
      }
      try {
        const uploaded = await uploadFileToBackend(file);
        setKnowledgeItems((prev) => [mapUpload(uploaded), ...prev.filter((i) => i.id !== uploaded.id)]);
        return { ok: true };
      } catch (err) {
        return {
          ok: false,
          error: err instanceof Error ? err.message : "Upload failed.",
        };
      }
    },
    []
  );

  const removeKnowledgeFile = useCallback(async (id: string) => {
    await deleteUploadFromBackend(id);
    setKnowledgeItems((prev) => prev.filter((item) => item.id !== id));
  }, []);

  const runMCPDiscovery = useCallback(async () => {
    try {
      const statusRes = await triggerMCPDiscovery();
      setMcpStatus(statusRes);
      const toolsRes = await fetchToolsRegistry();
      setToolsCatalog(toolsRes.tools);
      const auditRes = await fetchAuditLogs(100);
      setAuditLogs(auditRes.logs);
    } catch (err) {
      setLastError(err instanceof Error ? err.message : "Failed to run MCP discovery");
    }
  }, []);

  const submitApprovalDecision = useCallback(
    async (approvalId: string, approved: boolean, note = ""): Promise<{ ok: boolean; error?: string }> => {
      try {
        setLastError(null);
        const updated = await decideApproval(approvalId, approved, note);
        setApprovals((prev) => prev.map((a) => (a.id === updated.id ? updated : a)));
        setActiveApprovalModal((prev) => (prev?.id === updated.id ? null : prev));
        await refreshWorkspaceData();
        return { ok: true };
      } catch (err) {
        const msg = err instanceof Error ? err.message : "Failed to record approval decision";
        setLastError(msg);
        return { ok: false, error: msg };
      }
    },
    [refreshWorkspaceData]
  );

  const approveActiveRun = useCallback(
    async (approved: boolean, note = "") => {
      if (!activeRun || activeRun.status !== "awaiting_approval") return;
      const pending = approvals.find((a) => a.task_id === activeRun.id && a.status === "pending");
      if (pending) {
        await submitApprovalDecision(pending.id, approved, note);
        return;
      }
      try {
        await approveBackendTask(activeRun.id, approved, note);
        await refreshWorkspaceData();
      } catch (err) {
        setLastError(err instanceof Error ? err.message : "Failed to submit approval");
      }
    },
    [activeRun, approvals, refreshWorkspaceData, submitApprovalDecision]
  );

  const resumeActiveVerification = useCallback(async () => {
    if (!activeRun || !activeRun.canResumeVerification) return;
    try {
      setLastError(null);
      await resumeTaskVerification(activeRun.id);
      const detail = await fetchTaskDetail(activeRun.id);
      applyTaskDetail(detail);
      attachTaskStream(activeRun.id);
    } catch (err) {
      setLastError(err instanceof Error ? err.message : "Failed to resume verification");
    }
  }, [activeRun, applyTaskDetail, attachTaskStream]);

  const cancelActiveRun = useCallback(async () => {
    if (
      !activeRun ||
      (activeRun.status !== "running" &&
        activeRun.status !== "pending" &&
        activeRun.status !== "awaiting_approval")
    ) {
      return;
    }
    try {
      await cancelBackendTask(activeRun.id);
    } catch (err) {
      setLastError(err instanceof Error ? err.message : "Failed to cancel task");
    }
  }, [activeRun]);

  const executeDemoTask = useCallback(
    async ({
      prompt,
      category,
      file,
      simulateFailure = false,
      executionMode,
    }: {
      prompt: string;
      category: TaskCategory;
      file?: File | null;
      simulateFailure?: boolean;
      executionMode?: "demo" | "live";
    }): Promise<{ ok: boolean; error?: string }> => {
      const trimmed = prompt.trim();
      if (!trimmed) {
        return { ok: false, error: "Task description cannot be empty." };
      }

      try {
        setLastError(null);
        let uploadId: string | null = null;
        if (file) {
          const check = validateAttachment(file);
          if (!check.valid) {
            return { ok: false, error: check.error };
          }
          setUploadProgress(0);
          const uploaded = await uploadFileToBackend(file, (pct) => setUploadProgress(pct));
          setUploadProgress(null);
          uploadId = uploaded.id;
          setKnowledgeItems((prev) => [
            mapUpload(uploaded),
            ...prev.filter((i) => i.id !== uploaded.id),
          ]);
        }

        const created = await createBackendTask({
          instruction: trimmed,
          category,
          upload_id: uploadId,
          human_approval_required: humanApprovalRequired,
          simulate_failure: simulateFailure,
          execution_mode: executionMode,
        });

        applyTaskDetail(created);
        setHistory((prev) => [mapTask(created), ...prev.filter((t) => t.id !== created.id)]);
        attachTaskStream(created.id);
        return { ok: true };
      } catch (err) {
        setUploadProgress(null);
        const msg = err instanceof Error ? err.message : "Failed to submit task to backend";
        setLastError(msg);
        return { ok: false, error: msg };
      }
    },
    [applyTaskDetail, attachTaskStream, humanApprovalRequired]
  );

  const stats = useMemo(() => {
    return {
      totalAgents: analytics?.total_agents ?? AGENT_DEFINITIONS.length,
      tasksExecuted: analytics?.total_tasks ?? history.length,
      demoTasks: analytics?.demo_tasks ?? history.filter((t) => t.isDemo).length,
      liveTasks: analytics?.live_tasks ?? history.filter((t) => !t.isDemo).length,
      avgExecutionSeconds: analytics?.avg_execution_seconds ?? null,
      successRate: analytics?.success_rate ?? null,
    };
  }, [analytics, history]);

  const pendingApprovalCount = useMemo(
    () => approvals.filter((a) => a.status === "pending").length,
    [approvals]
  );

  const canOperate = Boolean(authUser && (authUser.role === "admin" || authUser.role === "operator"));
  const isAdmin = Boolean(authUser && authUser.role === "admin");

  const value = useMemo<AgentOSContextValue>(
    () => ({
      authUser,
      authStatus,
      authLoading,
      canOperate,
      isAdmin,
      login,
      register,
      loginWithOidc,
      logout,
      refreshAuth,
      health,
      refreshHealth,
      refreshWorkspaceData,
      mcpStatus,
      runMCPDiscovery,
      toolsCatalog,
      toolHistory,
      approvals,
      pendingApprovalCount,
      activeApprovalModal,
      setActiveApprovalModal,
      submitApprovalDecision,
      auditLogs,
      agentStates,
      toolStates,
      uploadProgress,
      setSingleAgentState,
      resetAllAgentStates,
      activeRun,
      history,
      logs,
      artifacts,
      knowledgeItems,
      analytics,
      lastError,
      addKnowledgeFile,
      removeKnowledgeFile,
      executeDemoTask,
      approveActiveRun,
      resumeActiveVerification,
      cancelActiveRun,
      humanApprovalRequired,
      setHumanApprovalRequired,
      reducedMotionOverride,
      setReducedMotionOverride,
      stats,
    }),
    [
      authUser,
      authStatus,
      authLoading,
      canOperate,
      isAdmin,
      login,
      register,
      loginWithOidc,
      logout,
      refreshAuth,
      health,
      refreshHealth,
      refreshWorkspaceData,
      mcpStatus,
      runMCPDiscovery,
      toolsCatalog,
      toolHistory,
      approvals,
      pendingApprovalCount,
      activeApprovalModal,
      submitApprovalDecision,
      auditLogs,
      agentStates,
      toolStates,
      uploadProgress,
      setSingleAgentState,
      resetAllAgentStates,
      activeRun,
      history,
      logs,
      artifacts,
      knowledgeItems,
      analytics,
      lastError,
      addKnowledgeFile,
      removeKnowledgeFile,
      executeDemoTask,
      approveActiveRun,
      resumeActiveVerification,
      cancelActiveRun,
      humanApprovalRequired,
      reducedMotionOverride,
      stats,
    ]
  );

  return <AgentOSContext.Provider value={value}>{children}</AgentOSContext.Provider>;
};

export function useAgentOS(): AgentOSContextValue {
  const ctx = useContext(AgentOSContext);
  if (!ctx) {
    throw new Error("useAgentOS must be used within AgentOSProvider");
  }
  return ctx;
}
