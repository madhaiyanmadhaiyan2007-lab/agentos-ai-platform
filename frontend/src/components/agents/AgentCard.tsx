import React from "react";
import { motion } from "framer-motion";
import {
  AlertTriangle,
  BarChart3,
  Brain,
  CheckCircle2,
  Clock,
  Loader2,
  Search,
  ShieldCheck,
  Zap,
} from "lucide-react";
import type { AgentDefinition, AgentId, AgentStatus } from "../../types/agentos";

const AGENT_ICONS: Record<AgentId, React.ComponentType<{ className?: string }>> = {
  planner: Brain,
  research: Search,
  analysis: BarChart3,
  executor: Zap,
  verifier: ShieldCheck,
};

export interface AgentTheme {
  labelColor: string;
  iconBg: string;
  idleBorder: string;
  activeBorder: string;
  activeBg: string;
  glowShadow: string;
  dotColor: string;
}

export const AGENT_THEMES: Record<AgentId, AgentTheme> = {
  planner: {
    labelColor: "text-violet-300",
    iconBg: "from-violet-500/35 to-purple-600/20 text-violet-200 border-violet-400/35",
    idleBorder: "border-violet-500/20 hover:border-violet-400/45",
    activeBorder: "border-violet-400/90",
    activeBg: "bg-gradient-to-b from-violet-950/70 via-[#111827]/95 to-[#0D1325]",
    glowShadow: "shadow-[0_0_26px_rgba(139,92,246,0.38)]",
    dotColor: "bg-violet-400",
  },
  research: {
    labelColor: "text-cyan-300",
    iconBg: "from-cyan-500/35 to-teal-500/20 text-cyan-200 border-cyan-400/35",
    idleBorder: "border-cyan-500/20 hover:border-cyan-400/45",
    activeBorder: "border-cyan-400/90",
    activeBg: "bg-gradient-to-b from-cyan-950/65 via-[#111827]/95 to-[#0D1325]",
    glowShadow: "shadow-[0_0_26px_rgba(6,182,212,0.36)]",
    dotColor: "bg-cyan-400",
  },
  analysis: {
    labelColor: "text-blue-300",
    iconBg: "from-blue-500/35 to-indigo-600/20 text-blue-200 border-blue-400/35",
    idleBorder: "border-blue-500/20 hover:border-blue-400/45",
    activeBorder: "border-blue-400/90",
    activeBg: "bg-gradient-to-b from-blue-950/70 via-[#111827]/95 to-[#0D1325]",
    glowShadow: "shadow-[0_0_26px_rgba(59,130,246,0.38)]",
    dotColor: "bg-blue-400",
  },
  executor: {
    labelColor: "text-amber-300",
    iconBg: "from-amber-500/35 to-orange-500/20 text-amber-200 border-amber-400/35",
    idleBorder: "border-amber-500/20 hover:border-amber-400/45",
    activeBorder: "border-amber-400/90",
    activeBg: "bg-gradient-to-b from-amber-950/55 via-[#111827]/95 to-[#0D1325]",
    glowShadow: "shadow-[0_0_26px_rgba(245,158,11,0.34)]",
    dotColor: "bg-amber-400",
  },
  verifier: {
    labelColor: "text-emerald-300",
    iconBg: "from-emerald-500/35 to-teal-600/20 text-emerald-200 border-emerald-400/35",
    idleBorder: "border-emerald-500/20 hover:border-emerald-400/45",
    activeBorder: "border-emerald-400/90",
    activeBg: "bg-gradient-to-b from-emerald-950/60 via-[#111827]/95 to-[#0D1325]",
    glowShadow: "shadow-[0_0_26px_rgba(16,185,129,0.35)]",
    dotColor: "bg-emerald-400",
  },
};

const STATE_BADGE: Record<AgentStatus, { label: string; className: string }> = {
  idle: {
    label: "Idle",
    className: "text-slate-400 bg-slate-800/80 border-slate-700/70",
  },
  pending: {
    label: "Pending",
    className: "text-sky-300 bg-sky-500/15 border-sky-400/35",
  },
  running: {
    label: "Running",
    className: "text-white bg-violet-500/30 border-violet-300/60",
  },
  completed: {
    label: "Completed",
    className: "text-emerald-300 bg-emerald-500/15 border-emerald-400/40",
  },
  skipped: {
    label: "Skipped",
    className: "text-slate-400 bg-slate-800/70 border-slate-600/60",
  },
  failed: {
    label: "Failed",
    className: "text-rose-300 bg-rose-500/15 border-rose-400/45",
  },
  cancelled: {
    label: "Cancelled",
    className: "text-amber-300 bg-amber-500/15 border-amber-400/40",
  },
};

