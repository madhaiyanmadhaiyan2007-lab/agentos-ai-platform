import type { AgentDefinition, TaskCategory } from "../types/agentos";

export const AGENT_DEFINITIONS: AgentDefinition[] = [
  {
    id: "planner",
    name: "Planner Agent",
    shortName: "Planner",
    role: "Understanding & Planning",
    description:
      "Interprets natural-language objectives, decomposes work into ordered milestones, and selects specialized agents.",
    capabilities: [
      "Intent classification",
      "DAG step decomposition",
      "Conditional agent routing",
    ],
    allowedTools: ["task_classifier", "execution_planner"],
    accentColor: "#8B5CF6",
  },
  {
    id: "research",
    name: "Research Agent",
    shortName: "Research",
    role: "Information Gathering",
    description:
      "Queries external search providers, validates source credibility, and compiles structured cited findings.",
    capabilities: [
      "Multi-query web search",
      "Source extraction & citation",
      "Untrusted content sanitization",
    ],
    allowedTools: ["web_search", "source_extractor"],
    accentColor: "#06B6D4",
  },
  {
    id: "analysis",
    name: "Analysis Agent",
    shortName: "Analysis",
    role: "Data Processing & Insights",
    description:
      "Processes uploaded CSV datasets with Pandas, computes descriptive statistics, and synthesizes trends.",
    capabilities: [
      "CSV profiling & statistics",
      "Trend & anomaly detection",
      "Chart series generation",
    ],
    allowedTools: ["pandas_profiler", "statistical_analyzer"],
    accentColor: "#3B82F6",
  },
  {
    id: "executor",
    name: "Executor Agent",
    shortName: "Executor",
    role: "Task Execution & Output",
    description:
      "Runs allowlisted tools under human-in-the-loop checkpoints and produces structured PDF & Excel artifacts.",
    capabilities: [
      "Allowlisted tool execution",
      "ReportLab PDF rendering",
      "OpenPyXL spreadsheet export",
    ],
    allowedTools: ["pdf_builder", "xlsx_builder", "mcp_connector"],
    accentColor: "#F59E0B",
  },
  {
    id: "verifier",
    name: "Verifier Agent",
    shortName: "Verifier",
    role: "Quality Check & Validation",
    description:
      "Audits final outputs against user constraints, checks calculations and citations, and triggers bounded retries.",
    capabilities: [
      "Requirement coverage audit",
      "Citation & metric verification",
      "Bounded retry orchestration",
    ],
    allowedTools: ["fact_checker", "schema_validator"],
    accentColor: "#10B981",
  },
];

export interface QuickTaskSuggestion {
  id: string;
  label: string;
  prompt: string;
  category: TaskCategory;
}

export const QUICK_TASK_SUGGESTIONS: QuickTaskSuggestion[] = [
  {
    id: "research",
    label: "Research a topic & create a report",
    prompt: "Research the latest enterprise trends in multi-agent AI orchestration and synthesize an executive brief.",
    category: "Research",
  },
  {
    id: "csv",
    label: "Analyze a dataset (CSV)",
    prompt: "Analyze the uploaded CSV dataset for key distributions, anomalies, and actionable recommendations.",
    category: "Data Analysis",
  },
  {
    id: "report",
    label: "Generate an executive report",
    prompt: "Organize key quarterly AI automation milestones into a structured executive summary report.",
    category: "Report Generation",
  },
  {
    id: "plan",
    label: "Plan a project",
    prompt: "Create a phased technical rollout plan for deploying autonomous AI agents with human-in-the-loop guardrails.",
    category: "Project Planning",
  },
];

export const ALLOWED_UPLOAD_EXTENSIONS = [".csv", ".txt", ".md", ".json"];
export const MAX_UPLOAD_BYTES = 10 * 1024 * 1024;
