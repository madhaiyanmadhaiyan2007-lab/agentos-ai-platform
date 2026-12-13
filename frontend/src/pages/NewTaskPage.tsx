import React, { useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  AlertCircle,
  FileSpreadsheet,
  Play,
  ShieldCheck,
  Sparkles,
  UploadCloud,
  X,
} from "lucide-react";
import { AppShell } from "../components/layout/AppShell";
import { ALLOWED_UPLOAD_EXTENSIONS, QUICK_TASK_SUGGESTIONS } from "../data/agents";
import { useAgentOS, validateAttachment } from "../context/AgentOSContext";
import type { TaskCategory } from "../types/agentos";

const WORKFLOW_CATEGORIES: { id: TaskCategory; title: string; desc: string }[] = [
  { id: "Research", title: "Autonomous Research", desc: "Gather external sources, synthesize findings, and prepare cited briefs." },
  { id: "Data Analysis", title: "CSV Data Analysis", desc: "Inspect uploaded tabular datasets, compute statistics, and chart trends." },
  { id: "Report Generation", title: "Automated Reporting", desc: "Transform notes or documents into structured executive deliverables." },
  { id: "Project Planning", title: "Project Planning", desc: "Decompose technical objectives into phased execution milestones." },
];

export const NewTaskPage: React.FC = () => {
  const navigate = useNavigate();
  const { authUser, canOperate, health, executeDemoTask, humanApprovalRequired, setHumanApprovalRequired } =
    useAgentOS();
  const isLiveBackend = health.status === "ok" && health.mode === "live";

  const [category, setCategory] = useState<TaskCategory>("Research");
  const [executionMode, setExecutionMode] = useState<"auto" | "demo">("auto");
  const [prompt, setPrompt] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [csvPreview, setCsvPreview] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [simulateFailure, setSimulateFailure] = useState(false);
  const inputRef = useRef<HTMLInputElement | null>(null);

  const handleSelectedFile = async (selected: File | null) => {
    if (!selected) return;
    const check = validateAttachment(selected);
    if (!check.valid) {
      setError(check.error ?? "Invalid file");
      return;
    }
    setError(null);
    setFile(selected);
    if (selected.name.toLowerCase().endsWith(".csv")) {
      setCategory("Data Analysis");
    }
    try {
      const sample = await selected.slice(0, 2048).text();
      setCsvPreview(sample.split(/\r?\n/).slice(0, 5).filter(Boolean));
    } catch {
      setCsvPreview([]);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (prompt.trim().length < 3) {
      setError("Please describe the task (at least 3 characters) before starting execution.");
      return;
    }
    setError(null);
    const resolvedMode = executionMode === "demo" ? "demo" : isLiveBackend ? "live" : "demo";
    const res = await executeDemoTask({
      prompt,
      category,
      file,
      simulateFailure: resolvedMode === "demo" ? simulateFailure : false,
      executionMode: resolvedMode,
    });
    if (!res.ok) {
      setError(res.error ?? "Failed to create task.");
      return;
    }
    navigate("/dashboard");
  };

  return (
    <AppShell breadcrumb="NEW TASK">
      <div className="max-w-4xl mx-auto space-y-6">
        <div>
          <h1 className="text-2xl sm:text-3xl font-bold text-white">Create Autonomous Task</h1>
          <p className="mt-1 text-sm text-slate-400">
            Configure workflow routing, attach validated data files, and launch a multi-agent demo run.
          </p>
        </div>

        <form onSubmit={handleSubmit} className="space-y-5">
          {/* Workflow Category Selector */}
          <div className="glass-panel rounded-2xl p-5 space-y-3">
            <h2 className="text-sm font-semibold text-white">1. Select Workflow Mode</h2>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              {WORKFLOW_CATEGORIES.map((item) => {
                const active = category === item.id;
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => setCategory(item.id)}
                    className={`rounded-xl border p-3.5 text-left transition-all ${
                      active
                        ? "border-violet-400 bg-violet-500/15 shadow-[0_0_20px_rgba(139,92,246,0.2)]"
                        : "border-slate-800 bg-[#0A0F1F]/75 hover:border-slate-700"
                    }`}
                  >
                    <p className="text-sm font-semibold text-white">{item.title}</p>
                    <p className="mt-1 text-xs text-slate-400">{item.desc}</p>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Prompt Input */}
          <div className="glass-panel rounded-2xl p-5 space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-white flex items-center gap-2">
                <Sparkles className="h-4 w-4 text-violet-400" />
                2. Natural-Language Objective
              </h2>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => setExecutionMode("auto")}
                  className={`rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${
                    executionMode === "auto" && isLiveBackend
                      ? "border-emerald-400/50 bg-emerald-500/15 text-emerald-300"
                      : executionMode === "auto"
                        ? "border-amber-400/40 bg-amber-500/10 text-amber-300"
                        : "border-slate-700 bg-slate-900 text-slate-400"
                  }`}
                >
                  {isLiveBackend ? `Live AI (${health.gemini_model ?? "Gemini"})` : "Demo Mode"}
                </button>
                <button
                  type="button"
                  onClick={() => setExecutionMode("demo")}
                  className={`rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${
                    executionMode === "demo"
                      ? "border-amber-400/50 bg-amber-500/15 text-amber-300"
                      : "border-slate-700 bg-slate-900 text-slate-400"
                  }`}
                >
                  Demo Fallback
                </button>
              </div>
            </div>

            <label htmlFor="task-instruction-input" className="sr-only">
              Task objective
            </label>
            <textarea
              id="task-instruction-input"
              name="instruction"
              rows={4}
              value={prompt}
              onChange={(e) => {
                setPrompt(e.target.value);
                if (error) setError(null);
              }}
              onInput={(e) => {
                const val = (e.target as HTMLTextAreaElement).value;
                if (val !== prompt) setPrompt(val);
              }}
              placeholder="Example: Analyze Q4 product revenue CSV trends, highlight anomalies, and draft an executive brief..."
              className="w-full rounded-xl border border-slate-700/80 bg-[#080B16]/90 p-3.5 text-sm text-white placeholder:text-slate-500 focus:border-violet-500 focus:outline-none"
            />

            <div className="flex flex-wrap gap-2">
              {QUICK_TASK_SUGGESTIONS.map((s) => (
                <button
                  key={s.id}
                  type="button"
                  onClick={() => {
                    setPrompt(s.prompt);
                    setCategory(s.category);
                    setError(null);
                  }}
                  className="rounded-lg border border-slate-700/70 bg-slate-900/70 px-2.5 py-1 text-[11px] text-slate-300 hover:border-violet-500/50 hover:text-white"
                >
                  {s.label}
                </button>
              ))}
            </div>
          </div>

          {/* File Upload */}
          <div className="glass-panel rounded-2xl p-5 space-y-3">
            <h2 className="text-sm font-semibold text-white flex items-center gap-2">
              <FileSpreadsheet className="h-4 w-4 text-sky-400" />
              3. Optional Dataset / Context File
            </h2>

            <div
              onDragOver={(e) => e.preventDefault()}
              onDrop={(e) => {
                e.preventDefault();
                void handleSelectedFile(e.dataTransfer.files?.[0] ?? null);
              }}
              className="flex flex-col items-center justify-center rounded-xl border border-dashed border-slate-700 bg-[#080B16]/65 p-6 text-center hover:border-violet-500/60 transition-colors"
            >
              <UploadCloud className="h-8 w-8 text-violet-400 mb-2" />
              <p className="text-xs text-slate-300">
                Drag and drop a file here, or{" "}
                <button
                  type="button"
                  onClick={() => inputRef.current?.click()}
                  className="font-semibold text-sky-400 hover:underline"
                >
                  browse local files
                </button>
              </p>
              <p className="mt-1 text-[11px] text-slate-500">
                Allowed: {ALLOWED_UPLOAD_EXTENSIONS.join(", ")} · Max 10 MB
              </p>
              <input
                id="task-file-input"
                name="attachment"
                ref={inputRef}
                type="file"
                accept={ALLOWED_UPLOAD_EXTENSIONS.join(",")}
                onChange={(e) => void handleSelectedFile(e.target.files?.[0] ?? null)}
                className="hidden"
              />
            </div>

            {file && (
              <div className="rounded-xl border border-sky-500/30 bg-sky-500/10 p-3 space-y-2">
                <div className="flex items-center justify-between text-xs text-sky-200">
                  <span>
                    <strong>{file.name}</strong> ({(file.size / 1024).toFixed(1)} KB)
                  </span>
                  <button
                    type="button"
                    onClick={() => {
                      setFile(null);
                      setCsvPreview([]);
                    }}
                    className="text-sky-300 hover:text-white"
                    aria-label="Clear file"
                  >
                    <X className="h-4 w-4" />
                  </button>
                </div>
                {csvPreview.length > 0 && (
                  <pre className="overflow-x-auto rounded-lg bg-[#080B16]/90 p-2.5 font-mono text-[11px] text-slate-300">
                    {csvPreview.join("\n")}
                  </pre>
                )}
              </div>
            )}
          </div>

          {/* Safety & Launch */}
          <div className="glass-panel rounded-2xl p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
            <div className="space-y-2">
              <label className="flex items-center gap-2.5 text-xs text-slate-200 cursor-pointer">
                <input
                  type="checkbox"
                  checked={humanApprovalRequired}
                  onChange={(e) => setHumanApprovalRequired(e.target.checked)}
                  className="rounded border-slate-600 bg-slate-900 text-violet-500 focus:ring-violet-500"
                />
                <ShieldCheck className="h-4 w-4 text-emerald-400" />
                Require Human-in-the-Loop approval before external actions
              </label>

              <label className="flex items-center gap-2.5 text-xs text-slate-400 cursor-pointer">
                <input
                  type="checkbox"
                  checked={simulateFailure}
                  onChange={(e) => setSimulateFailure(e.target.checked)}
                  className="rounded border-slate-600 bg-slate-900 text-rose-500 focus:ring-rose-500"
                />
                Simulate an agent failure state (for UI error-handling test)
              </label>
            </div>

            <button
              type="submit"
              disabled={!canOperate}
              title={!canOperate ? `Role '${authUser?.role}' is read-only` : undefined}
              className="inline-flex items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-[#8B5CF6] to-[#6366F1] px-6 py-3 text-sm font-semibold text-white shadow-[0_0_24px_rgba(139,92,246,0.4)] hover:brightness-110 disabled:opacity-50 disabled:cursor-not-allowed transition-all"
            >
              <Play className="h-4 w-4 fill-current" />
              {!canOperate
                ? "Read-Only Viewer Role"
                : executionMode === "demo" || !isLiveBackend
                  ? "Launch Demo Execution"
                  : "Launch AI Execution"}
            </button>
          </div>

          {error && (
            <p className="flex items-center gap-2 text-xs text-rose-400" role="alert">
              <AlertCircle className="h-4 w-4" />
              {error}
            </p>
          )}
        </form>
      </div>
    </AppShell>
  );
};
