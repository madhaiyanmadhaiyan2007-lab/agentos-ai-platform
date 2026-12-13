import React, { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Clock, PlusCircle, Search } from "lucide-react";
import { AppShell } from "../components/layout/AppShell";
import { useAgentOS } from "../context/AgentOSContext";

export const HistoryPage: React.FC = () => {
  const { history } = useAgentOS();
  const [query, setQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState<string>("all");

  const filtered = useMemo(() => {
    return history.filter((item) => {
      const matchesQuery =
        !query.trim() ||
        item.prompt.toLowerCase().includes(query.toLowerCase()) ||
        item.id.toLowerCase().includes(query.toLowerCase());
      const matchesStatus = statusFilter === "all" || item.status === statusFilter;
      return matchesQuery && matchesStatus;
    });
  }, [history, query, statusFilter]);

  return (
    <AppShell breadcrumb="EXECUTION HISTORY">
      <div className="space-y-6">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div>
            <h1 className="text-2xl sm:text-3xl font-bold text-white">Execution History</h1>
            <p className="mt-1 text-sm text-slate-400">
              Persistent SQLite execution records. Demo and live runs are labeled explicitly.
            </p>
          </div>
          <Link
            to="/new-task"
            className="inline-flex items-center gap-2 self-start rounded-xl bg-gradient-to-r from-[#8B5CF6] to-[#6366F1] px-4 py-2 text-xs font-semibold text-white"
          >
            <PlusCircle className="h-4 w-4" />
            New Task
          </Link>
        </div>

        <div className="glass-panel rounded-2xl p-4 flex flex-col sm:flex-row gap-3">
          <div className="relative flex-1">
            <Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-500" />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Filter by execution ID or prompt..."
              className="w-full rounded-xl border border-slate-700/80 bg-[#080B16]/85 pl-9 pr-3 py-2 text-xs text-white placeholder:text-slate-500 focus:border-violet-500 focus:outline-none"
            />
          </div>
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            aria-label="Filter by execution status"
            className="rounded-xl border border-slate-700/80 bg-[#080B16]/85 px-3 py-2 text-xs text-slate-200 focus:border-violet-500 focus:outline-none"
          >
            <option value="all">All Statuses</option>
            <option value="completed">Completed</option>
            <option value="failed">Failed</option>
            <option value="cancelled">Cancelled</option>
          </select>
        </div>

        {filtered.length === 0 ? (
          <div className="glass-panel rounded-2xl p-12 text-center space-y-3">
            <Clock className="mx-auto h-10 w-10 text-slate-500" />
            <h2 className="text-base font-semibold text-white">No Execution Records Yet</h2>
            <p className="mx-auto max-w-md text-xs text-slate-400">
              AgentOS does not fabricate execution logs. Run an interactive demo task from Mission
              Control or New Task to inspect recorded runs here.
            </p>
          </div>
        ) : (
          <div className="glass-panel rounded-2xl overflow-hidden">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-800 bg-[#0A0F1F]/90 text-slate-400 uppercase tracking-wider text-[10px]">
                  <tr>
                    <th className="px-4 py-3">Execution ID</th>
                    <th className="px-4 py-3">Task Prompt</th>
                    <th className="px-4 py-3">Category</th>
                    <th className="px-4 py-3">Mode</th>
                    <th className="px-4 py-3">Duration</th>
                    <th className="px-4 py-3">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70">
                  {filtered.map((run) => (
                    <tr key={run.id} className="hover:bg-slate-800/30">
                      <td className="px-4 py-3 font-mono text-violet-300">{run.id}</td>
                      <td className="px-4 py-3 text-slate-200 max-w-md truncate">{run.prompt}</td>
                      <td className="px-4 py-3 text-slate-300">{run.category}</td>
                      <td className="px-4 py-3">
                        <span
                          className={`rounded px-2 py-0.5 text-[10px] font-semibold ${
                            run.isDemo
                              ? "bg-amber-500/15 text-amber-300"
                              : "bg-emerald-500/15 text-emerald-300"
                          }`}
                        >
                          {run.isDemo ? "DEMO" : "LIVE"}
                        </span>
                      </td>
                      <td className="px-4 py-3 font-mono text-slate-300">
                        {run.durationSeconds ? `${run.durationSeconds}s` : "—"}
                      </td>
                      <td className="px-4 py-3">
                        <span
                          className={`rounded-full px-2.5 py-0.5 text-[10px] font-semibold capitalize ${
                            run.status === "completed"
                              ? "bg-emerald-500/15 text-emerald-300"
                              : run.status === "failed"
                                ? "bg-rose-500/15 text-rose-300"
                                : "bg-slate-700/50 text-slate-300"
                          }`}
                        >
                          {run.status}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>
    </AppShell>
  );
};
