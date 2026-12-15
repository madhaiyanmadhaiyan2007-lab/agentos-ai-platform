import React, { useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { motion } from "framer-motion";
import {
  Activity,
  AlertCircle,
  ArrowRight,
  Bot,
  CheckCircle2,
  ChevronRight,
  Clock,
  Cpu,
  Download,
  Eye,
  FileSpreadsheet,
  FileText,
  Layers,
  Paperclip,
  Play,
  RotateCcw,
  ShieldCheck,
  Sparkles,
  Square,
  Terminal,
  TrendingUp,
  Wrench,
  X,
} from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { AppShell } from "../components/layout/AppShell";
import { RobotMascot3D } from "../components/common/RobotMascot3D";
import { AGENT_THEMES, AgentCard } from "../components/agents/AgentCard";
import { ToolInsightsPanel } from "../components/dashboard/ToolInsightsPanel";
import {
  AGENT_DEFINITIONS,
  ALLOWED_UPLOAD_EXTENSIONS,
  QUICK_TASK_SUGGESTIONS,
} from "../data/agents";
import { useAgentOS, validateAttachment } from "../context/AgentOSContext";
import type { TaskCategory } from "../types/agentos";

const PIE_COLORS: Record<TaskCategory, string> = {
  Research: "#06B6D4",
  "Data Analysis": "#3B82F6",
  "Report Generation": "#8B5CF6",
  "Project Planning": "#10B981",
};

function classifyFailureBadge(errorMessage?: string | null): { label: string; toneClass: string } {
  const lower = (errorMessage ?? "").toLowerCase();
  if (
    lower.includes("budget exhausted") ||
    lower.includes("call limit") ||
    lower.includes("call cap") ||
    lower.includes("call allowance")
  ) {
    return {
      label: "Model Budget Exhausted",
      toneClass: "border-amber-400/40 bg-amber-500/15 text-amber-200",
    };
  }
  if (lower.includes("503") || lower.includes("502") || lower.includes("504") || lower.includes("high demand") || lower.includes("unavailable")) {
    return {
      label: "Gemini 503 Unavailable",
      toneClass: "border-rose-400/40 bg-rose-500/15 text-rose-200",
    };
  }
  if (lower.includes("429") || lower.includes("rate limit") || lower.includes("quota")) {
    return {
      label: "Rate Limit (429)",
      toneClass: "border-amber-400/40 bg-amber-500/15 text-amber-200",
    };
  }
  if (lower.includes("timeout") || lower.includes("timed out") || lower.includes("network")) {
    return {
      label: "Network / Timeout",
      toneClass: "border-amber-400/40 bg-amber-500/15 text-amber-200",
    };
  }
  if (lower.includes("401") || lower.includes("403") || lower.includes("authentication")) {
    return {
      label: "Auth Error (401/403)",
      toneClass: "border-rose-400/40 bg-rose-500/15 text-rose-200",
    };
  }
  return {
    label: "Execution Error",
    toneClass: "border-rose-400/40 bg-rose-500/15 text-rose-200",
  };
}

export const MissionControlPage: React.FC = () => {
  const {
    authUser,
    canOperate,
    health,
    agentStates,
    toolStates,
    uploadProgress,
    activeRun,
    approvals,
    setActiveApprovalModal,
    history,
    logs,
    analytics,
    lastError,
    executeDemoTask,
    approveActiveRun,
    resumeActiveVerification,
    cancelActiveRun,
    stats,
  } = useAgentOS();

  const [prompt, setPrompt] = useState("");
  const [category, setCategory] = useState<TaskCategory>("Research");
  const [selectedMode, setSelectedMode] = useState<"auto" | "demo">("auto");
  const [attachedFile, setAttachedFile] = useState<File | null>(null);
  const [filePreviewLines, setFilePreviewLines] = useState<string[]>([]);
  const [isDraggingFile, setIsDraggingFile] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [chartScope, setChartScope] = useState<"session" | "7days">("7days");
  const [previewPdf, setPreviewPdf] = useState<{
    title: string;
    inlineUrl: string;
    downloadUrl: string;
    fileName: string;
  } | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const isRunning = activeRun?.status === "running" || activeRun?.status === "pending";
  const isAwaitingApproval = activeRun?.status === "awaiting_approval";
  const isLiveBackend = health.status === "ok" && health.mode === "live";
  const isAdmin = authUser?.role === "admin";
  const progress = activeRun?.progress ?? 0;

  const handleSelectedAttachment = async (file: File | null) => {
    if (!file) return;
    const validation = validateAttachment(file);
    if (!validation.valid) {
      setFormError(validation.error ?? "Invalid file");
      return;
    }
    setFormError(null);
    setAttachedFile(file);
    if (file.name.toLowerCase().endsWith(".csv")) {
      setCategory("Data Analysis");
    }
    try {
      const sample = await file.slice(0, 1536).text();
      setFilePreviewLines(sample.split(/\r?\n/).slice(0, 4).filter(Boolean));
    } catch {
      setFilePreviewLines([]);
    }
  };

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0] ?? null;
    void handleSelectedAttachment(file);
    if (!file) e.target.value = "";
  };

  const handleExecute = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!canOperate) {
      setFormError(`Read-only role '${authUser?.role ?? "viewer"}' cannot execute new tasks.`);
      return;
    }
    if (isRunning) return;
    if (prompt.trim().length < 3) {
      setFormError("Please enter at least 3 characters or choose an example suggestion below.");
      return;
    }
    setFormError(null);
    const executionMode = selectedMode === "demo" || !isLiveBackend || !isAdmin ? "demo" : "live";
    const res = await executeDemoTask({ prompt, category, file: attachedFile, executionMode });
    if (!res.ok && res.error) {
      setFormError(res.error);
    }
  };

  const barChartData = useMemo(() => {
    if (analytics?.daily_counts?.length) {
      return analytics.daily_counts.map((d) => ({
        day: d.day,
        tasks: d.total_tasks,
      }));
    }
    const days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
    return days.map((day) => ({ day, tasks: 0 }));
  }, [analytics]);

  const distributionData = useMemo(() => {
    if (analytics?.category_distribution?.length) {
      return analytics.category_distribution.map((item) => ({
        name: item.category as TaskCategory,
        value: item.total_count,
        color: PIE_COLORS[item.category as TaskCategory] ?? "#8B5CF6",
      }));
    }
    return (Object.keys(PIE_COLORS) as TaskCategory[]).map((cat) => ({
      name: cat,
      value: 0,
      color: PIE_COLORS[cat],
    }));
  }, [analytics]);

  const activeDistribution = distributionData.filter((d) => d.value > 0);

  return (
    <AppShell breadcrumb="MISSION CONTROL">
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-5">
        {/* LEFT COLUMN */}
        <div className="xl:col-span-8 space-y-5 min-w-0">
          {/* Hero Row */}
          <div className="relative flex flex-col sm:flex-row sm:items-center justify-between gap-4 pt-1">
            <div className="space-y-3.5 min-w-0">
              <div>
                <h1 className="text-3xl sm:text-[2.5rem] font-extrabold tracking-tight leading-none">
                  <span className="text-white">Mission </span>
                  <span className="text-gradient-brand">Control</span>
                </h1>
                <p className="mt-2 text-sm text-slate-300/85 max-w-xl">
                  Your autonomous AI workforce for intelligent task automation.
                </p>
              </div>

              <div className="flex flex-wrap gap-2">
                {[
                  { icon: Layers, label: "Multi-Agent AI", tint: "text-violet-400" },
                  { icon: Wrench, label: "Tool Integration", tint: "text-cyan-400" },
                  { icon: Cpu, label: "Autonomous Execution", tint: "text-amber-400" },
                  { icon: ShieldCheck, label: "Human-in-the-loop", tint: "text-emerald-400" },
                ].map((pill) => (
                  <span
                    key={pill.label}
                    className="inline-flex items-center gap-1.5 rounded-full border border-slate-700/80 bg-[#111827]/85 px-3 py-1 text-xs font-medium text-slate-200 shadow-sm"
                  >
                    <pill.icon className={`h-3.5 w-3.5 ${pill.tint}`} />
                    {pill.label}
                  </span>
                ))}
              </div>
            </div>

            <div className="shrink-0 self-center sm:self-auto">
              <RobotMascot3D size="sm" active={isRunning} />
            </div>
          </div>

          {/* 4 KPI Cards Row */}
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3.5">
            <motion.div whileHover={{ y: -3 }} className="glass-panel rounded-2xl p-4">
              <div className="flex items-center justify-between">
                <span className="text-xs font-medium text-slate-400">AI Agents</span>
                <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-violet-500/15 border border-violet-400/30">
                  <Bot className="h-4 w-4 text-violet-300" />
                </div>
              </div>
              <div className="mt-2.5 flex items-baseline justify-between gap-2">
                <span className="text-2xl font-bold tabular-nums text-white">0{stats.totalAgents}</span>
                <span className={`text-[11px] font-medium ${isLiveBackend ? "text-emerald-400" : "text-amber-300"}`}>
                  {isLiveBackend ? "LangGraph Ready" : "Demo Config"}
                </span>
              </div>
            </motion.div>

            <motion.div whileHover={{ y: -3 }} className="glass-panel rounded-2xl p-4">
              <div className="flex items-center justify-between">
                <span className="text-xs font-medium text-slate-400">Tasks Executed</span>
                <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-cyan-500/15 border border-cyan-400/30">
                  <CheckCircle2 className="h-4 w-4 text-cyan-300" />
                </div>
              </div>
              <div className="mt-2.5 flex items-baseline justify-between gap-2">
                <span className="text-2xl font-bold tabular-nums text-white">{stats.tasksExecuted}</span>
                <span className="text-[11px] font-medium text-cyan-300">
                  {stats.tasksExecuted > 0
                    ? `${stats.demoTasks} Demo · ${stats.liveTasks} Live`
                    : "No runs yet"}
                </span>
              </div>
            </motion.div>

            <motion.div whileHover={{ y: -3 }} className="glass-panel rounded-2xl p-4">
              <div className="flex items-center justify-between">
                <span className="text-xs font-medium text-slate-400">Avg. Execution Time</span>
                <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-blue-500/15 border border-blue-400/30">
                  <Clock className="h-4 w-4 text-blue-300" />
                </div>
              </div>
              <div className="mt-2.5 flex items-baseline justify-between gap-2">
                <span className="text-2xl font-bold tabular-nums text-white">
                  {stats.avgExecutionSeconds !== null ? `${stats.avgExecutionSeconds} s` : "—"}
                </span>
                <span className="text-[11px] text-slate-400">
                  {stats.avgExecutionSeconds !== null ? "Session avg" : "Awaiting run"}
                </span>
              </div>
            </motion.div>

            <motion.div whileHover={{ y: -3 }} className="glass-panel rounded-2xl p-4">
              <div className="flex items-center justify-between">
                <span className="text-xs font-medium text-slate-400">Success Rate</span>
                <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-emerald-500/15 border border-emerald-400/30">
                  <TrendingUp className="h-4 w-4 text-emerald-300" />
                </div>
              </div>
              <div className="mt-2.5 flex items-baseline justify-between gap-2">
                <span className="text-2xl font-bold tabular-nums text-white">
                  {stats.successRate !== null ? `${stats.successRate}%` : "—"}
                </span>
                <span className="text-[11px] text-slate-400">
                  {stats.successRate !== null ? "Verified" : "No history"}
                </span>
              </div>
            </motion.div>
          </div>

          {/* Natural-Language Task Input Card (Supports Drag-and-Drop CSV/Docs) */}
          <div
            className="animated-border-wrap"
            onDragOver={(e) => {
              e.preventDefault();
              setIsDraggingFile(true);
            }}
            onDragLeave={() => setIsDraggingFile(false)}
            onDrop={(e) => {
              e.preventDefault();
              setIsDraggingFile(false);
              void handleSelectedAttachment(e.dataTransfer.files?.[0] ?? null);
            }}
          >
            <form
              onSubmit={handleExecute}
              className={`rounded-2xl bg-[#0C1225]/95 p-4 sm:p-5 space-y-3.5 transition-colors ${
                isDraggingFile ? "ring-2 ring-cyan-400/70 bg-[#101936]" : ""
              }`}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Sparkles className="h-4 w-4 text-violet-400" />
                  <h2 className="text-sm font-semibold text-white">What should your agents do?</h2>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    disabled={!canOperate}
                    onClick={() => setSelectedMode("auto")}
                    className={`rounded-full border px-2.5 py-0.5 text-[10px] font-semibold transition-colors disabled:opacity-50 disabled:cursor-not-allowed ${
                      selectedMode === "auto" && isLiveBackend && isAdmin
                        ? "border-emerald-400/50 bg-emerald-500/15 text-emerald-300"
                        : selectedMode === "auto"
                          ? "border-amber-400/40 bg-amber-500/10 text-amber-300"
                          : "border-slate-700 bg-slate-900 text-slate-400 hover:text-slate-200"
                    }`}
                  >
                    {isLiveBackend
                      ? isAdmin
                        ? `Live AI (${health.gemini_model ?? "Gemini"})`
                        : "Live AI (Admin Only)"
                      : "Auto (Demo)"}
                  </button>
                  <button
                    type="button"
                    disabled={!canOperate}
                    onClick={() => setSelectedMode("demo")}
                    className={`rounded-full border px-2.5 py-0.5 text-[10px] font-semibold transition-colors disabled:opacity-50 disabled:cursor-not-allowed ${
                      selectedMode === "demo"
                        ? "border-amber-400/50 bg-amber-500/15 text-amber-300"
                        : "border-slate-700 bg-slate-900 text-slate-400 hover:text-slate-200"
                    }`}
                  >
                    Demo Fallback
                  </button>
                </div>
              </div>

              {!canOperate && (
                <div className="flex items-center gap-2 rounded-xl border border-amber-400/35 bg-amber-500/10 px-3 py-2 text-xs text-amber-200">
                  <AlertCircle className="h-3.5 w-3.5 shrink-0 text-amber-300" />
                  <span>
                    Read-only Viewer mode: you can inspect workflows, analytics, and PDF/Excel report previews, while new AI task execution is disabled.
                  </span>
                </div>
              )}

              <div className="flex flex-col sm:flex-row gap-2.5">
                <div className="relative flex-1 flex items-center rounded-xl border border-slate-700/80 bg-[#080B16]/90 px-3.5 py-2.5 focus-within:border-violet-400/80 focus-within:shadow-[0_0_20px_rgba(139,92,246,0.2)] transition-all">
                  <input
                    type="text"
                    value={prompt}
                    disabled={!canOperate}
                    onChange={(e) => {
                      setPrompt(e.target.value);
                      if (formError) setFormError(null);
                    }}
                    placeholder={
                      canOperate
                        ? "Describe your task in natural language..."
                        : "Read-only viewer role — task submission disabled"
                    }
                    aria-label="Describe your task in natural language"
                    className="w-full bg-transparent text-sm text-white placeholder:text-slate-500 focus:outline-none pr-10 disabled:opacity-60 disabled:cursor-not-allowed"
                  />
                  <input
                    ref={fileInputRef}
                    type="file"
                    disabled={!canOperate}
                    accept={ALLOWED_UPLOAD_EXTENSIONS.join(",")}
                    onChange={handleFileChange}
                    className="hidden"
                    aria-label="Attach dataset or document"
                  />
                  <button
                    type="button"
                    disabled={!canOperate}
                    onClick={() => fileInputRef.current?.click()}
                    title={
                      !canOperate
                        ? `Role '${authUser?.role ?? "viewer"}' is read-only`
                        : `Attach file (${ALLOWED_UPLOAD_EXTENSIONS.join(", ")}, max 10 MB)`
                    }
                    className="ml-2 inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-lg text-slate-400 hover:bg-slate-800 hover:text-cyan-300 disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
                  >
                    <Paperclip className="h-4 w-4" />
                  </button>
                </div>

                {isRunning || isAwaitingApproval ? (
                  <button
                    type="button"
                    onClick={() => void cancelActiveRun()}
                    className="inline-flex items-center justify-center gap-2 rounded-xl border border-rose-500/50 bg-rose-500/20 px-5 py-2.5 text-sm font-semibold text-rose-200 hover:bg-rose-500/30 transition-colors"
                  >
                    <Square className="h-4 w-4 fill-current" />
                    Cancel
                  </button>
                ) : (
                  <button
                    type="submit"
                    disabled={!canOperate}
                    title={!canOperate ? `Role '${authUser?.role ?? "viewer"}' is read-only` : undefined}
                    className="inline-flex items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-[#8B5CF6] via-[#7C3AED] to-[#6366F1] px-5 py-2.5 text-sm font-semibold text-white shadow-[0_0_24px_rgba(139,92,246,0.48)] hover:brightness-110 disabled:opacity-50 disabled:cursor-not-allowed transition-all"
                  >
                    <Play className="h-4 w-4 fill-current" />
                    {canOperate ? "Execute Task" : "Read-Only Viewer"}
                  </button>
                )}
              </div>

              {attachedFile && (
                <div className="rounded-xl border border-cyan-500/35 bg-cyan-500/10 p-2.5 text-xs text-cyan-200 space-y-1.5">
                  <div className="flex items-center justify-between">
                    <span>
                      Attached: <strong>{attachedFile.name}</strong> (
                      {(attachedFile.size / 1024).toFixed(1)} KB)
                    </span>
                    <button
                      type="button"
                      onClick={() => {
                        setAttachedFile(null);
                        setFilePreviewLines([]);
                      }}
                      className="text-cyan-300 hover:text-white"
                      aria-label="Remove attached file"
                    >
                      <X className="h-3.5 w-3.5" />
                    </button>
                  </div>
                  {uploadProgress !== null && (
                    <div className="space-y-1">
                      <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-800">
                        <div
                          className="h-full bg-cyan-400 transition-all"
                          style={{ width: `${uploadProgress}%` }}
                        />
                      </div>
                      <p className="text-[10px] text-cyan-300">Uploading... {uploadProgress}%</p>
                    </div>
                  )}
                  {filePreviewLines.length > 0 && (
                    <pre className="overflow-x-auto rounded-lg bg-[#080B16]/85 p-2 font-mono text-[10px] text-slate-300">
                      {filePreviewLines.join("\n")}
                    </pre>
                  )}
                </div>
              )}

              {isAwaitingApproval && (
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 rounded-xl border border-amber-400/50 bg-amber-500/10 px-4 py-3 text-xs">
                  <div className="space-y-0.5">
                    <p className="font-semibold text-amber-200">Human-in-the-Loop Approval Required</p>
                    <p className="text-amber-100/80">
                      {activeRun?.approvalReason || "Operator approval required before proceeding."}
                    </p>
                  </div>
                  <div className="flex flex-wrap items-center gap-2 shrink-0">
                    {approvals.find((a) => a.task_id === activeRun?.id && a.status === "pending") && (
                      <button
                        type="button"
                        onClick={() => {
                          const pending = approvals.find(
                            (a) => a.task_id === activeRun?.id && a.status === "pending"
                          );
                          if (pending) setActiveApprovalModal(pending);
                        }}
                        className="rounded-lg border border-amber-400/50 bg-slate-900/90 px-3 py-1.5 font-semibold text-amber-200 hover:bg-slate-800 transition-colors"
                      >
                        Review Details
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => void approveActiveRun(true)}
                      className="rounded-lg bg-emerald-500 px-3 py-1.5 font-semibold text-slate-950 hover:bg-emerald-400 transition-colors"
                    >
                      Approve & Continue
                    </button>
                    <button
                      type="button"
                      onClick={() => void approveActiveRun(false, "Rejected by operator")}
                      className="rounded-lg border border-rose-400/50 bg-rose-500/20 px-3 py-1.5 font-semibold text-rose-200 hover:bg-rose-500/30 transition-colors"
                    >
                      Reject
                    </button>
                  </div>
                </div>
              )}

              {(formError || lastError) && (
                <p className="flex items-center gap-1.5 text-xs text-rose-400" role="alert">
                  <AlertCircle className="h-3.5 w-3.5 shrink-0" />
                  {formError ?? lastError}
                </p>
              )}

              {isRunning && activeRun?.retryNotice && (
                <div className="flex items-center gap-2 rounded-lg border border-amber-400/40 bg-amber-500/10 px-3 py-1.5 text-xs text-amber-200">
                  <AlertCircle className="h-3.5 w-3.5 shrink-0 text-amber-300" />
                  <span>{activeRun.retryNotice}</span>
                </div>
              )}

              <div className="flex flex-wrap items-center gap-2 pt-0.5">
                <span className="text-[11px] text-slate-400">Try an example:</span>
                {QUICK_TASK_SUGGESTIONS.map((item) => (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => {
                      setPrompt(item.prompt);
                      setCategory(item.category);
                      setFormError(null);
                    }}
                    className="rounded-lg border border-slate-700/80 bg-[#0A0F1F]/90 px-2.5 py-1 text-[11px] font-medium text-slate-300 hover:border-violet-400/60 hover:text-white transition-colors"
                  >
                    {item.label}
                  </button>
                ))}
              </div>
            </form>
          </div>

          {/* Live Agent Workflow Pipeline */}
          <div className="glass-panel rounded-2xl p-4 sm:p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2.5">
                <Activity className="h-4 w-4 text-violet-400" />
                <h2 className="text-sm font-semibold text-white">Live Agent Workflow</h2>
                <span
                  className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${
                    isRunning
                      ? "border-emerald-400/45 bg-emerald-500/15 text-emerald-300"
                      : activeRun?.status === "completed"
                        ? "border-violet-400/45 bg-violet-500/15 text-violet-200"
                        : activeRun?.status === "failed"
                          ? "border-rose-400/45 bg-rose-500/15 text-rose-300"
                          : "border-slate-700 bg-slate-800/80 text-slate-300"
                  }`}
                >
                  <span
                    className={`h-1.5 w-1.5 rounded-full ${
                      isRunning
                        ? "bg-emerald-400 animate-pulse"
                        : activeRun?.status === "completed"
                          ? "bg-violet-400"
                          : activeRun?.status === "failed"
                            ? "bg-rose-400"
                            : "bg-slate-400"
                    }`}
                  />
                  {isRunning
                    ? activeRun?.isDemo
                      ? "Demo Executing..."
                      : "LangGraph Executing..."
                    : isAwaitingApproval
                      ? "Awaiting Approval"
                      : activeRun?.status === "completed"
                        ? activeRun.isDemo
                          ? "Demo Completed"
                          : "AI Completed"
                        : activeRun?.status === "failed"
                          ? "Failed"
                          : activeRun?.status === "cancelled"
                            ? "Cancelled"
                            : isLiveBackend
                              ? "Live AI Ready"
                              : "Demo Idle"}
                </span>
              </div>

              <div className="flex items-center gap-3 text-xs text-slate-400">
                <span className="font-mono">
                  Execution ID: <strong className="text-slate-200">{activeRun?.id ?? "Ready"}</strong>
                </span>
                <Link
                  to="/workflow"
                  className="hidden sm:inline-flex items-center gap-1 text-cyan-400 hover:text-cyan-300 font-medium"
                >
                  Graph View <ArrowRight className="h-3 w-3" />
                </Link>
              </div>
            </div>

            {/* 5 Connected Agent Cards with Animated Connectors */}
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3.5 items-stretch">
              {AGENT_DEFINITIONS.map((agent, index) => {
                const runtime = agentStates[agent.id];
                const isEdgeActive =
                  runtime.status === "completed" || runtime.status === "running";
                const isStreaming = runtime.status === "running";

                return (
                  <div key={agent.id} className="relative flex items-stretch">
                    <div className="w-full">
                      <AgentCard
                        agent={agent}
                        status={runtime.status}
                        statusMessage={runtime.progressMessage}
                        compact
                      />
                    </div>
                    {index < AGENT_DEFINITIONS.length - 1 && (
                      <div
                        className="hidden lg:flex items-center justify-center w-4 -mr-4 z-10 pointer-events-none"
                        aria-hidden="true"
                      >
                        <div className="relative flex items-center w-full h-4">
                          <div
                            className={`h-[2px] w-full overflow-hidden rounded-full ${
                              isEdgeActive
                                ? "bg-gradient-to-r from-violet-400 via-cyan-400 to-emerald-400 shadow-[0_0_8px_rgba(139,92,246,0.65)]"
                                : "bg-slate-700/75"
                            }`}
                          >
                            {isStreaming && (
                              <div className="h-full w-1/2 bg-white/90 animate-flow-pulse" />
                            )}
                          </div>
                          <ChevronRight
                            className={`h-3.5 w-3.5 -ml-1.5 shrink-0 ${
                              isEdgeActive ? "text-cyan-300" : "text-slate-600"
                            }`}
                          />
                        </div>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>

            {/* Progress Bar */}
            <div className="flex items-center gap-3 pt-1">
              <div className="h-2.5 flex-1 overflow-hidden rounded-full bg-slate-800/90 border border-slate-700/60">
                <motion.div
                  className="h-full rounded-full bg-gradient-to-r from-[#8B5CF6] via-[#38BDF8] to-[#10B981] shadow-[0_0_12px_rgba(139,92,246,0.6)]"
                  initial={false}
                  animate={{ width: `${progress}%` }}
                  transition={{ duration: 0.45, ease: "easeOut" }}
                />
              </div>
              <span className="w-11 text-right font-mono text-xs font-semibold tabular-nums text-slate-200">
                {progress}%
              </span>
            </div>
          </div>

          {/* Bottom Split Row: Execution Log + Current Output */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
            <div className="glass-panel rounded-2xl p-4 flex flex-col min-h-[215px]">
              <div className="flex items-center justify-between border-b border-slate-800 pb-2.5 mb-3">
                <div className="flex items-center gap-2">
                  <Terminal className="h-4 w-4 text-cyan-400" />
                  <h3 className="text-sm font-semibold text-white">Execution Log</h3>
                </div>
                <span className="font-mono text-[11px] text-slate-400">{logs.length} lines</span>
              </div>

              {logs.length === 0 ? (
                <div className="flex-1 flex flex-col items-center justify-center text-center py-6 text-xs text-slate-400">
                  <p>No execution logs yet.</p>
                  <p className="mt-1 text-slate-500">
                    Submit a task above to observe demo multi-agent event streaming.
                  </p>
                </div>
              ) : (
                <div className="flex-1 max-h-44 overflow-y-auto space-y-1.5 font-mono text-[11px] pr-1">
                  {logs.map((entry) => (
                    <div key={entry.id} className="flex items-start gap-2 leading-relaxed">
                      <span
                        className={`mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full ${
                          entry.level === "success"
                            ? "bg-emerald-400"
                            : entry.level === "error"
                              ? "bg-rose-400"
                              : entry.level === "warning"
                                ? "bg-amber-400"
                                : "bg-cyan-400"
                        }`}
                      />
                      <span className="text-slate-500 shrink-0">{entry.timestamp}</span>
                      <span className="text-violet-300 shrink-0">[{entry.agent}]</span>
                      <span className="text-slate-200">{entry.message}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="glass-panel rounded-2xl p-4 flex flex-col min-h-[215px]">
              <div className="flex items-center justify-between border-b border-slate-800 pb-2.5 mb-3">
                <div className="flex items-center gap-2">
                  <FileText className="h-4 w-4 text-violet-400" />
                  <h3 className="text-sm font-semibold text-white">Current Output</h3>
                </div>
                <span className="text-[11px] text-slate-400">(Live Preview)</span>
              </div>

              {!activeRun ? (
                <div className="flex-1 flex flex-col items-center justify-center text-center py-6 text-xs text-slate-400">
                  <p>No active output artifact.</p>
                  <p className="mt-1 text-slate-500">
                    Draft summaries and exportable deliverables appear here.
                  </p>
                </div>
              ) : isRunning ? (
                <div className="flex-1 flex items-center justify-between gap-4 rounded-xl border border-violet-500/35 bg-[#0A0F20]/85 p-4">
                  <div className="space-y-1 min-w-0">
                    <span className="inline-block rounded bg-violet-500/20 px-2 py-0.5 text-[10px] font-semibold text-violet-300">
                      DRAFTING (DEMO)
                    </span>
                    <p className="text-sm font-semibold text-white truncate">
                      {activeRun.category} Brief (Draft)
                    </p>
                    <p className="text-xs text-slate-400">Synthesizing structured findings...</p>
                  </div>
                  <div className="relative flex h-12 w-12 shrink-0 items-center justify-center rounded-full border-2 border-violet-500/40 border-t-cyan-400 animate-spin" />
                </div>
              ) : activeRun.output ? (
                <div className="flex-1 flex flex-col justify-between rounded-xl border border-emerald-500/35 bg-[#0A1422]/85 p-3.5 space-y-2.5">
                  <div>
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-sm font-semibold text-white truncate">
                        {activeRun.output.title}
                      </span>
                      <span className="rounded-full bg-emerald-500/15 px-2 py-0.5 text-[10px] font-semibold text-emerald-300">
                        {activeRun.verificationResult?.completeness_score !== undefined
                          ? `Verified ${activeRun.verificationResult.completeness_score}%`
                          : "Verified"}
                      </span>
                    </div>
                    <p className="mt-1 text-xs text-slate-300 line-clamp-3">
                      {activeRun.output.summary}
                    </p>
                  </div>
                  <div className="space-y-2 pt-1.5 border-t border-slate-800/80">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className={`text-[11px] ${activeRun.isDemo ? "text-amber-300" : "text-emerald-300"}`}>
                        {activeRun.isDemo
                          ? "Demo Preview Output"
                          : `${activeRun.modelUsage?.model ?? "Gemini"} · ${activeRun.modelUsage?.total_tokens ?? 0} tokens`}
                      </span>
                      <Link
                        to="/reports"
                        className="inline-flex items-center gap-1 text-xs font-semibold text-cyan-300 hover:text-cyan-200"
                      >
                        All Reports <ArrowRight className="h-3 w-3" />
                      </Link>
                    </div>

                    {activeRun.reports && activeRun.reports.length > 0 && (
                      <div className="flex flex-wrap gap-2">
                        {activeRun.reports.map((rep) => {
                          const isPdf = rep.format.toUpperCase() === "PDF" || rep.fileName?.endsWith(".pdf");
                          const isXlsx = rep.format.toUpperCase() === "XLSX" || rep.fileName?.endsWith(".xlsx");
                          const dlUrl = rep.downloadUrl ?? `/api/reports/${rep.id}/download`;
                          const inlineUrl = `${dlUrl}${dlUrl.includes("?") ? "&" : "?"}inline=true`;
                          return (
                            <React.Fragment key={rep.id}>
                              {isPdf && (
                                <button
                                  type="button"
                                  onClick={() =>
                                    setPreviewPdf({
                                      title: rep.title || "PDF Report Preview",
                                      inlineUrl,
                                      downloadUrl: dlUrl,
                                      fileName: rep.fileName ?? `${rep.id}.pdf`,
                                    })
                                  }
                                  className="inline-flex items-center gap-1.5 rounded-lg border border-violet-500/45 bg-violet-500/15 px-3 py-1.5 text-xs font-semibold text-violet-200 hover:bg-violet-500/25 transition-colors"
                                >
                                  <Eye className="h-3.5 w-3.5" />
                                  Preview PDF
                                </button>
                              )}
                              <a
                                href={dlUrl}
                                download={rep.fileName}
                                className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-[11px] font-semibold transition-colors ${
                                  isPdf
                                    ? "border-rose-400/40 bg-rose-500/15 text-rose-200 hover:bg-rose-500/25"
                                    : isXlsx
                                      ? "border-emerald-400/40 bg-emerald-500/15 text-emerald-200 hover:bg-emerald-500/25"
                                      : "border-violet-400/40 bg-violet-500/15 text-violet-200 hover:bg-violet-500/25"
                                }`}
                              >
                                {isXlsx ? (
                                  <FileSpreadsheet className="h-3.5 w-3.5" />
                                ) : (
                                  <Download className="h-3.5 w-3.5" />
                                )}
                                Download {isPdf ? "PDF" : isXlsx ? "Excel" : "Report"}
                              </a>
                            </React.Fragment>
                          );
                        })}
                      </div>
                    )}
                  </div>
                </div>
              ) : activeRun.status === "failed" ? (
                (() => {
                  const failureBadge = classifyFailureBadge(activeRun.errorMessage);
                  const hasDraftContent = Boolean(
                    activeRun.draftPreview || (activeRun.reports && activeRun.reports.length > 0)
                  );
                  return (
                    <div className="flex-1 flex flex-col justify-between rounded-xl border border-rose-500/40 bg-rose-950/25 p-3.5 text-xs text-rose-200 space-y-2.5">
                      <div className="space-y-2">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className="font-semibold text-rose-300">
                              {activeRun.canResumeVerification ? "Verification Paused / Failed" : "Execution Failed"}
                            </span>
                            <span
                              className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold ${failureBadge.toneClass}`}
                            >
                              {failureBadge.label}
                            </span>
                          </div>
                          {hasDraftContent && (
                            <span className="rounded-full border border-amber-400/40 bg-amber-500/15 px-2 py-0.5 text-[10px] font-semibold text-amber-200">
                              Unverified Draft Preserved
                            </span>
                          )}
                        </div>
                        <p className="text-rose-200/90 leading-relaxed">
                          {activeRun.errorMessage || "Execution halted with an error."}
                        </p>
                        {activeRun.draftPreview?.title && (
                          <div className="rounded-lg border border-slate-800 bg-[#080B16]/80 p-2.5 text-slate-300">
                            <p className="font-semibold text-white truncate">{activeRun.draftPreview.title}</p>
                            {activeRun.draftPreview.summary && (
                              <p className="mt-0.5 text-[11px] text-slate-400 line-clamp-2">
                                {activeRun.draftPreview.summary}
                              </p>
                            )}
                          </div>
                        )}
                        {((activeRun.draftPreview?.artifacts && activeRun.draftPreview.artifacts.length > 0) ||
                          (activeRun.reports && activeRun.reports.length > 0)) && (
                          <div className="flex flex-wrap gap-2 pt-1">
                            {(activeRun.draftPreview?.artifacts && activeRun.draftPreview.artifacts.length > 0
                              ? activeRun.draftPreview.artifacts.map((a) => ({
                                  id: a.id,
                                  format: a.format,
                                  fileName: a.file_name,
                                  title: a.title || activeRun.draftPreview?.title || "Unverified Draft",
                                  downloadUrl:
                                    a.download_url ?? `/api/tasks/${activeRun.id}/draft-artifacts/${a.id}/download`,
                                }))
                              : (activeRun.reports ?? []).map((r) => ({
                                  id: r.id,
                                  format: r.format,
                                  fileName: r.fileName,
                                  title: r.title,
                                  downloadUrl: r.downloadUrl ?? `/api/reports/${r.id}/download`,
                                }))
                            ).map((rep) => {
                              const isPdf = rep.format.toUpperCase() === "PDF" || rep.fileName?.endsWith(".pdf");
                              const isXlsx = rep.format.toUpperCase() === "XLSX" || rep.fileName?.endsWith(".xlsx");
                              const dlUrl = rep.downloadUrl;
                              const inlineUrl = `${dlUrl}${dlUrl.includes("?") ? "&" : "?"}inline=true`;
                              return (
                                <React.Fragment key={rep.id}>
                                  {isPdf && (
                                    <button
                                      type="button"
                                      onClick={() =>
                                        setPreviewPdf({
                                          title: `${rep.title} (Unverified Draft)`,
                                          inlineUrl,
                                          downloadUrl: dlUrl,
                                          fileName: rep.fileName ?? `${rep.id}.pdf`,
                                        })
                                      }
                                      className="inline-flex items-center gap-1.5 rounded-lg border border-amber-400/45 bg-amber-500/15 px-3 py-1.5 text-xs font-semibold text-amber-200 hover:bg-amber-500/25 transition-colors"
                                    >
                                      <Eye className="h-3.5 w-3.5" />
                                      Preview Draft PDF
                                    </button>
                                  )}
                                  <a
                                    href={dlUrl}
                                    download={rep.fileName}
                                    className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900/90 px-2.5 py-1.5 text-[11px] font-semibold text-slate-200 hover:border-amber-400/40 transition-colors"
                                  >
                                    <Download className="h-3.5 w-3.5" />
                                    Download Draft {isPdf ? "PDF" : isXlsx ? "Excel" : "Report"}
                                  </a>
                                </React.Fragment>
                              );
                            })}
                          </div>
                        )}
                      </div>
                      <div className="flex flex-wrap items-center justify-between gap-2 pt-1.5 border-t border-rose-500/20">
                        <span className="text-[11px] text-slate-400">
                          {activeRun.modelUsage?.model_calls !== undefined
                            ? `Model calls used: ${activeRun.modelUsage.model_calls}${
                                activeRun.modelUsage.max_model_calls
                                  ? `/${activeRun.modelUsage.max_model_calls}`
                                  : " calls"
                              }`
                            : "Earlier agent outputs preserved cleanly"}
                        </span>
                        {activeRun.canResumeVerification && canOperate && (
                          <button
                            type="button"
                            onClick={() => void resumeActiveVerification()}
                            className="inline-flex items-center gap-1.5 rounded-lg bg-gradient-to-r from-amber-500 to-violet-600 px-3 py-1.5 text-xs font-semibold text-white hover:brightness-110 transition-all"
                          >
                            <RotateCcw className="h-3.5 w-3.5" />
                            Retry Verification
                          </button>
                        )}
                      </div>
                    </div>
                  );
                })()
              ) : (
                <div className="flex-1 flex items-center justify-center text-xs text-slate-400">
                  Run ended with status: <strong className="ml-1 text-slate-200">{activeRun.status}</strong>
                </div>
              )}
            </div>
          </div>

          {/* Phase 5 Tools, Dataset Summary, Interactive Charts & Web Sources */}
          <ToolInsightsPanel
            toolStates={toolStates}
            sources={activeRun?.researchSources}
            analysis={activeRun?.analysisResults}
            charts={activeRun?.chartsMetadata}
          />
        </div>

        {/* RIGHT COLUMN */}
        <div className="xl:col-span-4 space-y-5 min-w-0">
          {/* System Status (Honest Demo vs Backend API distinction) */}
          <div className="glass-panel rounded-2xl p-4 sm:p-5">
            <div className="flex items-center justify-between border-b border-slate-800 pb-3 mb-3">
              <h2 className="text-sm font-semibold text-white">System Status</h2>
              <span
                className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-[11px] font-medium ${
                  isLiveBackend
                    ? "bg-emerald-500/15 text-emerald-300 border border-emerald-400/30"
                    : health.status === "ok"
                      ? "bg-amber-500/15 text-amber-300 border border-amber-400/30"
                      : "bg-rose-500/15 text-rose-300 border border-rose-400/30"
                }`}
              >
                <span
                  className={`h-1.5 w-1.5 rounded-full ${
                    isLiveBackend
                      ? "bg-emerald-400"
                      : health.status === "ok"
                        ? "bg-amber-400"
                        : "bg-rose-400"
                  }`}
                />
                {isLiveBackend
                  ? "API Connected · Live AI"
                  : health.status === "ok"
                    ? "API Connected · Demo"
                    : "API Offline"}
              </span>
            </div>

            <div className="space-y-2">
              {AGENT_DEFINITIONS.map((agent) => {
                const st = agentStates[agent.id].status;
                const theme = AGENT_THEMES[agent.id];
                const label =
                  st === "running"
                    ? "Running"
                    : st === "pending"
                      ? "Queued"
                      : st === "skipped"
                        ? "Skipped"
                        : st === "failed"
                          ? "Failed"
                          : st === "completed"
                            ? "Completed"
                            : isLiveBackend
                              ? "LangGraph Ready"
                              : "Demo Standby";
                const color =
                  st === "running"
                    ? theme.labelColor
                    : st === "failed"
                      ? "text-rose-400"
                      : st === "completed"
                        ? "text-emerald-400"
                        : st === "skipped"
                          ? "text-slate-500"
                          : isLiveBackend
                            ? "text-emerald-300/90"
                            : "text-slate-400";
                return (
                  <div
                    key={agent.id}
                    className="flex items-center justify-between rounded-xl border border-slate-800/80 bg-[#090D1C]/75 px-3 py-2 text-xs"
                  >
                    <span className="flex items-center gap-2 font-medium text-slate-200">
                      <span className={`h-2 w-2 rounded-full ${theme.dotColor}`} />
                      {agent.name}
                    </span>
                    <span className={`font-medium ${color}`}>{label}</span>
                  </div>
                );
              })}
            </div>
            <p className="mt-3 text-[11px] text-slate-500">
              {isLiveBackend
                ? `Active model: ${health.gemini_model ?? "Gemini"} (LangGraph conditional routing).`
                : "Demo Mode active. Configure GEMINI_API_KEY & DEMO_MODE=false for Live AI."}
            </p>
          </div>

          {/* Task Analytics Bar Chart */}
          <div className="glass-panel rounded-2xl p-4 sm:p-5">
            <div className="flex items-center justify-between mb-3">
              <h2 className="text-sm font-semibold text-white">Task Analytics</h2>
              <select
                value={chartScope}
                onChange={(e) => setChartScope(e.target.value as "session" | "7days")}
                aria-label="Task analytics timeframe"
                className="rounded-lg border border-slate-700/80 bg-[#0A0F1F] px-2.5 py-1 text-[11px] text-slate-300 focus:outline-none focus:border-violet-500"
              >
                <option value="7days">Last 7 Days</option>
                <option value="session">This Session</option>
              </select>
            </div>

            {history.length === 0 ? (
              <div className="flex h-44 flex-col items-center justify-center rounded-xl border border-dashed border-slate-800 bg-[#090D1C]/55 px-4 text-center">
                <p className="text-xs font-medium text-slate-300">No execution data recorded yet</p>
                <p className="mt-1 text-[11px] text-slate-500">
                  Run a demo task to populate real session chart metrics.
                </p>
              </div>
            ) : (
              <div className="h-44 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={barChartData} margin={{ top: 8, right: 6, left: -24, bottom: 0 }}>
                    <defs>
                      <linearGradient id="taskBarGrad" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="0%" stopColor="#A855F7" />
                        <stop offset="65%" stopColor="#8B5CF6" />
                        <stop offset="100%" stopColor="#38BDF8" stopOpacity={0.85} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="rgba(148,163,184,0.1)" />
                    <XAxis dataKey="day" stroke="#64748B" fontSize={11} tickLine={false} axisLine={false} />
                    <YAxis allowDecimals={false} stroke="#64748B" fontSize={11} tickLine={false} axisLine={false} />
                    <Tooltip
                      cursor={{ fill: "rgba(139,92,246,0.08)" }}
                      contentStyle={{
                        backgroundColor: "rgba(15, 23, 42, 0.95)",
                        borderColor: "rgba(139,92,246,0.45)",
                        borderRadius: "0.75rem",
                        fontSize: "12px",
                        color: "#F8FAFC",
                      }}
                    />
                    <Bar
                      dataKey="tasks"
                      fill="url(#taskBarGrad)"
                      radius={[7, 7, 2, 2]}
                      animationDuration={650}
                    />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            )}
          </div>

          {/* Task Distribution Donut Chart */}
          <div className="glass-panel rounded-2xl p-4 sm:p-5">
            <div className="flex items-center justify-between mb-3">
              <h2 className="text-sm font-semibold text-white">Task Distribution</h2>
              <span className="text-[11px] text-slate-400">
                {history.length > 0 ? "Demo Session" : "Empty State"}
              </span>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 items-center gap-3">
              <div className="relative h-36 flex items-center justify-center">
                {activeDistribution.length > 0 ? (
                  <ResponsiveContainer width="100%" height="100%">
                    <PieChart>
                      <Pie
                        data={activeDistribution}
                        dataKey="value"
                        nameKey="name"
                        innerRadius={38}
                        outerRadius={56}
                        paddingAngle={4}
                        cornerRadius={4}
                        stroke="none"
                        animationDuration={650}
                      >
                        {activeDistribution.map((entry) => (
                          <Cell key={entry.name} fill={entry.color} />
                        ))}
                      </Pie>
                      <Tooltip
                        contentStyle={{
                          backgroundColor: "rgba(15, 23, 42, 0.95)",
                          borderColor: "rgba(139,92,246,0.45)",
                          borderRadius: "0.75rem",
                          fontSize: "12px",
                          color: "#F8FAFC",
                        }}
                      />
                    </PieChart>
                  </ResponsiveContainer>
                ) : (
                  <div className="h-28 w-28 rounded-full border-[10px] border-slate-800/80 flex items-center justify-center" />
                )}
                <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
                  <span className="text-lg font-bold tabular-nums text-white">{stats.tasksExecuted}</span>
                  <span className="text-[10px] text-slate-400">Tasks</span>
                </div>
              </div>

              <div className="space-y-2 text-xs">
                {distributionData.map((item) => (
                  <div key={item.name} className="flex items-center justify-between gap-2">
                    <span className="flex items-center gap-2 text-slate-300 truncate">
                      <span
                        className="h-2 w-2 rounded-full shrink-0"
                        style={{ backgroundColor: item.color }}
                      />
                      <span className="truncate">{item.name}</span>
                    </span>
                    <span className="font-mono text-slate-200">{item.value}</span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      </div>

      {previewPdf && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
          <div className="glass-panel-purple w-full max-w-4xl rounded-2xl p-5 space-y-3 max-h-[90vh] flex flex-col">
            <div className="flex items-center justify-between gap-3">
              <div className="min-w-0">
                <span className="font-mono text-[11px] text-violet-300">Inline PDF Preview</span>
                <h3 className="text-base font-bold text-white truncate">{previewPdf.title}</h3>
              </div>
              <div className="flex items-center gap-2 shrink-0">
                <a
                  href={previewPdf.downloadUrl}
                  download={previewPdf.fileName}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-gradient-to-r from-[#8B5CF6] to-[#6366F1] px-3 py-1.5 text-xs font-semibold text-white hover:brightness-110 transition-all"
                >
                  <Download className="h-3.5 w-3.5" />
                  Download PDF
                </a>
                <button
                  type="button"
                  onClick={() => setPreviewPdf(null)}
                  className="rounded-lg p-1.5 text-slate-400 hover:text-white"
                  aria-label="Close PDF preview"
                >
                  <X className="h-5 w-5" />
                </button>
              </div>
            </div>
            <div className="overflow-hidden rounded-xl border border-slate-700/80 bg-slate-950 flex-1">
              <iframe
                src={previewPdf.inlineUrl}
                title={`PDF preview for ${previewPdf.title}`}
                className="h-[68vh] w-full bg-white"
              />
            </div>
          </div>
        </div>
      )}
    </AppShell>
  );
};
