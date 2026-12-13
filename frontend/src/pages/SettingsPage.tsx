import React, { useEffect, useState } from "react";
import { Cpu, Lock, RefreshCw, ShieldCheck, Sliders, Users, Wifi, WifiOff } from "lucide-react";
import { AppShell } from "../components/layout/AppShell";
import { useAgentOS } from "../context/AgentOSContext";
import { fetchTenantUsers, updateUserRole } from "../services/api";
import type { AuthUser, UserRole } from "../types/agentos";

export const SettingsPage: React.FC = () => {
  const {
    authUser,
    isAdmin,
    health,
    refreshHealth,
    mcpStatus,
    runMCPDiscovery,
    canOperate,
    humanApprovalRequired,
    setHumanApprovalRequired,
    reducedMotionOverride,
    setReducedMotionOverride,
  } = useAgentOS();
  const [checking, setChecking] = useState(false);
  const [discovering, setDiscovering] = useState(false);
  const [users, setUsers] = useState<AuthUser[]>([]);
  const [userNotice, setUserNotice] = useState<string | null>(null);

  useEffect(() => {
    if (!isAdmin) return;
    void fetchTenantUsers()
      .then((res) => setUsers(res.users))
      .catch(() => undefined);
  }, [isAdmin]);

  const handleRoleChange = async (userId: string, nextRole: UserRole) => {
    setUserNotice(null);
    try {
      const updated = await updateUserRole(userId, nextRole);
      setUsers((prev) => prev.map((u) => (u.id === updated.id ? updated : u)));
      setUserNotice(`Updated ${updated.email} role to ${updated.role.toUpperCase()}.`);
    } catch (err) {
      setUserNotice(err instanceof Error ? err.message : "Failed to update role.");
    }
  };

  const handleCheck = async () => {
    setChecking(true);
    await refreshHealth();
    setChecking(false);
  };

  const handleMcpDiscover = async () => {
    setDiscovering(true);
    await runMCPDiscovery();
    setDiscovering(false);
  };

  const online = health.status === "ok";

  return (
    <AppShell breadcrumb="SETTINGS">
      <div className="max-w-4xl space-y-6">
        <div>
          <h1 className="text-2xl sm:text-3xl font-bold text-white">Settings & Diagnostics</h1>
          <p className="mt-1 text-sm text-slate-400">
            Inspect FastAPI connectivity, safety policies, and accessibility preferences.
          </p>
        </div>

        {/* Backend Health Card */}
        <div className="glass-panel rounded-2xl p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2.5">
              {online ? (
                <Wifi className="h-5 w-5 text-emerald-400" />
              ) : (
                <WifiOff className="h-5 w-5 text-rose-400" />
              )}
              <div>
                <h2 className="text-sm font-semibold text-white">Backend Connectivity (`/api/health`)</h2>
                <p className="text-xs text-slate-400">
                  Live status retrieved through Vite proxy to FastAPI backend
                </p>
              </div>
            </div>

            <button
              type="button"
              onClick={() => void handleCheck()}
              className="inline-flex items-center gap-2 rounded-xl border border-slate-700 bg-slate-900 px-3.5 py-2 text-xs font-semibold text-slate-200 hover:border-violet-500/50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${checking ? "animate-spin" : ""}`} />
              Test Connection
            </button>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
            <div className="rounded-xl border border-slate-800 bg-[#080B16]/80 p-3">
              <span className="text-slate-400">Status</span>
              <p className={`mt-1 font-semibold ${online ? "text-emerald-300" : "text-rose-300"}`}>
                {online ? "Connected" : "Offline"}
              </p>
            </div>
            <div className="rounded-xl border border-slate-800 bg-[#080B16]/80 p-3">
              <span className="text-slate-400">Backend Mode</span>
              <p className="mt-1 font-semibold text-white uppercase">{health.mode ?? "—"}</p>
            </div>
            <div className="rounded-xl border border-slate-800 bg-[#080B16]/80 p-3">
              <span className="text-slate-400">Gemini Model</span>
              <p className="mt-1 font-mono font-semibold text-white truncate">
                {health.gemini_configured ? health.gemini_model ?? "Configured" : "Not Set (Demo)"}
              </p>
            </div>
            <div className="rounded-xl border border-slate-800 bg-[#080B16]/80 p-3">
              <span className="text-slate-400">Latency</span>
              <p className="mt-1 font-mono font-semibold text-sky-300">
                {health.latencyMs !== undefined ? `${health.latencyMs} ms` : "—"}
              </p>
            </div>
          </div>
        </div>

        {/* MCP Diagnostics Card */}
        <div className="glass-panel rounded-2xl p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2.5">
              <Cpu className={`h-5 w-5 ${mcpStatus?.connected ? "text-cyan-400" : "text-slate-400"}`} />
              <div>
                <h2 className="text-sm font-semibold text-white">Model Context Protocol (`/api/mcp/status`)</h2>
                <p className="text-xs text-slate-400">
                  {mcpStatus?.note ?? "Official Python MCP stdio server & graceful local fallback."}
                </p>
              </div>
            </div>
            <button
              type="button"
              disabled={!canOperate || discovering}
              onClick={() => void handleMcpDiscover()}
              className="inline-flex items-center gap-2 rounded-xl border border-cyan-500/40 bg-cyan-500/10 px-3.5 py-2 text-xs font-semibold text-cyan-200 hover:bg-cyan-500/20 disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${discovering ? "animate-spin" : ""}`} />
              Discover MCP Tools
            </button>
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
            <div className="rounded-xl border border-slate-800 bg-[#080B16]/80 p-3">
              <span className="text-slate-400">MCP Enabled</span>
              <p className="mt-1 font-semibold text-white">{mcpStatus?.enabled ? "Enabled" : "Disabled"}</p>
            </div>
            <div className="rounded-xl border border-slate-800 bg-[#080B16]/80 p-3">
              <span className="text-slate-400">Connection</span>
              <p className={`mt-1 font-semibold ${mcpStatus?.connected ? "text-emerald-300" : "text-amber-300"}`}>
                {mcpStatus?.connected ? "Connected" : mcpStatus?.fallback_active ? "Local Fallback" : "Standby"}
              </p>
            </div>
            <div className="rounded-xl border border-slate-800 bg-[#080B16]/80 p-3">
              <span className="text-slate-400">Discovered Tools</span>
              <p className="mt-1 font-mono font-semibold text-cyan-300">
                {mcpStatus?.discovered_tools_count ?? 0}
              </p>
            </div>
            <div className="rounded-xl border border-slate-800 bg-[#080B16]/80 p-3">
              <span className="text-slate-400">Discovery Latency</span>
              <p className="mt-1 font-mono font-semibold text-slate-200">
                {mcpStatus?.last_latency_ms !== null && mcpStatus?.last_latency_ms !== undefined
                  ? `${mcpStatus.last_latency_ms} ms`
                  : "—"}
              </p>
            </div>
          </div>
        </div>

        {/* Preferences */}
        <div className="glass-panel rounded-2xl p-5 space-y-4">
          <div className="flex items-center gap-2">
            <Sliders className="h-4 w-4 text-violet-400" />
            <h2 className="text-sm font-semibold text-white">Workflow & Accessibility</h2>
          </div>

          <label className="flex items-center justify-between gap-4 rounded-xl border border-slate-800 bg-[#080B16]/75 p-4 cursor-pointer">
            <div>
              <p className="text-sm font-medium text-white flex items-center gap-2">
                <ShieldCheck className="h-4 w-4 text-emerald-400" />
                Human-in-the-Loop Approval Gate
              </p>
              <p className="mt-0.5 text-xs text-slate-400">
                Require explicit operator confirmation before consequential external actions.
              </p>
            </div>
            <input
              type="checkbox"
              checked={humanApprovalRequired}
              onChange={(e) => setHumanApprovalRequired(e.target.checked)}
              className="h-4 w-4 rounded border-slate-600 bg-slate-900 text-violet-500"
            />
          </label>

          <label className="flex items-center justify-between gap-4 rounded-xl border border-slate-800 bg-[#080B16]/75 p-4 cursor-pointer">
            <div>
              <p className="text-sm font-medium text-white">Reduced Motion Mode</p>
              <p className="mt-0.5 text-xs text-slate-400">
                Disable background neural animation and 3D robot oscillation (also respects OS
                prefers-reduced-motion).
              </p>
            </div>
            <input
              type="checkbox"
              checked={reducedMotionOverride}
              onChange={(e) => setReducedMotionOverride(e.target.checked)}
              className="h-4 w-4 rounded border-slate-600 bg-slate-900 text-violet-500"
            />
          </label>
        </div>

        {/* Account, RBAC & Tenant Governance */}
        {authUser && (
          <div className="glass-panel rounded-2xl p-5 space-y-4">
            <div className="flex items-center justify-between gap-3">
              <div className="flex items-center gap-2">
                <Users className="h-4 w-4 text-sky-400" />
                <h2 className="text-sm font-semibold text-white">Identity, Role & Tenant Isolation</h2>
              </div>
              <span className="rounded-full border border-violet-500/40 bg-violet-500/15 px-2.5 py-0.5 text-[11px] font-bold uppercase text-violet-200">
                {authUser.role} · Tenant: {authUser.tenant_id}
              </span>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
              <div className="rounded-xl border border-slate-800 bg-[#080B16]/80 p-3">
                <span className="text-slate-400">Signed In As</span>
                <p className="mt-1 font-semibold text-white truncate">{authUser.display_name}</p>
                <p className="text-[11px] text-slate-400 truncate">{authUser.email}</p>
              </div>
              <div className="rounded-xl border border-slate-800 bg-[#080B16]/80 p-3">
                <span className="text-slate-400">Auth Provider</span>
                <p className="mt-1 font-semibold text-emerald-300 uppercase">{authUser.auth_provider} JWT</p>
              </div>
              <div className="rounded-xl border border-slate-800 bg-[#080B16]/80 p-3">
                <span className="text-slate-400">Permissions</span>
                <p className="mt-1 font-semibold text-slate-200">
                  {authUser.role === "admin"
                    ? "Full Tenant Governance"
                    : authUser.role === "operator"
                      ? "Run Tasks, Upload & Approve Own"
                      : "Read-Only Workspace Viewer"}
                </p>
              </div>
            </div>

            {isAdmin && users.length > 0 && (
              <div className="space-y-2 pt-2 border-t border-slate-800/80">
                <p className="text-xs font-semibold text-slate-300">Tenant Role Management</p>
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="text-slate-400 border-b border-slate-800">
                        <th className="py-2 pr-3">User</th>
                        <th className="py-2 pr-3">Email</th>
                        <th className="py-2 pr-3">Role</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800/60">
                      {users.map((u) => (
                        <tr key={u.id}>
                          <td className="py-2 pr-3 font-medium text-white">{u.display_name}</td>
                          <td className="py-2 pr-3 text-slate-400">{u.email}</td>
                          <td className="py-2 pr-3">
                            <select
                              aria-label={`Role for ${u.email}`}
                              value={u.role}
                              disabled={u.id === authUser.id}
                              onChange={(e) => void handleRoleChange(u.id, e.target.value as UserRole)}
                              className="rounded-lg border border-slate-700 bg-[#080B16] px-2 py-1 text-xs text-slate-200 disabled:opacity-50"
                            >
                              <option value="admin">Admin</option>
                              <option value="operator">Operator</option>
                              <option value="viewer">Viewer</option>
                            </select>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                {userNotice && <p className="text-[11px] text-cyan-300">{userNotice}</p>}
              </div>
            )}
          </div>
        )}

        {/* Security Notice */}
        <div className="glass-panel-purple rounded-2xl p-5 flex items-start gap-3">
          <Lock className="h-5 w-5 text-violet-300 shrink-0 mt-0.5" />
          <div className="text-xs text-slate-300 leading-relaxed">
            <p className="font-semibold text-white">API Key & Security Isolation</p>
            <p className="mt-1">
              API keys (`GEMINI_API_KEY`, `TAVILY_API_KEY`) are never stored or exposed in the
              React frontend. All secrets remain isolated in backend environment variables (`.env`).
            </p>
          </div>
        </div>
      </div>
    </AppShell>
  );
};
