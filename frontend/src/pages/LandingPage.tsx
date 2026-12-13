import React from "react";
import { Link } from "react-router-dom";
import { motion } from "framer-motion";
import {
  ArrowRight,
  Bot,
  Cpu,
  Database,
  FileSpreadsheet,
  GitBranch,
  Layers,
  Lock,
  Radio,
  ShieldCheck,
  Sparkles,
  Wifi,
  WifiOff,
} from "lucide-react";
import { AgentOSLogo } from "../components/common/AgentOSLogo";
import { NeuralBackground } from "../components/common/NeuralBackground";
import { RobotMascot3D } from "../components/common/RobotMascot3D";
import { AgentCard } from "../components/agents/AgentCard";
import { AGENT_DEFINITIONS } from "../data/agents";
import { useAgentOS } from "../context/AgentOSContext";

const TECH_STACK = [
  { group: "Frontend UI", items: ["React 18 + Vite", "TypeScript", "Tailwind CSS", "Framer Motion", "React Flow", "Recharts & R3F"] },
  { group: "Backend & AI", items: ["Python 3.13 + FastAPI", "LangGraph", "Google Gemini API", "Pydantic v2", "SQLAlchemy + SQLite"] },
  { group: "Data & Reports", items: ["Pandas Analytics", "ReportLab PDF", "OpenPyXL Excel", "Server-Sent Events", "Model Context Protocol"] },
  { group: "Safety & Ops", items: ["JWT / OIDC & RBAC", "Human-in-the-Loop", "Tool Allowlists", "Redis Rate Limiting", "Explicit Demo Mode"] },
];

const WORKFLOW_STEPS = [
  { step: "01", title: "Natural-Language Input", desc: "Submit research, CSV analysis, or report tasks with optional datasets." },
  { step: "02", title: "Planner Decomposition", desc: "Planner Agent builds a structured DAG and routes only necessary agents." },
  { step: "03", title: "Research & Pandas Analysis", desc: "Gather verified citations or compute dataset trends and chart metrics." },
  { step: "04", title: "Human-Approved Execution", desc: "Executor generates PDF/Excel artifacts under allowlisted tool policies." },
  { step: "05", title: "Verifier Quality Gate", desc: "Verifier audits outputs, validates math/sources, and triggers bounded retries." },
];

