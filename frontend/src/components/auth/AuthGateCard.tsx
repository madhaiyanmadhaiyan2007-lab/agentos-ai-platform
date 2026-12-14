import React, { useEffect, useState } from "react";
import { AlertCircle, KeyRound, Lock, ShieldCheck, UserPlus } from "lucide-react";
import { AgentOSLogo } from "../common/AgentOSLogo";
import { useAgentOS } from "../../context/AgentOSContext";

export const AuthGateCard: React.FC = () => {
  const { authStatus, login, register, loginWithOidc } = useAgentOS();
  const needsBootstrap = authStatus ? !authStatus.has_users : false;
  const allowSignup = authStatus ? authStatus.allow_self_registration || needsBootstrap : true;
  const oidcEnabled = Boolean(authStatus?.oidc_enabled);

  const [mode, setMode] = useState<"login" | "register" | "oidc">(
    needsBootstrap ? "register" : "login"
  );
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [oidcToken, setOidcToken] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (needsBootstrap) {
      setMode("register");
    }
  }, [needsBootstrap]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      if (mode === "login") {
        const res = await login(email, password);
        if (!res.ok) setError(res.error ?? "Invalid credentials.");
      } else if (mode === "register") {
        if (password.length < 8) {
          setError("Password must be at least 8 characters long.");
          return;
        }
        const res = await register({
          email,
          password,
          display_name: displayName.trim() || email.split("@")[0] || "Operator",
        });
        if (!res.ok) setError(res.error ?? "Unable to register account.");
      } else {
        const res = await loginWithOidc(oidcToken.trim());
        if (!res.ok) setError(res.error ?? "OIDC token verification failed.");
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen bg-[#080B16] text-[#F8FAFC] flex items-center justify-center p-4">
      <div className="w-full max-w-md rounded-2xl border border-violet-500/30 bg-[#0F1629]/95 p-6 sm:p-7 shadow-[0_24px_80px_-20px_rgba(124,58,237,0.45)] backdrop-blur-xl space-y-5">
        <div className="flex items-center justify-between gap-3">
          <AgentOSLogo />
          <span className="inline-flex items-center gap-1 rounded-full border border-emerald-500/35 bg-emerald-500/10 px-2.5 py-1 text-[11px] font-semibold text-emerald-300">
            <ShieldCheck className="h-3.5 w-3.5" />
            JWT / OIDC Protected
          </span>
        </div>

        <div>
          <h1 className="text-xl font-bold text-white">
            {needsBootstrap
              ? "Initialize Workspace Administrator"
              : mode === "register"
                ? "Create Operator Account"
                : mode === "oidc"
                  ? "Sign In with OIDC SSO"
                  : "Sign In to AgentOS"}
          </h1>
          <p className="mt-1 text-xs text-slate-400 leading-relaxed">
            {needsBootstrap
              ? "No user accounts exist yet. Create the initial Administrator account to unlock multi-agent orchestration and RBAC governance."
              : "Authenticate to access tasks, live workflows, MCP tools, approvals, and generated reports."}
          </p>
        </div>

        {!needsBootstrap && authStatus?.demo_viewer_enabled && authStatus.demo_viewer_email && (
          <div className="rounded-xl border border-cyan-500/30 bg-cyan-500/10 p-3 text-xs text-cyan-100 leading-relaxed">
            <span className="font-semibold text-cyan-300">Restricted Portfolio Demo:</span> Use read-only viewer{" "}
            <code className="rounded bg-slate-900/80 px-1.5 py-0.5 font-mono text-[11px] text-cyan-200">
              {authStatus.demo_viewer_email}
            </code>{" "}
            with the portfolio demo password. Public self-registration and writes are disabled.
          </div>
        )}

        {!needsBootstrap && (allowSignup || oidcEnabled) && (
          <div className="flex gap-1.5 rounded-xl border border-slate-800 bg-[#080B16]/80 p-1 text-xs">
            <button
              type="button"
              onClick={() => {
                setMode("login");
                setError(null);
              }}
              className={`flex-1 rounded-lg py-1.5 font-semibold transition-colors ${
                mode === "login"
                  ? "bg-violet-600 text-white"
                  : "text-slate-400 hover:text-white"
              }`}
            >
              Sign In
            </button>
            {allowSignup && (
              <button
                type="button"
                onClick={() => {
                  setMode("register");
                  setError(null);
                }}
                className={`flex-1 rounded-lg py-1.5 font-semibold transition-colors ${
                  mode === "register"
                    ? "bg-violet-600 text-white"
                    : "text-slate-400 hover:text-white"
                }`}
              >
                Register
              </button>
            )}
            {oidcEnabled && (
              <button
                type="button"
                onClick={() => {
                  setMode("oidc");
                  setError(null);
                }}
                className={`flex-1 rounded-lg py-1.5 font-semibold transition-colors ${
                  mode === "oidc"
                    ? "bg-violet-600 text-white"
                    : "text-slate-400 hover:text-white"
                }`}
              >
                OIDC SSO
              </button>
            )}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-3.5">
          {mode !== "oidc" ? (
            <>
              {mode === "register" && (
                <div>
                  <label htmlFor="auth-display-name" className="block text-xs font-medium text-slate-300 mb-1">
                    Full Name
                  </label>
                  <input
                    id="auth-display-name"
                    name="display_name"
                    type="text"
                    required
                    value={displayName}
                    onChange={(e) => setDisplayName(e.target.value)}
                    placeholder="Alex Rivera"
                    className="w-full rounded-xl border border-slate-700/80 bg-[#080B16] px-3.5 py-2.5 text-sm text-white placeholder:text-slate-500 focus:border-violet-500 focus:outline-none"
                  />
                </div>
              )}

              <div>
                <label htmlFor="auth-email" className="block text-xs font-medium text-slate-300 mb-1">
                  Work Email
                </label>
                <input
                  id="auth-email"
                  name="email"
                  type="email"
                  autoComplete="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="operator@agentos.local"
                  className="w-full rounded-xl border border-slate-700/80 bg-[#080B16] px-3.5 py-2.5 text-sm text-white placeholder:text-slate-500 focus:border-violet-500 focus:outline-none"
                />
              </div>

              <div>
                <label htmlFor="auth-password" className="block text-xs font-medium text-slate-300 mb-1">
                  Password
                </label>
                <input
                  id="auth-password"
                  name="password"
                  type="password"
                  autoComplete={mode === "register" ? "new-password" : "current-password"}
                  required
                  minLength={8}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Minimum 8 characters"
                  className="w-full rounded-xl border border-slate-700/80 bg-[#080B16] px-3.5 py-2.5 text-sm text-white placeholder:text-slate-500 focus:border-violet-500 focus:outline-none"
                />
              </div>
            </>
          ) : (
            <div>
              <label htmlFor="auth-oidc-token" className="block text-xs font-medium text-slate-300 mb-1">
                OIDC ID / Access Token ({authStatus?.oidc_issuer || "Configured IdP"})
              </label>
              <textarea
                id="auth-oidc-token"
                name="id_token"
                rows={4}
                required
                value={oidcToken}
                onChange={(e) => setOidcToken(e.target.value)}
                placeholder="Paste verified OIDC JWT from your Identity Provider..."
                className="w-full rounded-xl border border-slate-700/80 bg-[#080B16] p-3 text-xs font-mono text-white placeholder:text-slate-500 focus:border-violet-500 focus:outline-none"
              />
            </div>
          )}

          {error && (
            <div
              role="alert"
              className="flex items-start gap-2 rounded-xl border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-200"
            >
              <AlertCircle className="h-4 w-4 shrink-0 text-rose-400 mt-0.5" />
              <span>{error}</span>
            </div>
          )}

          <button
            type="submit"
            disabled={submitting}
            className="w-full inline-flex items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-[#8B5CF6] to-[#6366F1] px-4 py-2.5 text-sm font-semibold text-white shadow-[0_10px_28px_-8px_rgba(139,92,246,0.65)] hover:brightness-110 disabled:opacity-60 transition-all"
          >
            {mode === "register" ? (
              <UserPlus className="h-4 w-4" />
            ) : mode === "oidc" ? (
              <KeyRound className="h-4 w-4" />
            ) : (
              <Lock className="h-4 w-4" />
            )}
            <span>
              {submitting
                ? "Authenticating..."
                : needsBootstrap
                  ? "Create Admin & Enter Workspace"
                  : mode === "register"
                    ? "Create Account & Sign In"
                    : mode === "oidc"
                      ? "Verify OIDC Token"
                      : "Sign In"}
            </span>
          </button>
        </form>
      </div>
    </div>
  );
};
