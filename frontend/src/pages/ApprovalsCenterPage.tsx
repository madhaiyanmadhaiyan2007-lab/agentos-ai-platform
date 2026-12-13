import React, { useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  RefreshCw,
  ScrollText,
  ShieldAlert,
  ShieldCheck,
  XCircle,
} from "lucide-react";
import { AppShell } from "../components/layout/AppShell";
import { useAgentOS } from "../context/AgentOSContext";

const STATUS_BADGES: Record<string, string> = {
  pending: "border-amber-400/50 bg-amber-500/15 text-amber-200",
  approved: "border-emerald-400/50 bg-emerald-500/15 text-emerald-300",
  rejected: "border-rose-400/50 bg-rose-500/15 text-rose-300",
  timed_out: "border-slate-500/50 bg-slate-700/30 text-slate-300",
  cancelled: "border-slate-600 bg-slate-800/70 text-slate-400",
};

const RISK_BADGES: Record<string, string> = {
  high: "border-rose-500/45 bg-rose-500/15 text-rose-300",
  medium: "border-amber-500/45 bg-amber-500/15 text-amber-300",
  low: "border-emerald-500/45 bg-emerald-500/15 text-emerald-300",
};

export const ApprovalsCenterPage: React.FC = () => {
  const {
    canOperate,
    approvals,
    auditLogs,
    pendingApprovalCount,
    submitApprovalDecision,
    setActiveApprovalModal,
    refreshWorkspaceData,
  } = useAgentOS();
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [busyId, setBusyId] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);

  const pendingApprovals = approvals.filter((a) => a.status === "pending");
  const resolvedApprovals = approvals.filter((a) => a.status !== "pending");

  const handleDecision = async (approvalId: string, approved: boolean) => {
    if (busyId) return;
    setBusyId(approvalId);
    await submitApprovalDecision(approvalId, approved, (notes[approvalId] ?? "").trim());
    setBusyId(null);
  };

  const handleRefresh = async () => {
    setRefreshing(true);
    await refreshWorkspaceData();
    setRefreshing(false);
  };

  return (
    <AppShell breadcrumb="APPROVAL CENTER">
      <div className="space-y-6">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div>
            <h1 className="text-2xl sm:text-3xl font-bold text-white flex items-center gap-3">
              Human Approval Center
              {pendingApprovalCount > 0 && (
                <span className="rounded-full border border-amber-400/50 bg-amber-500/20 px-2.5 py-0.5 text-xs font-semibold text-amber-200">
                  {pendingApprovalCount} Pending
                </span>
              )}
            </h1>
            <p className="mt-1 text-sm text-slate-400">
              Review sensitive workflow actions, enforce backend approval policies, and inspect persistent audit logs.
            </p>
          </div>
          <button
            type="button"
            onClick={() => void handleRefresh()}
            className="inline-flex items-center gap-2 self-start rounded-xl border border-slate-700 bg-[#111827] px-4 py-2 text-xs font-semibold text-slate-200 hover:border-violet-500/50 transition-colors"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${refreshing ? "animate-spin" : ""}`} />
            Refresh State
          </button>
        </div>

        {/* Pending Checkpoints */}
        <section className="space-y-3">
          <div className="flex items-center gap-2 text-sm font-semibold text-white">
            <ShieldAlert className="h-4 w-4 text-amber-400" />
            Pending Approval Requests
          </div>

          {pendingApprovals.length === 0 ? (
            <div className="glass-panel rounded-2xl p-8 text-center space-y-2">
              <ShieldCheck className="mx-auto h-8 w-8 text-emerald-400/80" />
              <p className="text-sm font-semibold text-white">No Pending Approvals</p>
              <p className="text-xs text-slate-400 max-w-md mx-auto">
                Tasks requiring operator confirmation before external or high-risk actions will pause and appear here automatically.
              </p>
            </div>
          ) : (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
              {pendingApprovals.map((apr) => (
                <div
                  key={apr.id}
                  className="glass-panel rounded-2xl border border-amber-400/45 p-5 space-y-3.5 shadow-[0_0_24px_rgba(245,158,11,0.12)]"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[10px] font-semibold uppercase ${RISK_BADGES[apr.risk_level] ?? RISK_BADGES.medium}`}>
                          <AlertTriangle className="h-3 w-3" />
                          {apr.risk_level} Risk
                        </span>
                        <span className="font-mono text-[11px] text-slate-300">{apr.task_id}</span>
                      </div>
                      <h3 className="text-sm font-bold text-white">
                        {apr.action_name}
                        {apr.tool_name ? ` (${apr.tool_name})` : ""}
                      </h3>
                    </div>
                    <button
                      type="button"
                      onClick={() => setActiveApprovalModal(apr)}
                      className="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1 text-[11px] font-medium text-cyan-300 hover:border-cyan-400/60"
                    >
                      Open Modal
                    </button>
                  </div>

                  <p className="text-xs text-slate-200 leading-relaxed">{apr.purpose}</p>

                  {apr.parameters && Object.keys(apr.parameters).length > 0 && (
                    <pre className="max-h-28 overflow-auto rounded-xl border border-slate-800 bg-[#080B16]/90 p-2.5 font-mono text-[10px] text-cyan-200">
                      {JSON.stringify(apr.parameters, null, 2)}
                    </pre>
                  )}

                  <div className="flex flex-col sm:flex-row gap-2 pt-1">
                    <input
                      type="text"
                      value={notes[apr.id] ?? ""}
                      onChange={(e) => setNotes((prev) => ({ ...prev, [apr.id]: e.target.value }))}
                      placeholder="Optional operator note..."
                      className="flex-1 rounded-xl border border-slate-700 bg-[#080B16] px-3 py-1.5 text-xs text-white placeholder:text-slate-500 focus:border-violet-400 focus:outline-none"
                    />
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        disabled={busyId === apr.id || !canOperate}
                        onClick={() => void handleDecision(apr.id, false)}
                        className="inline-flex items-center gap-1 rounded-xl border border-rose-500/50 bg-rose-500/15 px-3 py-1.5 text-xs font-semibold text-rose-200 hover:bg-rose-500/25 disabled:opacity-50"
                      >
                        <XCircle className="h-3.5 w-3.5" />
                        Reject
                      </button>
                      <button
                        type="button"
                        disabled={busyId === apr.id || !canOperate}
                        onClick={() => void handleDecision(apr.id, true)}
                        className="inline-flex items-center gap-1 rounded-xl bg-emerald-500 px-3.5 py-1.5 text-xs font-semibold text-slate-950 hover:bg-emerald-400 disabled:opacity-50"
                      >
                        <CheckCircle2 className="h-3.5 w-3.5" />
                        Approve
                      </button>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>

        {/* Decision History */}
        <section className="glass-panel rounded-2xl p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-white flex items-center gap-2">
              <Clock className="h-4 w-4 text-violet-400" />
              Approval Decision History
            </h2>
            <span className="text-xs text-slate-400">{resolvedApprovals.length} record(s)</span>
          </div>

          {resolvedApprovals.length === 0 ? (
            <p className="py-4 text-center text-xs text-slate-400">
              No past approval decisions recorded yet.
            </p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-800 text-[11px] uppercase tracking-wider text-slate-400">
                  <tr>
                    <th className="py-2 pr-3">Task</th>
                    <th className="py-2 pr-3">Action / Tool</th>
                    <th className="py-2 pr-3">Risk</th>
                    <th className="py-2 pr-3">Decision</th>
                    <th className="py-2 pr-3">By</th>
                    <th className="py-2">Note</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/60">
                  {resolvedApprovals.slice(0, 20).map((item) => (
                    <tr key={item.id} className="text-slate-300">
                      <td className="py-2.5 pr-3 font-mono text-[11px] text-cyan-300">{item.task_id}</td>
                      <td className="py-2.5 pr-3 font-medium text-white">{item.action_name}</td>
                      <td className="py-2.5 pr-3">
                        <span className={`rounded-full border px-2 py-0.5 text-[10px] uppercase ${RISK_BADGES[item.risk_level] ?? RISK_BADGES.medium}`}>
                          {item.risk_level}
                        </span>
                      </td>
                      <td className="py-2.5 pr-3">
                        <span className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold uppercase ${STATUS_BADGES[item.status] ?? STATUS_BADGES.pending}`}>
                          {item.status}
                        </span>
                      </td>
                      <td className="py-2.5 pr-3 text-slate-400">{item.decided_by || "—"}</td>
                      <td className="py-2.5 text-slate-400 truncate max-w-[240px]">{item.decision_note || "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        {/* Governance Audit Logs */}
        <section className="glass-panel rounded-2xl p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-white flex items-center gap-2">
              <ScrollText className="h-4 w-4 text-cyan-400" />
              Security & Governance Audit Logs
            </h2>
            <span className="text-xs text-slate-400">{auditLogs.length} events</span>
          </div>

          {auditLogs.length === 0 ? (
            <p className="py-4 text-center text-xs text-slate-400">
              No audit events recorded yet. Run a live task or MCP discovery to inspect audit trails.
            </p>
          ) : (
            <div className="max-h-72 overflow-y-auto space-y-1.5 font-mono text-[11px]">
              {auditLogs.slice(0, 50).map((entry) => (
                <div
                  key={entry.id}
                  className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-800/80 bg-[#080B16]/80 px-3 py-2"
                >
                  <div className="flex flex-wrap items-center gap-2 min-w-0">
                    <span className="text-slate-500">{new Date(entry.created_at).toLocaleTimeString()}</span>
                    <span className="rounded bg-violet-500/15 px-1.5 py-0.5 text-violet-300">{entry.event_type}</span>
                    <span className="text-cyan-300">[{entry.actor}]</span>
                    <span className="text-slate-200 truncate">{entry.target}</span>
                    {entry.task_id && <span className="text-slate-500">({entry.task_id})</span>}
                  </div>
                  <span className={`rounded border px-1.5 py-0.5 text-[10px] uppercase ${RISK_BADGES[entry.risk_level] ?? RISK_BADGES.low}`}>
                    {entry.risk_level}
                  </span>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>
    </AppShell>
  );
};
