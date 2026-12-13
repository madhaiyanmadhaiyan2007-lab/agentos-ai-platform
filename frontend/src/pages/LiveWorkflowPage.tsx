import React, { useMemo } from "react";
import {
  Background,
  Controls,
  Handle,
  MiniMap,
  Position,
  ReactFlow,
  type Edge,
  type Node,
  type NodeProps,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { Play, RotateCcw, ShieldAlert, Square } from "lucide-react";
import { AppShell } from "../components/layout/AppShell";
import { AGENT_THEMES } from "../components/agents/AgentCard";
import { ToolInsightsPanel } from "../components/dashboard/ToolInsightsPanel";
import { AGENT_DEFINITIONS } from "../data/agents";
import { useAgentOS } from "../context/AgentOSContext";
import type { AgentId, AgentStatus } from "../types/agentos";

interface AgentNodeData extends Record<string, unknown> {
  agentId: AgentId;
  name: string;
  role: string;
  status: AgentStatus;
  message: string;
}

const AgentFlowNode: React.FC<NodeProps<Node<AgentNodeData>>> = ({ data }) => {
  const theme = AGENT_THEMES[data.agentId];

  const boxStyle =
    data.status === "running"
      ? `${theme.activeBorder} ${theme.activeBg} ${theme.glowShadow}`
      : data.status === "completed"
        ? "border-emerald-400/75 bg-emerald-950/35"
        : data.status === "failed"
          ? "border-rose-500/80 bg-rose-950/45"
          : data.status === "pending"
            ? "border-sky-500/55 bg-[#0F1930]/95"
            : data.status === "skipped"
              ? "border-dashed border-slate-700 bg-[#0B1020]/70 opacity-75"
              : `${theme.idleBorder} bg-[#0F172A]/95`;

  return (
    <div className={`min-w-[205px] rounded-xl border-2 px-4 py-3 backdrop-blur-xl transition-all ${boxStyle}`}>
      <Handle type="target" position={Position.Left} className="!bg-violet-400 !w-2.5 !h-2.5" />
      <div className="flex items-center justify-between gap-2">
        <span className="flex items-center gap-2 text-xs font-bold text-white">
          <span className={`h-2 w-2 rounded-full ${theme.dotColor}`} />
          {data.name}
        </span>
        <span className="rounded-full bg-black/40 px-2 py-0.5 text-[10px] font-semibold uppercase text-slate-200">
          {data.status}
        </span>
      </div>
      <p className={`mt-1 text-[11px] font-medium ${theme.labelColor}`}>{data.role}</p>
      <p className="mt-1.5 text-[10px] text-slate-400 truncate max-w-[190px]">{data.message}</p>
      <Handle type="source" position={Position.Right} className="!bg-cyan-400 !w-2.5 !h-2.5" />
    </div>
  );
};

const nodeTypes = { agentNode: AgentFlowNode };

export const LiveWorkflowPage: React.FC = () => {
  const {
    agentStates,
    toolStates,
    activeRun,
    approvals,
    setActiveApprovalModal,
    approveActiveRun,
    executeDemoTask,
    cancelActiveRun,
    resetAllAgentStates,
  } = useAgentOS();
  const isRunning = activeRun?.status === "running" || activeRun?.status === "pending";
  const isAwaitingApproval = activeRun?.status === "awaiting_approval";
  const activePendingApproval = activeRun
    ? approvals.find((a) => a.task_id === activeRun.id && a.status === "pending") ?? null
    : null;

  const nodes = useMemo<Node<AgentNodeData>[]>(() => {
    const positions: Record<AgentId, { x: number; y: number }> = {
      planner: { x: 40, y: 150 },
      research: { x: 320, y: 45 },
      analysis: { x: 320, y: 255 },
      executor: { x: 610, y: 150 },
      verifier: { x: 890, y: 150 },
    };

    return AGENT_DEFINITIONS.map((agent) => ({
      id: agent.id,
      type: "agentNode",
      position: positions[agent.id],
      data: {
        agentId: agent.id,
        name: agent.name,
        role: agent.role,
        status: agentStates[agent.id].status,
        message: agentStates[agent.id].progressMessage,
      },
    }));
  }, [agentStates]);

  const edges = useMemo<Edge[]>(() => {
    const activeEdge = (from: AgentId) =>
      agentStates[from].status === "completed" || agentStates[from].status === "running";

    return [
      {
        id: "planner-research",
        source: "planner",
        target: "research",
        animated: activeEdge("planner"),
        label: "Web Research",
        style: { stroke: activeEdge("planner") ? "#06B6D4" : "#475569", strokeWidth: 2 },
        labelStyle: { fill: "#94A3B8", fontSize: 10 },
      },
      {
        id: "planner-analysis",
        source: "planner",
        target: "analysis",
        animated: activeEdge("planner"),
        label: "CSV / Data",
        style: { stroke: activeEdge("planner") ? "#3B82F6" : "#475569", strokeWidth: 2 },
        labelStyle: { fill: "#94A3B8", fontSize: 10 },
      },
      {
        id: "research-executor",
        source: "research",
        target: "executor",
        animated: activeEdge("research"),
        style: { stroke: activeEdge("research") ? "#F59E0B" : "#475569", strokeWidth: 2 },
      },
      {
        id: "analysis-executor",
        source: "analysis",
        target: "executor",
        animated: activeEdge("analysis"),
        style: { stroke: activeEdge("analysis") ? "#F59E0B" : "#475569", strokeWidth: 2 },
      },
      {
        id: "executor-verifier",
        source: "executor",
        target: "verifier",
        animated: activeEdge("executor"),
        label: "Artifact Audit",
        style: { stroke: activeEdge("executor") ? "#10B981" : "#475569", strokeWidth: 2 },
        labelStyle: { fill: "#94A3B8", fontSize: 10 },
      },
    ];
  }, [agentStates]);

  return (
    <AppShell breadcrumb="LIVE WORKFLOW">
      <div className="space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div>
            <h1 className="text-2xl sm:text-3xl font-bold text-white">Live Execution Workflow</h1>
            <p className="mt-1 text-sm text-slate-400">
              Interactive React Flow multi-agent DAG driven by real-time SSE lifecycle & tool events.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            {isRunning || isAwaitingApproval ? (
              <button
                type="button"
                onClick={() => void cancelActiveRun()}
                className="inline-flex items-center gap-2 rounded-xl border border-rose-500/50 bg-rose-500/20 px-4 py-2 text-xs font-semibold text-rose-200"
              >
                <Square className="h-3.5 w-3.5 fill-current" />
                Cancel Run
              </button>
            ) : (
              <button
                type="button"
                onClick={() =>
                  executeDemoTask({
                    prompt: "Demonstrate multi-agent research & executive brief workflow",
                    category: "Research",
                    executionMode: "demo",
                  })
                }
                className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-[#8B5CF6] to-[#6366F1] px-4 py-2 text-xs font-semibold text-white shadow-[0_0_20px_rgba(139,92,246,0.4)]"
              >
                <Play className="h-3.5 w-3.5 fill-current" />
                Run Demo Graph
              </button>
            )}

            <button
              type="button"
              onClick={resetAllAgentStates}
              className="inline-flex items-center gap-2 rounded-xl border border-slate-700 bg-[#111827] px-3.5 py-2 text-xs font-semibold text-slate-200 hover:border-violet-500/50"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              Reset
            </button>
          </div>
        </div>

        {isAwaitingApproval && (
          <div className="glass-panel rounded-2xl border border-amber-400/50 bg-amber-500/10 p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div className="flex items-start gap-2.5 text-xs">
              <ShieldAlert className="h-4 w-4 text-amber-300 shrink-0 mt-0.5" />
              <div>
                <p className="font-semibold text-amber-200">Workflow Paused for Human Approval</p>
                <p className="text-amber-100/80">{activeRun?.approvalReason || "Operator review required."}</p>
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {activePendingApproval && (
                <button
                  type="button"
                  onClick={() => setActiveApprovalModal(activePendingApproval)}
                  className="rounded-lg border border-amber-400/50 bg-slate-900/90 px-3 py-1.5 text-xs font-semibold text-amber-200 hover:bg-slate-800"
                >
                  Inspect Parameters
                </button>
              )}
              <button
                type="button"
                onClick={() => void approveActiveRun(true)}
                className="rounded-lg bg-emerald-500 px-3 py-1.5 text-xs font-semibold text-slate-950 hover:bg-emerald-400"
              >
                Approve & Resume
              </button>
              <button
                type="button"
                onClick={() => void approveActiveRun(false, "Rejected from Live Workflow")}
                className="rounded-lg border border-rose-500/50 bg-rose-500/20 px-3 py-1.5 text-xs font-semibold text-rose-200 hover:bg-rose-500/30"
              >
                Reject
              </button>
            </div>
          </div>
        )}

        <div className="glass-panel rounded-2xl overflow-hidden h-[520px] w-full">
          <ReactFlow
            nodes={nodes}
            edges={edges}
            nodeTypes={nodeTypes}
            fitView
            proOptions={{ hideAttribution: true }}
          >
            <Background color="#334155" gap={20} size={1} />
            <Controls />
            <MiniMap nodeColor="#8B5CF6" maskColor="rgba(8, 11, 22, 0.78)" />
          </ReactFlow>
        </div>

        <ToolInsightsPanel
          toolStates={toolStates}
          sources={activeRun?.researchSources}
          analysis={activeRun?.analysisResults}
          charts={activeRun?.chartsMetadata}
        />
      </div>
    </AppShell>
  );
};
