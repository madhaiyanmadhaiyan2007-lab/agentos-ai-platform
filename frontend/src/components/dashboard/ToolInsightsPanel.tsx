import React from "react";
import {
  BarChart3,
  ExternalLink,
  FileSpreadsheet,
  Globe,
  Table2,
  Wrench,
} from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type {
  AnalysisResults,
  ChartMetadata,
  ResearchSource,
  ToolExecutionState,
} from "../../types/agentos";

const CHART_COLORS = ["#8B5CF6", "#38BDF8", "#10B981", "#F59E0B", "#EC4899", "#6366F1"];

interface ToolInsightsPanelProps {
  toolStates: ToolExecutionState[];
  sources?: ResearchSource[] | null;
  analysis?: AnalysisResults | null;
  charts?: ChartMetadata[] | null;
}

export const ToolInsightsPanel: React.FC<ToolInsightsPanelProps> = ({
  toolStates,
  sources,
  analysis,
  charts,
}) => {
  const hasTools = toolStates.length > 0;
  const hasSources = Boolean(sources && sources.length > 0);
  const hasAnalysis = Boolean(analysis && analysis.ok);
  const hasCharts = Boolean(charts && charts.length > 0);

  if (!hasTools && !hasSources && !hasAnalysis && !hasCharts) {
    return null;
  }

  const bm = (analysis?.business_metrics ?? {}) as Record<string, unknown>;

  return (
    <div className="space-y-4">
      {/* Live Tool Execution Cards */}
      {hasTools && (
        <div className="glass-panel rounded-2xl p-4 space-y-3">
          <div className="flex items-center justify-between">
            <span className="flex items-center gap-2 text-xs font-semibold text-white">
              <Wrench className="h-3.5 w-3.5 text-cyan-400" />
              Real-Time Tool Executions
            </span>
            <span className="text-[11px] text-slate-400">{toolStates.length} tool(s)</span>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
            {toolStates.map((t) => {
              const cardBorder =
                t.status === "completed"
                  ? "border-emerald-500/35 bg-emerald-500/10"
                  : t.status === "running"
                    ? "border-violet-400/60 bg-violet-500/15 animate-pulse"
                    : t.status === "failed"
                      ? "border-rose-500/45 bg-rose-500/10"
                      : "border-slate-700/80 bg-[#080B16]/85";
              const riskTone =
                t.riskLevel === "high"
                  ? "text-rose-300 border-rose-500/40 bg-rose-500/15"
                  : t.riskLevel === "medium"
                    ? "text-amber-300 border-amber-500/40 bg-amber-500/15"
                    : "text-emerald-300 border-emerald-500/35 bg-emerald-500/10";
              return (
                <div
                  key={t.toolName}
                  title={t.errorMessage ?? undefined}
                  className={`rounded-xl border p-3 space-y-1.5 ${cardBorder}`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-xs font-semibold text-white truncate">
                      {t.toolName}
                    </span>
                    <span className="rounded-full bg-black/35 px-2 py-0.5 text-[10px] font-semibold uppercase text-slate-200">
                      {t.status}
                    </span>
                  </div>
                  <div className="flex flex-wrap items-center justify-between gap-1.5 text-[10px]">
                    <div className="flex items-center gap-1.5">
                      {t.riskLevel && (
                        <span className={`rounded border px-1.5 py-0.5 uppercase ${riskTone}`}>
                          {t.riskLevel}
                        </span>
                      )}
                      {t.transport && (
                        <span className="rounded border border-cyan-500/30 bg-cyan-500/10 px-1.5 py-0.5 font-mono text-cyan-200">
                          {t.transport}
                        </span>
                      )}
                    </div>
                    <span className="font-mono text-slate-300">
                      {t.durationMs !== null && t.durationMs !== undefined ? `${t.durationMs} ms` : "—"}
                    </span>
                  </div>
                  {t.errorMessage && (
                    <p className="text-[10px] text-rose-300 truncate">{t.errorMessage}</p>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* Deterministic Dataset Summary Cards */}
      {hasAnalysis && (
        <div className="glass-panel rounded-2xl p-4 space-y-3">
          <div className="flex items-center justify-between">
            <span className="flex items-center gap-2 text-xs font-semibold text-white">
              <Table2 className="h-3.5 w-3.5 text-blue-400" />
              Dataset Summary (Pandas)
            </span>
            <span className="text-[11px] text-emerald-300">Deterministic</span>
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 text-xs">
            <div className="rounded-xl border border-slate-800 bg-[#080B16]/80 p-3">
              <span className="text-slate-400">Rows</span>
              <p className="mt-1 text-base font-bold tabular-nums text-white">
                {analysis?.row_count ?? 0}
              </p>
            </div>
            <div className="rounded-xl border border-slate-800 bg-[#080B16]/80 p-3">
              <span className="text-slate-400">Columns</span>
              <p className="mt-1 text-base font-bold tabular-nums text-white">
                {analysis?.column_count ?? 0}
              </p>
            </div>
            {bm.primary_metric ? (
              <>
                <div className="rounded-xl border border-slate-800 bg-[#080B16]/80 p-3">
                  <span className="text-slate-400 truncate block">
                    Total {String(bm.primary_metric)}
                  </span>
                  <p className="mt-1 text-base font-bold tabular-nums text-cyan-300">
                    {Number(bm.primary_metric_total ?? 0).toLocaleString(undefined, {
                      maximumFractionDigits: 2,
                    })}
                  </p>
                </div>
                <div className="rounded-xl border border-slate-800 bg-[#080B16]/80 p-3">
                  <span className="text-slate-400 truncate block">
                    Avg {String(bm.primary_metric)}
                  </span>
                  <p className="mt-1 text-base font-bold tabular-nums text-violet-300">
                    {Number(bm.primary_metric_average ?? 0).toLocaleString(undefined, {
                      maximumFractionDigits: 2,
                    })}
                  </p>
                </div>
              </>
            ) : (
              <div className="rounded-xl border border-slate-800 bg-[#080B16]/80 p-3">
                <span className="text-slate-400">Duplicates</span>
                <p className="mt-1 text-base font-bold tabular-nums text-white">
                  {analysis?.duplicate_rows ?? 0}
                </p>
              </div>
            )}
          </div>
        </div>
      )}

      {/* Interactive Recharts Visualizations from Computed Dataset */}
      {hasCharts && (
        <div className="glass-panel rounded-2xl p-4 space-y-3">
          <div className="flex items-center justify-between">
            <span className="flex items-center gap-2 text-xs font-semibold text-white">
              <BarChart3 className="h-3.5 w-3.5 text-violet-400" />
              Dataset Visualizations
            </span>
            <span className="text-[11px] text-slate-400">{charts!.length} chart(s)</span>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {charts!.slice(0, 4).map((ch) => (
              <div
                key={ch.id}
                className="rounded-xl border border-slate-800 bg-[#080B16]/80 p-3 space-y-2"
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="min-w-0">
                    <p className="text-xs font-semibold text-white truncate">{ch.title}</p>
                    <p className="text-[10px] text-slate-400 truncate">{ch.subtitle}</p>
                  </div>
                  <span className="rounded bg-violet-500/15 px-2 py-0.5 font-mono text-[10px] uppercase text-violet-300">
                    {ch.chart_type}
                  </span>
                </div>

                {ch.chart_type === "heatmap" ? (
                  <img
                    src={ch.image_url}
                    alt={ch.title}
                    className="h-44 w-full object-contain rounded-lg bg-[#0B1020]"
                  />
                ) : ch.chart_type === "pie" ? (
                  <div className="h-44">
                    <ResponsiveContainer width="100%" height="100%">
                      <PieChart>
                        <Pie
                          data={ch.series_data}
                          dataKey={ch.y_key}
                          nameKey={ch.x_key}
                          innerRadius={34}
                          outerRadius={58}
                          paddingAngle={3}
                        >
                          {ch.series_data.map((_, idx) => (
                            <Cell key={idx} fill={CHART_COLORS[idx % CHART_COLORS.length]} />
                          ))}
                        </Pie>
                        <Tooltip
                          contentStyle={{
                            backgroundColor: "#0F172A",
                            borderColor: "rgba(139,92,246,0.4)",
                            borderRadius: "0.75rem",
                            fontSize: "11px",
                            color: "#F8FAFC",
                          }}
                        />
                      </PieChart>
                    </ResponsiveContainer>
                  </div>
                ) : ch.chart_type === "line" ? (
                  <div className="h-44">
                    <ResponsiveContainer width="100%" height="100%">
                      <LineChart data={ch.series_data}>
                        <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.1)" />
                        <XAxis dataKey={ch.x_key} stroke="#64748B" fontSize={10} />
                        <YAxis stroke="#64748B" fontSize={10} />
                        <Tooltip
                          contentStyle={{
                            backgroundColor: "#0F172A",
                            borderColor: "rgba(56,189,248,0.4)",
                            borderRadius: "0.75rem",
                            fontSize: "11px",
                            color: "#F8FAFC",
                          }}
                        />
                        <Line
                          type="monotone"
                          dataKey={ch.y_key}
                          stroke="#38BDF8"
                          strokeWidth={2}
                          dot={{ r: 3 }}
                        />
                      </LineChart>
                    </ResponsiveContainer>
                  </div>
                ) : (
                  <div className="h-44">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={ch.series_data}>
                        <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="rgba(148,163,184,0.1)" />
                        <XAxis dataKey={ch.x_key} stroke="#64748B" fontSize={10} />
                        <YAxis stroke="#64748B" fontSize={10} />
                        <Tooltip
                          contentStyle={{
                            backgroundColor: "#0F172A",
                            borderColor: "rgba(139,92,246,0.4)",
                            borderRadius: "0.75rem",
                            fontSize: "11px",
                            color: "#F8FAFC",
                          }}
                        />
                        <Bar dataKey={ch.y_key} radius={[5, 5, 0, 0]}>
                          {ch.series_data.map((_, idx) => (
                            <Cell key={idx} fill={CHART_COLORS[idx % CHART_COLORS.length]} />
                          ))}
                        </Bar>
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Research Source Cards with Clickable URLs */}
      {hasSources && (
        <div className="glass-panel rounded-2xl p-4 space-y-3">
          <div className="flex items-center justify-between">
            <span className="flex items-center gap-2 text-xs font-semibold text-white">
              <Globe className="h-3.5 w-3.5 text-cyan-400" />
              Retrieved Web Sources
            </span>
            <span className="text-[11px] text-slate-400">{sources!.length} citation(s)</span>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
            {sources!.map((src, idx) => (
              <a
                key={`${src.url}-${idx}`}
                href={src.url}
                target="_blank"
                rel="noopener noreferrer"
                className="group rounded-xl border border-slate-800 bg-[#080B16]/85 p-3 hover:border-cyan-400/50 transition-colors block"
              >
                <div className="flex items-start justify-between gap-2">
                  <p className="text-xs font-semibold text-cyan-300 group-hover:text-cyan-200 line-clamp-1">
                    {src.title}
                  </p>
                  <ExternalLink className="h-3.5 w-3.5 shrink-0 text-slate-500 group-hover:text-cyan-300" />
                </div>
                <p className="mt-1 text-[11px] text-slate-400 line-clamp-2">{src.snippet}</p>
                <p className="mt-1.5 font-mono text-[10px] text-slate-500 truncate">
                  {src.domain || src.url}
                  {src.published_date ? ` · ${src.published_date}` : ""}
                </p>
              </a>
            ))}
          </div>
        </div>
      )}
    </div>
  );
};
export { FileSpreadsheet };