function renderStateIndicator(status: AgentStatus, theme: AgentTheme) {
  switch (status) {
    case "completed":
      return <CheckCircle2 className="h-4 w-4 text-emerald-400 drop-shadow-[0_0_6px_rgba(16,185,129,0.5)]" aria-label="Completed" />;
    case "running":
      return <Loader2 className={`h-4 w-4 animate-spin ${theme.labelColor}`} aria-label="Running" />;
    case "pending":
      return <Clock className="h-4 w-4 text-sky-400" aria-label="Pending" />;
    case "failed":
      return <AlertTriangle className="h-4 w-4 text-rose-400" aria-label="Failed" />;
    case "cancelled":
      return <AlertTriangle className="h-4 w-4 text-amber-400" aria-label="Cancelled" />;
    default:
      return <span className={`h-2 w-2 rounded-full opacity-55 ${theme.dotColor}`} aria-label="Idle" />;
  }
}

interface AgentCardProps {
  agent: AgentDefinition;
  status: AgentStatus;
  statusMessage?: string;
  compact?: boolean;
  onClick?: () => void;
}

export const AgentCard: React.FC<AgentCardProps> = ({
  agent,
  status,
  statusMessage,
  compact = false,
  onClick,
}) => {
  const Icon = AGENT_ICONS[agent.id];
  const theme = AGENT_THEMES[agent.id];
  const badge = STATE_BADGE[status];

  const surfaceClasses =
    status === "running"
      ? `${theme.activeBorder} ${theme.activeBg} ${theme.glowShadow}`
      : status === "completed"
        ? "border-emerald-500/50 bg-[#0D1A26]/90 shadow-[0_0_18px_rgba(16,185,129,0.16)]"
        : status === "failed"
          ? "border-rose-500/65 bg-rose-950/25 shadow-[0_0_20px_rgba(244,63,94,0.22)]"
          : status === "pending"
            ? "border-sky-500/35 bg-[#0E162B]/90"
            : status === "skipped"
              ? "border-dashed border-slate-700/80 bg-[#0A0F1E]/60 opacity-75"
              : `${theme.idleBorder} bg-[#0D1426]/85`;

  return (
    <motion.div
      whileHover={{ y: -4, scale: 1.015 }}
      transition={{ type: "spring", stiffness: 340, damping: 24 }}
      onClick={onClick}
      role={onClick ? "button" : undefined}
      tabIndex={onClick ? 0 : undefined}
      onKeyDown={
        onClick
          ? (e) => {
              if (e.key === "Enter" || e.key === " ") {
                e.preventDefault();
                onClick();
              }
            }
          : undefined
      }
      className={`relative rounded-xl border p-3.5 transition-all backdrop-blur-xl ${surfaceClasses} ${
        onClick ? "cursor-pointer focus:outline-none focus:ring-2 focus:ring-violet-500/60" : ""
      }`}
    >
      {/* Top-right status indicator */}
      <div className="absolute right-2.5 top-2.5 flex items-center gap-1.5">
        {!compact && (
          <span className={`rounded-full border px-2 py-0.5 text-[10px] font-medium ${badge.className}`}>
            {badge.label}
          </span>
        )}
        {compact && renderStateIndicator(status, theme)}
      </div>

      {compact ? (
        <div className="flex flex-col items-center text-center pt-1.5">
          <div
            className={`mb-2.5 flex h-11 w-11 items-center justify-center rounded-xl bg-gradient-to-br border ${theme.iconBg}`}
          >
            <Icon className="h-5 w-5" />
          </div>
          <p className="text-xs font-semibold text-[#F8FAFC] leading-tight">{agent.name}</p>
          <p className="mt-1 text-[11px] text-slate-400 line-clamp-2 leading-snug">{agent.role}</p>
          <span
            className={`mt-2.5 inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[10px] font-medium ${badge.className}`}
          >
            {badge.label}
          </span>
        </div>
      ) : (
        <div className="space-y-3">
          <div className="flex items-start gap-3 pr-20">
            <div
              className={`flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br border ${theme.iconBg}`}
            >
              <Icon className="h-5 w-5" />
            </div>
            <div className="min-w-0">
              <h3 className="text-sm font-semibold text-[#F8FAFC]">{agent.name}</h3>
              <p className={`text-xs font-medium ${theme.labelColor}`}>{agent.role}</p>
            </div>
          </div>

          <p className="text-xs text-slate-300 leading-relaxed">{agent.description}</p>

          {statusMessage && (
            <div className="flex items-center gap-2 rounded-lg border border-slate-800 bg-[#080B16]/75 px-2.5 py-1.5 text-[11px] text-slate-300">
              {renderStateIndicator(status, theme)}
              <span className="truncate">{statusMessage}</span>
            </div>
          )}

          <div className="flex flex-wrap gap-1.5 pt-1">
            {agent.allowedTools.map((tool) => (
              <span
                key={tool}
                className="rounded-md border border-slate-700/70 bg-[#080B16]/70 px-2 py-0.5 font-mono text-[10px] text-sky-300"
              >
                {tool}
              </span>
            ))}
          </div>
        </div>
      )}
    </motion.div>
  );
};
