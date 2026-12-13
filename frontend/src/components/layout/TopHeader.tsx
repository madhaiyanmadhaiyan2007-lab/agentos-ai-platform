import React, { useState } from "react";
import { useNavigate } from "react-router-dom";
import { Bell, Cpu, LogOut, Menu, RefreshCw, ShieldAlert, Wifi, WifiOff } from "lucide-react";
import { useAgentOS } from "../../context/AgentOSContext";

interface TopHeaderProps {
  breadcrumb: string;
  onOpenMobileMenu: () => void;
}

export const TopHeader: React.FC<TopHeaderProps> = ({ breadcrumb, onOpenMobileMenu }) => {
  const {
    authUser,
    logout,
    health,
    refreshHealth,
    logs,
    mcpStatus,
    approvals,
    pendingApprovalCount,
    setActiveApprovalModal,
  } = useAgentOS();
  const [notifOpen, setNotifOpen] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const navigate = useNavigate();

  const handleRefresh = async () => {
    setRefreshing(true);
    await refreshHealth();
    setRefreshing(false);
  };

  const isOnline = health.status === "ok";

  return (
    <header className="sticky top-0 z-30 flex items-center justify-between gap-4 border-b border-slate-800/70 bg-[#080B16]/80 backdrop-blur-xl px-4 sm:px-6 py-3">
      <div className="flex items-center gap-3 min-w-0">
        <button
          type="button"
          onClick={onOpenMobileMenu}
          aria-label="Open navigation menu"
          className="lg:hidden inline-flex h-9 w-9 items-center justify-center rounded-xl border border-slate-800 bg-slate-900/80 text-slate-300 hover:text-white"
        >
          <Menu className="h-4 w-4" />
        </button>
        <p className="text-[11px] sm:text-xs font-semibold tracking-[0.14em] uppercase text-slate-400 truncate">
          WORKSPACE <span className="text-slate-600 mx-1">/</span>{" "}
          <span className="text-slate-200">{breadcrumb}</span>
        </p>
      </div>

      <div className="flex items-center gap-2 sm:gap-2.5">
        {/* Pending Approval Badge Pill */}
        {pendingApprovalCount > 0 && (
          <button
            type="button"
            onClick={() => {
              const firstPending = approvals.find((a) => a.status === "pending");
              if (firstPending) setActiveApprovalModal(firstPending);
              else navigate("/approvals");
            }}
            title="Review pending Human-in-the-Loop approval checkpoint"
            className="inline-flex items-center gap-1.5 rounded-full border border-amber-400/60 bg-amber-500/20 px-2.5 py-1 text-xs font-semibold text-amber-200 hover:bg-amber-500/30 animate-pulse transition-colors"
          >
            <ShieldAlert className="h-3.5 w-3.5 text-amber-300" />
            <span>{pendingApprovalCount} Approval Pending</span>
          </button>
        )}

        {/* MCP Connection Status Indicator */}
        <button
          type="button"
          onClick={() => navigate("/agents")}
          title={mcpStatus?.note ?? "Inspect Model Context Protocol status & Tool Registry"}
          className={`hidden md:inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium transition-colors ${
            mcpStatus?.enabled && mcpStatus?.connected
              ? "border-cyan-500/40 bg-cyan-500/10 text-cyan-300 hover:bg-cyan-500/15"
              : mcpStatus?.enabled
                ? "border-amber-500/40 bg-amber-500/10 text-amber-300 hover:bg-amber-500/15"
                : "border-slate-700 bg-slate-900/80 text-slate-400 hover:text-slate-200"
          }`}
        >
          <Cpu className="h-3.5 w-3.5" />
          <span>
            {mcpStatus?.enabled
              ? mcpStatus.connected
                ? `MCP Connected (${mcpStatus.discovered_tools_count})`
                : "MCP Fallback"
              : "MCP Off (Fallback)"}
          </span>
        </button>

        {/* Live Backend Health Status Pill */}
        <button
          type="button"
          onClick={() => void handleRefresh()}
          title="Click to check FastAPI /api/health status"
          className={`inline-flex items-center gap-2 rounded-full border px-3 py-1 text-xs font-medium transition-colors ${
            isOnline
              ? "border-emerald-500/35 bg-emerald-500/10 text-emerald-300 hover:bg-emerald-500/15"
              : health.status === "checking"
                ? "border-slate-700 bg-slate-800/80 text-slate-300"
                : "border-rose-500/40 bg-rose-500/10 text-rose-300 hover:bg-rose-500/15"
          }`}
        >
          {isOnline ? (
            <Wifi className="h-3.5 w-3.5 text-emerald-400" />
          ) : (
            <WifiOff className="h-3.5 w-3.5 text-rose-400" />
          )}
          <span className="hidden sm:inline">
            {isOnline
              ? health.mode === "live"
                ? `API Online (Live · ${health.gemini_model ?? "Gemini"})`
                : "API Online (Demo Mode)"
              : health.status === "checking"
                ? "Checking API..."
                : "API Offline"}
          </span>
          <span className="sm:hidden">{isOnline ? "API OK" : "Offline"}</span>
          <RefreshCw className={`h-3 w-3 opacity-75 ${refreshing ? "animate-spin" : ""}`} />
        </button>

        {/* Notifications */}
        <div className="relative">
          <button
            type="button"
            onClick={() => setNotifOpen((prev) => !prev)}
            aria-label="Toggle notifications"
            className="relative inline-flex h-9 w-9 items-center justify-center rounded-xl border border-slate-800 bg-[#111827]/80 text-slate-300 hover:text-white hover:border-violet-500/40 transition-colors"
          >
            <Bell className="h-4 w-4" />
            {logs.length > 0 && (
              <span className="absolute right-2 top-2 h-2 w-2 rounded-full bg-rose-500" />
            )}
          </button>

          {notifOpen && (
            <div className="absolute right-0 mt-2 w-72 rounded-2xl border border-slate-700/80 bg-[#0F1629] p-3 shadow-2xl">
              <div className="flex items-center justify-between border-b border-slate-800 pb-2 mb-2">
                <span className="text-xs font-semibold text-white">Recent Events</span>
                <span className="text-[11px] text-slate-400">{logs.length} events</span>
              </div>
              {logs.length === 0 ? (
                <p className="py-3 text-center text-xs text-slate-400">
                  No execution notifications yet.
                </p>
              ) : (
                <ul className="max-h-48 space-y-1.5 overflow-y-auto text-xs">
                  {logs.slice(-5).reverse().map((item) => (
                    <li key={item.id} className="rounded-lg bg-slate-900/80 px-2.5 py-1.5 text-slate-300">
                      <span className="font-mono text-[10px] text-violet-400">[{item.agent}]</span>{" "}
                      <span className="line-clamp-2">{item.message}</span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </div>

        {/* Authenticated User & Role Pill */}
        {authUser && (
          <div className="flex items-center gap-2">
            <div className="flex items-center gap-2 rounded-full border border-slate-700/70 bg-[#111827]/80 pl-1.5 pr-2.5 py-1">
              <div className="flex h-7 w-7 items-center justify-center rounded-full bg-gradient-to-br from-violet-500 to-sky-500 text-xs font-bold text-white uppercase">
                {authUser.display_name.slice(0, 1) || "A"}
              </div>
              <span className="hidden md:inline max-w-[110px] truncate text-xs font-medium text-slate-200">
                {authUser.display_name}
              </span>
              <span className="rounded bg-violet-500/25 px-1.5 py-0.5 text-[10px] font-bold uppercase text-violet-200">
                {authUser.role}
              </span>
            </div>
            <button
              type="button"
              onClick={() => void logout()}
              aria-label="Sign out"
              title="Sign out of AgentOS"
              className="inline-flex h-9 w-9 items-center justify-center rounded-xl border border-slate-800 bg-[#111827]/80 text-slate-300 hover:text-rose-300 hover:border-rose-500/40 transition-colors"
            >
              <LogOut className="h-4 w-4" />
            </button>
          </div>
        )}
      </div>
    </header>
  );
};
