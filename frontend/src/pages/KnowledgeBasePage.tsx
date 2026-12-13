import React, { useRef, useState } from "react";
import { AlertCircle, BookOpen, FileText, Trash2, UploadCloud } from "lucide-react";
import { AppShell } from "../components/layout/AppShell";
import { ALLOWED_UPLOAD_EXTENSIONS } from "../data/agents";
import { useAgentOS } from "../context/AgentOSContext";

export const KnowledgeBasePage: React.FC = () => {
  const { canOperate, knowledgeItems, addKnowledgeFile, removeKnowledgeFile } = useAgentOS();
  const [error, setError] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);

  const handleUpload = async (file: File | null) => {
    if (!file) return;
    const res = await addKnowledgeFile(file);
    if (!res.ok) {
      setError(res.error ?? "Upload validation failed.");
    } else {
      setError(null);
    }
  };

  return (
    <AppShell breadcrumb="KNOWLEDGE BASE">
      <div className="space-y-6">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div>
            <h1 className="text-2xl sm:text-3xl font-bold text-white">Knowledge Base</h1>
            <p className="mt-1 text-sm text-slate-400">
              Upload validated CSV, text, Markdown, or JSON files persisted via `/api/uploads`.
            </p>
          </div>

          <button
            type="button"
            disabled={!canOperate}
            onClick={() => inputRef.current?.click()}
            className="inline-flex items-center gap-2 self-start rounded-xl bg-gradient-to-r from-[#8B5CF6] to-[#6366F1] px-4 py-2.5 text-xs font-semibold text-white disabled:opacity-50"
          >
            <UploadCloud className="h-4 w-4" />
            Stage Context File
          </button>
          <input
            ref={inputRef}
            type="file"
            accept={ALLOWED_UPLOAD_EXTENSIONS.join(",")}
            onChange={(e) => {
              void handleUpload(e.target.files?.[0] ?? null);
              e.target.value = "";
            }}
            className="hidden"
          />
        </div>

        {error && (
          <div className="flex items-center gap-2 rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-xs text-rose-300">
            <AlertCircle className="h-4 w-4 shrink-0" />
            {error}
          </div>
        )}

        {knowledgeItems.length === 0 ? (
          <div className="glass-panel rounded-2xl p-12 text-center space-y-3">
            <BookOpen className="mx-auto h-10 w-10 text-slate-500" />
            <h2 className="text-base font-semibold text-white">Knowledge Base is Empty</h2>
            <p className="mx-auto max-w-md text-xs text-slate-400">
              Upload `.csv`, `.txt`, `.md`, or `.json` files (up to 10 MB) to validate and preview
              reference documents.
            </p>
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {knowledgeItems.map((item) => (
              <div key={item.id} className="glass-panel rounded-2xl p-5 space-y-3">
                <div className="flex items-start justify-between gap-3">
                  <div className="flex items-center gap-3 min-w-0">
                    <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-violet-500/15 border border-violet-400/30">
                      <FileText className="h-5 w-5 text-violet-300" />
                    </div>
                    <div className="min-w-0">
                      <h3 className="text-sm font-semibold text-white truncate">{item.name}</h3>
                      <p className="text-[11px] text-slate-400">
                        {item.type} · {(item.sizeBytes / 1024).toFixed(1)} KB · Staged at{" "}
                        {item.uploadedAt}
                      </p>
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={() => removeKnowledgeFile(item.id)}
                    aria-label={`Remove ${item.name}`}
                    className="rounded-lg p-1.5 text-slate-400 hover:bg-rose-500/15 hover:text-rose-300 transition-colors"
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>

                {item.previewLines && item.previewLines.length > 0 && (
                  <pre className="overflow-x-auto rounded-xl bg-[#080B16]/90 p-3 font-mono text-[11px] text-slate-300">
                    {item.previewLines.join("\n")}
                  </pre>
                )}
              </div>
            ))}
          </div>
        )}
      </div>
    </AppShell>
  );
};
