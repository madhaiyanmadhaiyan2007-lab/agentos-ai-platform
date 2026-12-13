import React from "react";
import { NavLink, Link } from "react-router-dom";
import {
  Activity,
  BarChart2,
  BookOpen,
  Bot,
  ChevronLeft,
  ChevronRight,
  FileDown,
  GitBranch,
  History,
  Home,
  LayoutDashboard,
  PlusCircle,
  Settings,
  ShieldAlert,
  X,
} from "lucide-react";
import { AgentOSLogo } from "../common/AgentOSLogo";
import { useAgentOS } from "../../context/AgentOSContext";

export interface NavItem {
  to: string;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
}

export const WORKSPACE_NAV_ITEMS: NavItem[] = [
  { to: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { to: "/new-task", label: "New Task", icon: PlusCircle },
  { to: "/agents", label: "AI Agents & Tools", icon: Bot },
  { to: "/workflow", label: "Live Workflow", icon: GitBranch },
  { to: "/approvals", label: "Approval Center", icon: ShieldAlert },
  { to: "/history", label: "Execution History", icon: History },
  { to: "/analytics", label: "Analytics", icon: BarChart2 },
  { to: "/knowledge", label: "Knowledge Base", icon: BookOpen },
  { to: "/reports", label: "Reports & Downloads", icon: FileDown },
  { to: "/settings", label: "Settings", icon: Settings },
];

interface SidebarProps {
  collapsed: boolean;
  onToggleCollapse: () => void;
  mobileOpen: boolean;
  onCloseMobile: () => void;
}

export const Sidebar: React.FC<SidebarProps> = ({
  collapsed,
  onToggleCollapse,
  mobileOpen,
  onCloseMobile,
}) => {
  const { pendingApprovalCount } = useAgentOS();
  const content = (
    <div className="flex h-full flex-col justify-between bg-[#0B0F1E]/95 backdrop-blur-2xl border-r border-slate-800/80 px-3 py-4">
      <div>
        {/* Brand Header */}
        <div className="flex items-center justify-between gap-2 px-1.5 pb-5">
          <Link to="/" onClick={onCloseMobile} className="min-w-0 focus:outline-none">
            <AgentOSLogo compact={collapsed} />
          </Link>
          <button
            type="button"
            onClick={onToggleCollapse}
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            className="hidden lg:inline-flex h-7 w-7 items-center justify-center rounded-lg border border-slate-700/70 bg-slate-900/70 text-slate-400 hover:text-white hover:border-violet-500/50 transition-colors"
          >
            {collapsed ? <ChevronRight className="h-4 w-4" /> : <ChevronLeft className="h-4 w-4" />}
          </button>
          <button
            type="button"
            onClick={onCloseMobile}
            aria-label="Close navigation menu"
            className="lg:hidden inline-flex h-8 w-8 items-center justify-center rounded-lg border border-slate-700/70 text-slate-300"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Navigation Links */}
        <nav aria-label="Workspace navigation" className="space-y-1">
          {WORKSPACE_NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                onClick={onCloseMobile}
                title={collapsed ? item.label : undefined}
                className={({ isActive }) =>
                  `group flex items-center justify-between gap-2 rounded-xl px-3 py-2.5 text-sm font-medium transition-all ${
                    isActive
                      ? "bg-gradient-to-r from-[#7C3AED] to-[#6366F1] text-white shadow-[0_8px_24px_-6px_rgba(124,58,237,0.65)]"
                      : "text-slate-300 hover:bg-slate-800/60 hover:text-white"
                  } ${collapsed ? "justify-center px-2" : ""}`
                }
              >
                <span className="flex items-center gap-3 min-w-0">
                  <Icon className="h-4 w-4 shrink-0" />
                  {!collapsed && <span className="truncate">{item.label}</span>}
                </span>
                {item.to === "/approvals" && pendingApprovalCount > 0 && !collapsed && (
                  <span className="rounded-full bg-amber-400 px-1.5 py-0.5 text-[10px] font-bold text-slate-950">
                    {pendingApprovalCount}
                  </span>
                )}
              </NavLink>
            );
          })}
        </nav>

        <div className="mt-4 pt-4 border-t border-slate-800/80">
          <Link
            to="/"
            onClick={onCloseMobile}
            title={collapsed ? "Landing Page" : undefined}
            className={`flex items-center gap-3 rounded-xl px-3 py-2 text-xs font-medium text-slate-400 hover:bg-slate-800/50 hover:text-slate-200 transition-colors ${
              collapsed ? "justify-center px-2" : ""
            }`}
          >
            <Home className="h-4 w-4 shrink-0" />
            {!collapsed && <span>Back to Overview</span>}
          </Link>
        </div>
      </div>

      {/* Bottom Multi-Agent AI Platform Feature Card (matching reference image) */}
      {!collapsed && (
        <div className="mt-6 rounded-2xl border border-violet-500/30 bg-gradient-to-b from-[#171836]/90 to-[#0D1224]/95 p-4 text-center shadow-[0_0_24px_rgba(139,92,246,0.18)]">
          <div className="mx-auto mb-2.5 flex h-11 w-11 items-center justify-center rounded-xl bg-gradient-to-br from-violet-500/30 to-sky-500/20 border border-violet-400/40">
            <Activity className="h-5 w-5 text-violet-300" />
          </div>
          <p className="text-sm font-semibold text-white">Multi-Agent</p>
          <p className="text-xs font-medium text-violet-300">AI Platform</p>
          <p className="mt-2 text-[11px] text-slate-400 leading-relaxed">
            Plan · Research · Analyze
            <br />
            Execute · Verify
          </p>
        </div>
      )}
    </div>
  );

  return (
    <>
      {/* Desktop fixed/collapsible sidebar */}
      <aside
        className={`hidden lg:block shrink-0 transition-all duration-200 ${
          collapsed ? "w-[74px]" : "w-[244px]"
        }`}
      >
        <div className="sticky top-0 h-screen">{content}</div>
      </aside>

      {/* Mobile slide-over drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div className="fixed inset-0 bg-black/70 backdrop-blur-sm" onClick={onCloseMobile} />
          <div className="relative z-10 w-64 max-w-[82vw] h-full">{content}</div>
        </div>
      )}
    </>
  );
};
