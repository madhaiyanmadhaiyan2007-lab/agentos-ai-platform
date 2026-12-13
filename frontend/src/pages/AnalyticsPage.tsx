import React, { useMemo } from "react";
import { BarChart2 } from "lucide-react";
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
import { useAgentOS } from "../context/AgentOSContext";
import type { TaskCategory } from "../types/agentos";

const COLORS: Record<TaskCategory, string> = {
  Research: "#06B6D4",
  "Data Analysis": "#3B82F6",
  "Report Generation": "#8B5CF6",
  "Project Planning": "#10B981",
};

export const AnalyticsPage: React.FC = () => {
  const { history, analytics, stats } = useAgentOS();

  const categoryBreakdown = useMemo(() => {
    if (analytics?.category_distribution?.length) {
      return analytics.category_distribution.map((item) => ({
        name: item.category as TaskCategory,
        count: item.total_count,
        color: COLORS[item.category as TaskCategory] ?? "#8B5CF6",
      }));
    }
    return (Object.keys(COLORS) as TaskCategory[]).map((name) => ({
      name,
      count: 0,
      color: COLORS[name],
    }));
  }, [analytics]);

  return (
    <AppShell breadcrumb="ANALYTICS">
      <div className="space-y-6">
        <div>
          <h1 className="text-2xl sm:text-3xl font-bold text-white">Analytics & Telemetry</h1>
          <p className="mt-1 text-sm text-slate-400">
            Live metrics computed strictly from executed tasks (zero fabricated telemetry).
          </p>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-4 gap-4">
          <div className="glass-panel rounded-2xl p-5">
            <p className="text-xs text-slate-400">Total Stored Runs</p>
            <p className="mt-2 text-3xl font-bold tabular-nums text-white">{stats.tasksExecuted}</p>
          </div>
          <div className="glass-panel rounded-2xl p-5">
            <p className="text-xs text-slate-400">Demo vs Live</p>
            <p className="mt-2 text-xl font-bold tabular-nums text-white">
              <span className="text-amber-300">{stats.demoTasks} Demo</span>{" "}
              <span className="text-slate-600">/</span>{" "}
              <span className="text-emerald-300">{stats.liveTasks} Live</span>
            </p>
          </div>
          <div className="glass-panel rounded-2xl p-5">
            <p className="text-xs text-slate-400">Average Duration</p>
            <p className="mt-2 text-3xl font-bold tabular-nums text-white">
              {stats.avgExecutionSeconds !== null ? `${stats.avgExecutionSeconds}s` : "—"}
            </p>
          </div>
          <div className="glass-panel rounded-2xl p-5">
            <p className="text-xs text-slate-400">Verification Pass Rate</p>
            <p className="mt-2 text-3xl font-bold tabular-nums text-white">
              {stats.successRate !== null ? `${stats.successRate}%` : "—"}
            </p>
          </div>
        </div>

        {history.length === 0 ? (
          <div className="glass-panel rounded-2xl p-12 text-center space-y-3">
            <BarChart2 className="mx-auto h-10 w-10 text-slate-500" />
            <h2 className="text-base font-semibold text-white">No Production Telemetry Yet</h2>
            <p className="mx-auto max-w-md text-xs text-slate-400">
              Charts remain empty until tasks are executed. Run a demo workflow from Mission Control
              or wait for Phase 3 SQLite persistence.
            </p>
          </div>
        ) : (
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            <div className="glass-panel rounded-2xl p-5">
              <h2 className="text-sm font-semibold text-white mb-4">Executions by Workflow Type</h2>
              <div className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={categoryBreakdown}>
                    <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="rgba(148,163,184,0.12)" />
                    <XAxis dataKey="name" stroke="#94A3B8" fontSize={11} tickLine={false} axisLine={false} />
                    <YAxis allowDecimals={false} stroke="#94A3B8" fontSize={11} tickLine={false} axisLine={false} />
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
                    <Bar dataKey="count" radius={[7, 7, 2, 2]} animationDuration={650}>
                      {categoryBreakdown.map((entry) => (
                        <Cell key={entry.name} fill={entry.color} />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>

            <div className="glass-panel rounded-2xl p-5">
              <h2 className="text-sm font-semibold text-white mb-4">Workflow Share (Demo Session)</h2>
              <div className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <PieChart>
                    <Pie
                      data={categoryBreakdown.filter((c) => c.count > 0)}
                      dataKey="count"
                      nameKey="name"
                      innerRadius={56}
                      outerRadius={86}
                      paddingAngle={4}
                      cornerRadius={4}
                      stroke="none"
                      animationDuration={650}
                    >
                      {categoryBreakdown
                        .filter((c) => c.count > 0)
                        .map((entry) => (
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
              </div>
            </div>
          </div>
        )}
      </div>
    </AppShell>
  );
};
