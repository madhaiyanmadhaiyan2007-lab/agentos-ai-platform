import React, { useState } from "react";
import { CheckCircle2, Download, Eye, FileDown, FileSpreadsheet, FileText, X } from "lucide-react";
import { AppShell } from "../components/layout/AppShell";
import { useAgentOS } from "../context/AgentOSContext";
import type { GeneratedOutputArtifact } from "../types/agentos";

function formatBytes(bytes?: number): string {
  if (!bytes || bytes <= 0) return "—";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function downloadArtifactMarkdown(artifact: GeneratedOutputArtifact) {
  const md = [
    `# ${artifact.title}`,
    "",
    `- **Execution ID:** ${artifact.executionId}`,
    `- **Category:** ${artifact.category}`,
    `- **Generated:** ${artifact.createdAt}`,
    "",
    "## Summary",
    artifact.summary,
    "",
    ...artifact.sections.flatMap((s) => [`## ${s.heading}`, s.content, ""]),
  ].join("\n");

  const blob = new Blob([md], { type: "text/markdown;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `${artifact.executionId.toLowerCase()}-preview.md`;
  a.click();
  URL.revokeObjectURL(url);
}

export const ReportsPage: React.FC = () => {
  const { artifacts } = useAgentOS();
  const [selected, setSelected] = useState<GeneratedOutputArtifact | null>(null);

  return (
    <AppShell breadcrumb="REPORTS & DOWNLOADS">
      <div className="space-y-6">
        <div>
          <h1 className="text-2xl sm:text-3xl font-bold text-white">Reports & Downloads</h1>
          <p className="mt-1 text-sm text-slate-400">
            Inspect and download generated PDF reports, Excel workbooks (.xlsx), and structured briefs.
          </p>
        </div>

        {artifacts.length === 0 ? (
          <div className="glass-panel rounded-2xl p-12 text-center space-y-3">
            <FileDown className="mx-auto h-10 w-10 text-slate-500" />
            <h2 className="text-base font-semibold text-white">No Generated Reports Yet</h2>
            <p className="mx-auto max-w-md text-xs text-slate-400">
              Execute a research, CSV analysis, or reporting task in Mission Control or New Task to
              generate downloadable PDF and Excel artifacts.
            </p>
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {artifacts.map((art) => {
              const isPdf = art.format.toUpperCase() === "PDF" || art.fileName?.endsWith(".pdf");
              const isExcel = art.format.toUpperCase() === "XLSX" || art.fileName?.endsWith(".xlsx");
              const FormatIcon = isExcel ? FileSpreadsheet : FileText;

              return (
                <div key={art.id} className="glass-panel rounded-2xl p-5 flex flex-col justify-between gap-4">
                  <div>
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-mono text-[11px] text-violet-300">{art.executionId}</span>
                      <div className="flex items-center gap-1.5">
                        <span
                          className={`rounded px-2 py-0.5 text-[10px] font-semibold ${
                            isPdf
                              ? "bg-rose-500/15 text-rose-300"
                              : isExcel
                                ? "bg-emerald-500/15 text-emerald-300"
                                : "bg-sky-500/15 text-sky-300"
                          }`}
                        >
                          {art.format}
                        </span>
                        <span
                          className={`inline-flex items-center gap-1 rounded px-2 py-0.5 text-[10px] font-semibold ${
                            art.isDemo || art.isUnverified
                              ? "bg-amber-500/15 text-amber-300"
                              : "bg-emerald-500/15 text-emerald-300"
                          }`}
                        >
                          {!art.isDemo && !art.isUnverified && <CheckCircle2 className="h-3 w-3" />}
                          {art.isDemo ? "DEMO" : art.isUnverified ? "UNVERIFIED DRAFT" : "VERIFIED"}
                        </span>
                      </div>
                    </div>

                    <div className="mt-2.5 flex items-start gap-2.5">
                      <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-slate-700/80 bg-[#080B16]/80">
                        <FormatIcon
                          className={`h-4 w-4 ${
                            isPdf ? "text-rose-300" : isExcel ? "text-emerald-300" : "text-violet-300"
                          }`}
                        />
                      </div>
                      <div className="min-w-0">
                        <h2 className="text-base font-semibold text-white truncate">{art.title}</h2>
                        <p className="text-[11px] text-slate-400">
                          {formatBytes(art.sizeBytes)} · {new Date(art.createdAt).toLocaleString()}
                        </p>
                      </div>
                    </div>

                    <p className="mt-2.5 text-xs text-slate-300 leading-relaxed line-clamp-3">
                      {art.summary}
                    </p>
                  </div>

                  <div className="flex flex-wrap items-center gap-2.5 pt-2 border-t border-slate-800/80">
                    <button
                      type="button"
                      onClick={() => setSelected(art)}
                      className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700 bg-slate-900 px-3.5 py-2 text-xs font-medium text-slate-200 hover:border-violet-500/50"
                    >
                      <Eye className="h-3.5 w-3.5" />
                      Preview
                    </button>
                    <a
                      href={art.downloadUrl ?? `/api/reports/${art.id}/download`}
                      download={art.fileName ?? `${art.executionId.toLowerCase()}-report.md`}
                      onClick={(e) => {
                        if (!art.downloadUrl) {
                          e.preventDefault();
                          downloadArtifactMarkdown(art);
                        }
                      }}
                      className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-[#8B5CF6] to-[#6366F1] px-3.5 py-2 text-xs font-semibold text-white hover:brightness-110 transition-all"
                    >
                      <Download className="h-3.5 w-3.5" />
                      Download {isPdf ? "PDF" : isExcel ? "Excel" : "Report"}
                    </a>
                  </div>
                </div>
              );
            })}
          </div>
        )}

        {selected && (
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
            <div className="glass-panel-purple w-full max-w-4xl rounded-2xl p-6 space-y-4 max-h-[90vh] overflow-y-auto">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <span className="font-mono text-xs text-violet-300">
                    {selected.executionId} · {selected.format} ({formatBytes(selected.sizeBytes)})
                  </span>
                  <h3 className="text-lg font-bold text-white">{selected.title}</h3>
                </div>
                <div className="flex items-center gap-2">
                  {selected.downloadUrl && (
                    <a
                      href={selected.downloadUrl}
                      download={selected.fileName ?? `${selected.executionId.toLowerCase()}.pdf`}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-gradient-to-r from-[#8B5CF6] to-[#6366F1] px-3 py-1.5 text-xs font-semibold text-white hover:brightness-110 transition-all"
                    >
                      <Download className="h-3.5 w-3.5" />
                      Download
                    </a>
                  )}
                  <button
                    type="button"
                    onClick={() => setSelected(null)}
                    className="rounded-lg p-1.5 text-slate-400 hover:text-white"
                    aria-label="Close report preview"
                  >
                    <X className="h-5 w-5" />
                  </button>
                </div>
              </div>
              <p className="text-xs text-slate-300 leading-relaxed">{selected.summary}</p>
              {(selected.format.toUpperCase() === "PDF" || selected.fileName?.toLowerCase().endsWith(".pdf")) &&
              selected.downloadUrl ? (
                <div className="overflow-hidden rounded-xl border border-slate-700/80 bg-slate-950">
                  <iframe
                    src={`${selected.downloadUrl}${selected.downloadUrl.includes("?") ? "&" : "?"}inline=true`}
                    title={`PDF preview for ${selected.title}`}
                    className="h-[62vh] w-full bg-white"
                  />
                </div>
              ) : (
                <div className="space-y-3">
                  {selected.sections.map((sec) => (
                    <div key={sec.heading} className="rounded-xl border border-slate-800 bg-[#080B16]/85 p-3.5">
                      <h4 className="text-xs font-semibold text-sky-300">{sec.heading}</h4>
                      <p className="mt-1 whitespace-pre-wrap text-xs text-slate-200 leading-relaxed">
                        {sec.content}
                      </p>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        )}
      </div>
    </AppShell>
  );
};
