import React from "react";

interface AgentOSLogoProps {
  compact?: boolean;
  showSubtitle?: boolean;
}

export const AgentOSLogo: React.FC<AgentOSLogoProps> = ({ compact = false, showSubtitle = true }) => {
  return (
    <div className="flex items-center gap-3 select-none">
      <div className="relative flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-violet-600/30 via-indigo-600/20 to-sky-500/20 border border-violet-400/35 shadow-[0_0_20px_rgba(139,92,246,0.3)]">
        <svg viewBox="0 0 36 36" className="h-6 w-6" fill="none" aria-hidden="true">
          <defs>
            <linearGradient id="agentosLogoGrad" x1="4" y1="4" x2="32" y2="32" gradientUnits="userSpaceOnUse">
              <stop offset="0%" stopColor="#A78BFA" />
              <stop offset="55%" stopColor="#8B5CF6" />
              <stop offset="100%" stopColor="#38BDF8" />
            </linearGradient>
          </defs>
          <path
            d="M18 4L30 29H24.2L21.5 23H14.5L11.8 29H6L18 4Z"
            stroke="url(#agentosLogoGrad)"
            strokeWidth="2.4"
            strokeLinejoin="round"
          />
          <path d="M15.4 19.5H20.6L18 13.5L15.4 19.5Z" fill="url(#agentosLogoGrad)" />
          <circle cx="18" cy="4.5" r="2" fill="#38BDF8" />
        </svg>
      </div>
      {!compact && (
        <div className="min-w-0">
          <div className="flex items-center gap-1.5">
            <span className="text-lg font-bold tracking-tight text-[#F8FAFC]">AgentOS</span>
          </div>
          {showSubtitle && (
            <p className="text-[11px] font-medium tracking-wide text-slate-400 truncate">
              AI Digital Employee
            </p>
          )}
        </div>
      )}
    </div>
  );
};
