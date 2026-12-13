import React, { useState } from "react";
import { ChevronDown, ChevronUp, Cpu, RefreshCw, RotateCcw, Shield, ShieldCheck, Wrench } from "lucide-react";
import { AppShell } from "../components/layout/AppShell";
import { AgentCard } from "../components/agents/AgentCard";
import { AGENT_DEFINITIONS } from "../data/agents";
import { useAgentOS } from "../context/AgentOSContext";
import type { AgentStatus } from "../types/agentos";

const STATES: AgentStatus[] = ["idle", "pending", "running", "completed", "skipped", "failed"];

const RISK_CLASSES: Record<string, string> = {
  high: "border-rose-500/45 bg-rose-500/15 text-rose-300",
  medium: "border-amber-500/45 bg-amber-500/15 text-amber-300",
  low: "border-emerald-500/45 bg-emerald-500/15 text-emerald-300",
};

export const AgentsPage: React.FC = () => {
  const {
    canOperate,
    agentStates,
    setSingleAgentState,
    resetAllAgentStates,
    mcpStatus,
    runMCPDiscovery,
    toolsCatalog,
    toolHistory,
  } = useAgentOS();
  const [discovering, setDiscovering] = useState(false);
  const [expandedTool, setExpandedTool] = useState<string | null>(null);

  const handleDiscover = async () => {
    setDiscovering(true);
    await runMCPDiscovery();
    setDiscovering(false);
  };

  return (
    <AppShell breadcrumb="AI AGENTS & TOOLS">
      <div className="space-y-8">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div>
            <h1 className="text-2xl sm:text-3xl font-bold text-white">AI Agents & Tool Registry</h1>
            <p className="mt-1 text-sm text-slate-400">
              Inspect specialized LangGraph agents, Model Context Protocol (MCP) connections, and tool governance.
            </p>
          </div>
          <button
            type="button"
            onClick={resetAllAgentStates}
            className="inline-flex items-center gap-2 self-start rounded-xl border border-slate-700 bg-[#111827] px-4 py-2 text-xs font-semibold text-slate-200 hover:border-violet-500/50 hover:text-white transition-colors"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            Reset All to Idle
          </button>
        </div>

        {/* 5 Specialized Agent Cards */}
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-5">
          {AGENT_DEFINITIONS.map((agent) => {
            const runtime = agentStates[agent.id];
            return (
              <div key={agent.id} className="space-y-2.5">
                <AgentCard
                  agent={agent}
                  status={runtime.status}
                  statusMessage={runtime.progressMessage}
                />
                <div className="glass-panel rounded-xl px-3 py-2 flex flex-wrap items-center justify-between gap-2">
                  <span className="text-[11px] text-slate-400">Preview state:</span>
                  <div className="flex flex-wrap gap-1">
                    {STATES.map((st) => (
                      <button
                        key={st}
                        type="button"
                        onClick={() =>
                          setSingleAgentState(agent.id, st, `State previewed as ${st}`)
                        }
                        className={`rounded-md px-2 py-0.5 text-[10px] font-medium capitalize transition-colors ${
                          runtime.status === st
                            ? "bg-violet-500 text-white"
                            : "bg-slate-800/80 text-slate-300 hover:bg-slate-700"
                        }`}
                      >
                        {st}
                      </button>
                    ))}
                  </div>
                </div>
              </div>
            );
          })}

          <div className="glass-panel-purple rounded-xl p-5 flex flex-col justify-between">
            <div className="space-y-3">
              <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-emerald-500/15 border border-emerald-400/30">
                <Shield className="h-5 w-5 text-emerald-300" />
              </div>
              <h3 className="text-base font-semibold text-white">Conditional Routing & Safety</h3>
              <p className="text-xs text-slate-300 leading-relaxed">
                Planner Agent routes tasks conditionally so unnecessary agents are skipped. Verifier
                Agent enforces bounded retries, and backend approval policies pause sensitive actions.
              </p>
            </div>
            <p className="mt-4 text-[11px] text-emerald-300">
              LangGraph conditional routing, MCP, & HITL enabled.
            </p>
          </div>
        </div>

        {/* MCP Connection Banner & Tool Registry */}
        <section className="space-y-4">
          <div className="glass-panel rounded-2xl p-5 flex flex-col md:flex-row md:items-center justify-between gap-4">
            <div className="flex items-start gap-3">
              <div
                className={`flex h-11 w-11 shrink-0 items-center justify-center rounded-xl border ${
                  mcpStatus?.enabled && mcpStatus.connected
                    ? "border-cyan-400/45 bg-cyan-500/15 text-cyan-300"
                    : "border-slate-700 bg-slate-800/80 text-slate-300"
                }`}
              >
                <Cpu className="h-5 w-5" />
              </div>
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <h2 className="text-base font-bold text-white">Intelligent Tool Registry & MCP</h2>
                  <span
                    className={`rounded-full border px-2.5 py-0.5 text-[10px] font-semibold uppercase ${
                      mcpStatus?.enabled && mcpStatus.connected
                        ? "border-emerald-400/45 bg-emerald-500/15 text-emerald-300"
                        : mcpStatus?.enabled
                          ? "border-amber-400/45 bg-amber-500/15 text-amber-300"
                          : "border-slate-700 bg-slate-800 text-slate-300"
                    }`}
                  >
                    {mcpStatus?.enabled
                      ? mcpStatus.connected
                        ? `Connected · ${mcpStatus.transport}`
                        : "MCP Degraded (Fallback)"
                      : "MCP Disabled (Local Fallback)"}
                  </span>
                </div>
                <p className="mt-1 text-xs text-slate-400">
                  {mcpStatus?.note ?? "Loading Model Context Protocol status..."}
                  {mcpStatus?.last_latency_ms !== null && mcpStatus?.last_latency_ms !== undefined
                    ? ` · Discovery latency: ${mcpStatus.last_latency_ms} ms`
                    : ""}
                </p>
              </div>
            </div>

            <button
              type="button"
              onClick={() => void handleDiscover()}
              disabled={discovering || !canOperate}
              className="inline-flex items-center gap-2 self-start md:self-auto rounded-xl border border-cyan-500/45 bg-cyan-500/15 px-4 py-2 text-xs font-semibold text-cyan-200 hover:bg-cyan-500/25 disabled:opacity-50 transition-colors"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${discovering ? "animate-spin" : ""}`} />
              {discovering ? "Discovering..." : "Run MCP Discovery"}
            </button>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {toolsCatalog.map((tool) => {
              const isOpen = expandedTool === tool.name;
              return (
                <div key={tool.name} className="glass-panel rounded-2xl p-4 space-y-3">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="inline-flex items-center gap-1.5 font-mono text-sm font-bold text-white">
                          <Wrench className="h-3.5 w-3.5 text-cyan-400" />
                          {tool.name}
                        </span>
                        <span
                          className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold uppercase ${
                            RISK_CLASSES[tool.risk_level] ?? RISK_CLASSES.low
                          }`}
                        >
                          {tool.risk_level} risk
                        </span>
                        {tool.requires_approval && (
                          <span className="rounded-full border border-amber-400/50 bg-amber-500/15 px-2 py-0.5 text-[10px] font-semibold text-amber-200">
                            Approval Required
                          </span>
                        )}
                      </div>
                      <p className="mt-1.5 text-xs text-slate-300 leading-relaxed">
                        {tool.description}
                      </p>
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center gap-2 text-[11px]">
                    <span className="rounded-lg border border-slate-700/80 bg-[#080B16] px-2 py-1 font-mono text-cyan-300">
                      {tool.connection_status}
                    </span>
                    <span className="rounded-lg border border-slate-700/80 bg-[#080B16] px-2 py-1 text-slate-300">
                      Timeout: {tool.timeout_seconds}s
                    </span>
                    <span className="rounded-lg border border-slate-700/80 bg-[#080B16] px-2 py-1 text-emerald-300">
                      OK: {tool.success_count ?? 0}
                    </span>
                    <span className="rounded-lg border border-slate-700/80 bg-[#080B16] px-2 py-1 text-rose-300">
                      Err: {tool.failure_count ?? 0}
                    </span>
                    {tool.avg_duration_ms !== null && tool.avg_duration_ms !== undefined && (
                      <span className="rounded-lg border border-slate-700/80 bg-[#080B16] px-2 py-1 font-mono text-slate-300">
                        Avg: {tool.avg_duration_ms} ms
                      </span>
                    )}
                  </div>

                  <div className="flex items-center justify-between pt-1 border-t border-slate-800/70 text-[11px]">
                    <span className="inline-flex items-center gap-1 text-slate-400">
                      <ShieldCheck className="h-3.5 w-3.5 text-emerald-400" />
                      Permissions: {tool.permissions.join(", ")}
                    </span>
                    <button
                      type="button"
                      onClick={() => setExpandedTool(isOpen ? null : tool.name)}
                      className="inline-flex items-center gap-1 text-violet-300 hover:text-violet-200 font-medium"
                    >
                      Schemas
                      {isOpen ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
                    </button>
                  </div>

                  {isOpen && (
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-[10px]">
                      <div>
                        <p className="font-semibold text-slate-400 mb-1">Input Schema</p>
                        <pre className="max-h-36 overflow-auto rounded-lg bg-[#080B16] p-2 font-mono text-cyan-200">
                          {JSON.stringify(tool.input_schema, null, 2)}
                        </pre>
                      </div>
                      <div>
                        <p className="font-semibold text-slate-400 mb-1">Output Schema</p>
                        <pre className="max-h-36 overflow-auto rounded-lg bg-[#080B16] p-2 font-mono text-violet-200">
                          {JSON.stringify(tool.output_schema, null, 2)}
                        </pre>
                      </div>
                    </div>
                  )}
                </div>
              );
            })}
          </div>

          {/* Recent Tool Execution History */}
          {toolHistory.length > 0 && (
            <div className="glass-panel rounded-2xl p-5 space-y-3">
              <div className="flex items-center justify-between">
                <h3 className="text-sm font-semibold text-white">Recent Tool Execution Audit</h3>
                <span className="text-xs text-slate-400">{toolHistory.length} recorded</span>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-slate-800 text-[11px] uppercase tracking-wider text-slate-400">
                    <tr>
                      <th className="py-2 pr-3">Task</th>
                      <th className="py-2 pr-3">Tool</th>
                      <th className="py-2 pr-3">Transport</th>
                      <th className="py-2 pr-3">Risk</th>
                      <th className="py-2 pr-3">Status</th>
                      <th className="py-2">Duration</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/60">
                    {toolHistory.slice(0, 12).map((row) => (
                      <tr key={row.id} className="text-slate-300">
                        <td className="py-2 pr-3 font-mono text-[11px] text-cyan-300">{row.task_id ?? "—"}</td>
                        <td className="py-2 pr-3 font-mono font-medium text-white">{row.tool_name}</td>
                        <td className="py-2 pr-3 font-mono text-[11px] text-slate-300">{row.transport ?? "local"}</td>
                        <td className="py-2 pr-3 uppercase text-[10px]">{row.risk_level ?? "low"}</td>
                        <td className="py-2 pr-3 capitalize">{row.status}</td>
                        <td className="py-2 font-mono">{row.duration_ms !== null ? `${row.duration_ms} ms` : "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </section>
      </div>
    </AppShell>
  );
};