export const LandingPage: React.FC = () => {
  const { health } = useAgentOS();
  const apiOnline = health.status === "ok";

  return (
    <div className="relative min-h-screen bg-[#080B16] text-[#F8FAFC] overflow-x-hidden">
      <NeuralBackground />

      {/* Sticky Navigation */}
      <motion.header
        initial={{ y: -16, opacity: 0 }}
        animate={{ y: 0, opacity: 1 }}
        transition={{ duration: 0.35 }}
        className="sticky top-0 z-40 border-b border-slate-800/70 bg-[#080B16]/80 backdrop-blur-xl"
      >
        <div className="mx-auto flex max-w-7xl items-center justify-between px-4 sm:px-6 py-3.5">
          <Link to="/" className="focus:outline-none">
            <AgentOSLogo />
          </Link>

          <nav className="hidden md:flex items-center gap-7 text-sm font-medium text-slate-300">
            <a href="#capabilities" className="hover:text-white transition-colors">
              Agents
            </a>
            <a href="#how-it-works" className="hover:text-white transition-colors">
              How It Works
            </a>
            <a href="#tech-stack" className="hover:text-white transition-colors">
              Tech Stack
            </a>
            <Link to="/workflow" className="hover:text-white transition-colors">
              Live Graph
            </Link>
          </nav>

          <div className="flex items-center gap-3">
            <span
              className={`hidden sm:inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-medium ${
                apiOnline
                  ? "border-emerald-500/35 bg-emerald-500/10 text-emerald-300"
                  : "border-slate-700 bg-slate-900/70 text-slate-400"
              }`}
            >
              {apiOnline ? <Wifi className="h-3.5 w-3.5" /> : <WifiOff className="h-3.5 w-3.5" />}
              {apiOnline ? `API: ${health.mode === "demo" ? "Demo" : "Live"}` : "API Offline"}
            </span>

            <Link
              to="/dashboard"
              className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-[#7C3AED] to-[#38BDF8] px-4 py-2 text-sm font-semibold text-white shadow-[0_0_24px_rgba(139,92,246,0.45)] hover:brightness-110 transition-all"
            >
              Launch Dashboard
              <ArrowRight className="h-4 w-4" />
            </Link>
          </div>
        </div>
      </motion.header>

      <main className="relative z-10">
        {/* Hero Section */}
        <section className="mx-auto max-w-7xl px-4 sm:px-6 pt-14 pb-20 lg:pt-20 lg:pb-24">
          <div className="grid grid-cols-1 lg:grid-cols-12 items-center gap-10">
            <motion.div
              initial={{ opacity: 0, y: 16 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.45 }}
              className="lg:col-span-7 space-y-6"
            >
              <div className="inline-flex items-center gap-2 rounded-full border border-violet-500/35 bg-violet-500/10 px-3.5 py-1.5 text-xs font-medium text-violet-200 shadow-[0_0_20px_rgba(139,92,246,0.18)]">
                <Sparkles className="h-3.5 w-3.5 text-cyan-400" />
                Autonomous Multi-Agent AI Orchestration Platform
              </div>

              <h1 className="text-4xl sm:text-5xl lg:text-6xl font-extrabold tracking-tight leading-[1.06]">
                Meet <span className="text-gradient-brand">AgentOS</span>
                <span className="block text-slate-100 mt-1.5">
                  Your Autonomous AI Workforce
                </span>
              </h1>

              <p className="max-w-2xl text-base sm:text-lg text-slate-300 leading-relaxed">
                Turn natural-language objectives and raw datasets into verified, downloadable
                reports. AgentOS coordinates five specialized LangGraph agents with real-time
                telemetry, tool allowlists, and human-in-the-loop governance.
              </p>

              <div className="flex flex-wrap items-center gap-4 pt-1">
                <Link
                  to="/dashboard"
                  className="inline-flex items-center gap-2.5 rounded-xl bg-gradient-to-r from-[#8B5CF6] to-[#6366F1] px-6 py-3.5 text-sm font-semibold text-white shadow-[0_0_32px_rgba(139,92,246,0.48)] hover:brightness-110 transition-all"
                >
                  <Bot className="h-4 w-4" />
                  Open Mission Control
                  <ArrowRight className="h-4 w-4" />
                </Link>
                <Link
                  to="/workflow"
                  className="inline-flex items-center gap-2 rounded-xl border border-slate-700/80 bg-[#111827]/80 px-5 py-3.5 text-sm font-semibold text-slate-200 hover:border-violet-500/50 hover:text-white transition-colors"
                >
                  <GitBranch className="h-4 w-4 text-cyan-400" />
                  Inspect Agent Graph
                </Link>
              </div>

              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 pt-4">
                {[
                  { icon: Cpu, label: "5 Specialized Agents", tint: "text-violet-400" },
                  { icon: Radio, label: "Real-Time SSE Logs", tint: "text-cyan-400" },
                  { icon: FileSpreadsheet, label: "PDF & Excel Exports", tint: "text-amber-400" },
                  { icon: ShieldCheck, label: "Human-in-the-Loop", tint: "text-emerald-400" },
                ].map((badge) => (
                  <motion.div
                    key={badge.label}
                    whileHover={{ y: -3 }}
                    className="glass-panel flex items-center gap-2 rounded-xl px-3 py-2.5 text-xs font-medium text-slate-200"
                  >
                    <badge.icon className={`h-4 w-4 shrink-0 ${badge.tint}`} />
                    <span>{badge.label}</span>
                  </motion.div>
                ))}
              </div>
            </motion.div>

            {/* Hero 3D Mascot */}
            <motion.div
              initial={{ opacity: 0, scale: 0.96 }}
              animate={{ opacity: 1, scale: 1 }}
              transition={{ duration: 0.5, delay: 0.1 }}
              className="lg:col-span-5"
            >
              <div className="animated-border-wrap">
                <div className="relative rounded-2xl bg-[#0C1225]/95 p-6 sm:p-8 flex flex-col items-center text-center overflow-hidden">
                  <div className="pointer-events-none absolute -top-16 right-8 h-40 w-40 rounded-full bg-cyan-500/15 blur-3xl" />
                  <RobotMascot3D size="lg" active />
                  <div className="mt-4 space-y-2 relative z-10">
                    <span className="inline-flex items-center gap-1.5 rounded-full border border-cyan-500/35 bg-cyan-500/10 px-3 py-1 text-[11px] font-medium text-cyan-300">
                      <Layers className="h-3.5 w-3.5" />
                      Plan · Research · Analyze · Execute · Verify
                    </span>
                    <h2 className="text-lg font-semibold text-white">
                      Coordinated Multi-Agent Execution
                    </h2>
                    <p className="text-xs text-slate-400 max-w-sm leading-relaxed">
                      Conditional routing skips unnecessary steps, enforces bounded retries, and
                      keeps sensitive actions under operator approval.
                    </p>
                  </div>
                </div>
              </div>
            </motion.div>
          </div>
        </section>

        {/* Project Introduction & Multi-Agent Capabilities */}
        <section id="capabilities" className="mx-auto max-w-7xl px-4 sm:px-6 py-16 border-t border-slate-800/60">
          <div className="max-w-2xl mb-10">
            <p className="text-xs font-semibold uppercase tracking-[0.16em] text-violet-400">
              Multi-Agent Architecture
            </p>
            <h2 className="mt-2 text-2xl sm:text-3xl font-bold text-white">
              Five Specialized Agents Working in Concert
            </h2>
            <p className="mt-3 text-sm text-slate-400 leading-relaxed">
              Unlike single-prompt chatbots, AgentOS separates planning, information retrieval,
              quantitative analysis, artifact execution, and quality verification into distinct
              stateful nodes.
            </p>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
            {AGENT_DEFINITIONS.map((agent) => (
              <AgentCard
                key={agent.id}
                agent={agent}
                status="idle"
                statusMessage={agent.capabilities[0]}
              />
            ))}
            <motion.div
              whileHover={{ y: -4 }}
              className="glass-panel-purple rounded-xl p-5 flex flex-col justify-between"
            >
              <div>
                <div className="mb-3 flex h-11 w-11 items-center justify-center rounded-xl bg-violet-500/20 border border-violet-400/30">
                  <Lock className="h-5 w-5 text-violet-300" />
                </div>
                <h3 className="text-sm font-semibold text-white">Security-First Execution</h3>
                <p className="mt-2 text-xs text-slate-300 leading-relaxed">
                  Zero arbitrary shell execution, strict file-type/size guards, allowlisted tools,
                  and backend-isolated API keys.
                </p>
              </div>
              <Link
                to="/agents"
                className="mt-4 inline-flex items-center gap-1.5 text-xs font-semibold text-cyan-300 hover:text-cyan-200"
              >
                Inspect Agent Registry <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            </motion.div>
          </div>
        </section>

        {/* How AgentOS Works */}
        <section id="how-it-works" className="mx-auto max-w-7xl px-4 sm:px-6 py-16 border-t border-slate-800/60">
          <div className="max-w-2xl mb-10">
            <p className="text-xs font-semibold uppercase tracking-[0.16em] text-cyan-400">
              Workflow Lifecycle
            </p>
            <h2 className="mt-2 text-2xl sm:text-3xl font-bold text-white">
              How AgentOS Automates Complex Tasks
            </h2>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-4">
            {WORKFLOW_STEPS.map((item) => (
              <motion.div
                key={item.step}
                whileHover={{ y: -3 }}
                className="glass-panel rounded-2xl p-5 flex flex-col justify-between"
              >
                <div>
                  <span className="font-mono text-xs font-bold text-violet-400">STEP {item.step}</span>
                  <h3 className="mt-2 text-sm font-semibold text-white">{item.title}</h3>
                  <p className="mt-2 text-xs text-slate-400 leading-relaxed">{item.desc}</p>
                </div>
              </motion.div>
            ))}
          </div>
        </section>

        {/* Technology Stack */}
        <section id="tech-stack" className="mx-auto max-w-7xl px-4 sm:px-6 py-16 border-t border-slate-800/60">
          <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4 mb-10">
            <div>
              <p className="text-xs font-semibold uppercase tracking-[0.16em] text-emerald-400">
                Production Engineering Stack
              </p>
              <h2 className="mt-2 text-2xl sm:text-3xl font-bold text-white">
                Built With Modern Full-Stack & Agentic Tools
              </h2>
            </div>
            <Link
              to="/dashboard"
              className="inline-flex items-center gap-2 rounded-xl border border-violet-500/40 bg-violet-500/15 px-4 py-2.5 text-xs font-semibold text-violet-200 hover:bg-violet-500/25 transition-colors"
            >
              Launch Mission Control <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-5">
            {TECH_STACK.map((group) => (
              <motion.div key={group.group} whileHover={{ y: -3 }} className="glass-panel rounded-2xl p-5">
                <div className="flex items-center gap-2 mb-3">
                  <Database className="h-4 w-4 text-cyan-400" />
                  <h3 className="text-sm font-semibold text-white">{group.group}</h3>
                </div>
                <ul className="space-y-2 text-xs text-slate-300">
                  {group.items.map((tech) => (
                    <li key={tech} className="flex items-center gap-2">
                      <span className="h-1.5 w-1.5 rounded-full bg-violet-400" />
                      {tech}
                    </li>
                  ))}
                </ul>
              </motion.div>
            ))}
          </div>
        </section>
      </main>

      {/* Footer */}
      <footer className="relative z-10 border-t border-slate-800/80 bg-[#060913]/90 py-8">
        <div className="mx-auto flex max-w-7xl flex-col sm:flex-row items-center justify-between gap-4 px-4 sm:px-6 text-xs text-slate-400">
          <div className="flex items-center gap-3">
            <AgentOSLogo compact showSubtitle={false} />
            <span>
              <strong className="text-slate-200">AgentOS</strong> — Engineered by Madhaiyan
            </span>
          </div>
          <div className="flex items-center gap-5">
            <Link to="/dashboard" className="hover:text-white transition-colors">
              Dashboard
            </Link>
            <Link to="/workflow" className="hover:text-white transition-colors">
              Workflow
            </Link>
            <Link to="/settings" className="hover:text-white transition-colors">
              Settings
            </Link>
          </div>
        </div>
      </footer>
    </div>
  );
};
