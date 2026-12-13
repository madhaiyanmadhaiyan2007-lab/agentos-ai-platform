import React, { useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { AlertTriangle, CheckCircle2, Clock, ShieldAlert, ShieldCheck, X, XCircle } from "lucide-react";
import type { ApprovalRequestItem } from "../../types/agentos";

interface ApprovalModalProps {
  approval: ApprovalRequestItem | null;
  onClose: () => void;
  onDecide: (approvalId: string, approved: boolean, note: string) => Promise<{ ok: boolean; error?: string }>;
}

const RISK_STYLES: Record<string, { badge: string; iconColor: string; border: string }> = {
  high: {
    badge: "border-rose-500/50 bg-rose-500/15 text-rose-300",
    iconColor: "text-rose-400",
    border: "border-rose-500/45",
  },
  medium: {
    badge: "border-amber-500/50 bg-amber-500/15 text-amber-300",
    iconColor: "text-amber-400",
    border: "border-amber-500/45",
  },
  low: {
    badge: "border-emerald-500/50 bg-emerald-500/15 text-emerald-300",
    iconColor: "text-emerald-400",
    border: "border-emerald-500/45",
  },
};

export const ApprovalModal: React.FC<ApprovalModalProps> = ({ approval, onClose, onDecide }) => {
  const [note, setNote] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!approval) return null;

  const risk = RISK_STYLES[approval.risk_level] ?? RISK_STYLES.medium;

  const handleAction = async (approved: boolean) => {
    if (submitting) return;
    setSubmitting(true);
    setError(null);
    const res = await onDecide(approval.id, approved, note.trim());
    setSubmitting(false);
    if (!res.ok) {
      setError(res.error ?? "Failed to record decision.");
    } else {
      setNote("");
    }
  };

  return (
    <AnimatePresence>
      <div
        className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/75 backdrop-blur-md"
        role="dialog"
        aria-modal="true"
        aria-labelledby="hitl-modal-title"
      >
        <motion.div
          initial={{ opacity: 0, scale: 0.96, y: 12 }}
          animate={{ opacity: 1, scale: 1, y: 0 }}
          exit={{ opacity: 0, scale: 0.96, y: 12 }}
          className={`w-full max-w-xl rounded-2xl border ${risk.border} bg-[#0B1020] shadow-[0_24px_80px_rgba(0,0,0,0.75)] overflow-hidden`}
        >
          {/* Header */}
          <div className="flex items-start justify-between gap-3 border-b border-slate-800/80 bg-[#111827]/80 px-5 py-4">
            <div className="flex items-center gap-3">
              <div className="flex h-10 w-10 items-center justify-center rounded-xl border border-amber-500/40 bg-amber-500/15">
                <ShieldAlert className={`h-5 w-5 ${risk.iconColor}`} />
              </div>
              <div>
                <h2 id="hitl-modal-title" className="text-base font-bold text-white">
                  Human Approval Required
                </h2>
                <p className="text-xs text-slate-400">
                  Workflow paused pending operator authorization · <span className="font-mono text-slate-300">{approval.task_id}</span>
                </p>
              </div>
            </div>
            <button
              type="button"
              onClick={onClose}
              aria-label="Minimize approval dialog"
              className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white transition-colors"
            >
              <X className="h-4 w-4" />
            </button>
          </div>

          {/* Body */}
          <div className="p-5 space-y-4 text-xs">
            <div className="flex flex-wrap items-center gap-2">
              <span className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 font-semibold uppercase tracking-wide ${risk.badge}`}>
                <AlertTriangle className="h-3 w-3" />
                {approval.risk_level} Risk
              </span>
              <span className="rounded-full border border-violet-500/35 bg-violet-500/10 px-2.5 py-0.5 font-mono text-violet-200">
                Action: {approval.action_name}
              </span>
              {approval.tool_name && (
                <span className="rounded-full border border-cyan-500/35 bg-cyan-500/10 px-2.5 py-0.5 font-mono text-cyan-200">
                  Tool: {approval.tool_name}
                </span>
              )}
            </div>

            <div className="rounded-xl border border-slate-800 bg-[#080B16]/90 p-3.5 space-y-1">
              <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">Purpose & Scope</p>
              <p className="text-sm text-slate-100 leading-relaxed">{approval.purpose}</p>
            </div>

            {approval.parameters && Object.keys(approval.parameters).length > 0 && (
              <div className="space-y-1.5">
                <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                  Requested Parameters
                </p>
                <pre className="max-h-40 overflow-auto rounded-xl border border-slate-800 bg-[#080B16] p-3 font-mono text-[11px] text-cyan-200">
                  {JSON.stringify(approval.parameters, null, 2)}
                </pre>
              </div>
            )}

            {approval.expires_at && (
              <div className="flex items-center gap-1.5 text-[11px] text-slate-400">
                <Clock className="h-3.5 w-3.5 text-amber-400" />
                <span>Checkpoint expires at {new Date(approval.expires_at).toLocaleTimeString()}</span>
              </div>
            )}

            <div>
              <label htmlFor="approval-note" className="block text-[11px] font-semibold uppercase tracking-wider text-slate-400 mb-1.5">
                Operator Decision Note (Optional)
              </label>
              <input
                id="approval-note"
                type="text"
                value={note}
                onChange={(e) => setNote(e.target.value)}
                placeholder="Reason for approving or rejecting..."
                maxLength={500}
                className="w-full rounded-xl border border-slate-700 bg-[#080B16] px-3 py-2 text-xs text-white placeholder:text-slate-500 focus:border-violet-400 focus:outline-none"
              />
            </div>

            {error && (
              <p className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-300" role="alert">
                {error}
              </p>
            )}
          </div>

          {/* Actions */}
          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-800/80 bg-[#111827]/70 px-5 py-3.5">
            <div className="flex items-center gap-1.5 text-[11px] text-slate-400">
              <ShieldCheck className="h-3.5 w-3.5 text-emerald-400" />
              <span>Enforced by backend LangGraph checkpoint</span>
            </div>
            <div className="flex items-center gap-2.5">
              <button
                type="button"
                disabled={submitting}
                onClick={() => void handleAction(false)}
                className="inline-flex items-center gap-1.5 rounded-xl border border-rose-500/50 bg-rose-500/15 px-4 py-2 text-xs font-semibold text-rose-200 hover:bg-rose-500/25 disabled:opacity-50 transition-colors"
              >
                <XCircle className="h-3.5 w-3.5" />
                Reject & Halt
              </button>
              <button
                type="button"
                disabled={submitting}
                onClick={() => void handleAction(true)}
                className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-emerald-500 to-teal-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:brightness-110 disabled:opacity-50 transition-all shadow-[0_0_20px_rgba(16,185,129,0.35)]"
              >
                <CheckCircle2 className="h-3.5 w-3.5" />
                {submitting ? "Submitting..." : "Approve & Resume"}
              </button>
            </div>
          </div>
        </motion.div>
      </div>
    </AnimatePresence>
  );
};
