"""Authoritative metadata for AgentOS's five specialized agents."""

from typing import List

from models.schemas import AgentDefinitionOut

AGENT_CATALOG: List[dict] = [
    {
        "id": "planner",
        "name": "Planner Agent",
        "short_name": "Planner",
        "role": "Understanding & Planning",
        "description": (
            "Interprets natural-language objectives, decomposes work into ordered milestones, "
            "and selects required specialized agents."
        ),
        "capabilities": [
            "Intent classification",
            "DAG step decomposition",
            "Conditional agent routing",
        ],
        "allowed_tools": ["task_classifier", "execution_planner"],
        "accent_color": "#8B5CF6",
    },
    {
        "id": "research",
        "name": "Research Agent",
        "short_name": "Research",
        "role": "Information Gathering",
        "description": (
            "Queries external search providers, validates source credibility, "
            "and compiles structured cited findings."
        ),
        "capabilities": [
            "Multi-query web search",
            "Source extraction & citation",
            "Untrusted content sanitization",
        ],
        "allowed_tools": ["web_search", "source_extractor"],
        "accent_color": "#06B6D4",
    },
    {
        "id": "analysis",
        "name": "Analysis Agent",
        "short_name": "Analysis",
        "role": "Data Processing & Insights",
        "description": (
            "Processes uploaded CSV datasets with Pandas, computes descriptive statistics, "
            "and synthesizes trends."
        ),
        "capabilities": [
            "CSV profiling & statistics",
            "Trend & anomaly detection",
            "Chart series generation",
        ],
        "allowed_tools": ["pandas_profiler", "statistical_analyzer"],
        "accent_color": "#3B82F6",
    },
    {
        "id": "executor",
        "name": "Executor Agent",
        "short_name": "Executor",
        "role": "Task Execution & Output",
        "description": (
            "Runs allowlisted tools under human-in-the-loop checkpoints and produces "
            "structured PDF & Excel artifacts."
        ),
        "capabilities": [
            "Allowlisted tool execution",
            "ReportLab PDF rendering",
            "OpenPyXL spreadsheet export",
        ],
        "allowed_tools": ["pdf_builder", "xlsx_builder", "mcp_connector"],
        "accent_color": "#F59E0B",
    },
    {
        "id": "verifier",
        "name": "Verifier Agent",
        "short_name": "Verifier",
        "role": "Quality Check & Validation",
        "description": (
            "Audits final outputs against user constraints, checks calculations and citations, "
            "and triggers bounded retries."
        ),
        "capabilities": [
            "Requirement coverage audit",
            "Citation & metric verification",
            "Bounded retry orchestration",
        ],
        "allowed_tools": ["fact_checker", "schema_validator"],
        "accent_color": "#10B981",
    },
]


def list_agent_definitions(*, live_ai_enabled: bool = False) -> List[AgentDefinitionOut]:
    """Return agent definitions accurately reflecting current implementation stage."""
    status_label = "live_langgraph" if live_ai_enabled else "demo_simulation"
    return [
        AgentDefinitionOut(
            **item,
            implementation_status=status_label,
            live_ai_enabled=live_ai_enabled,
        )
        for item in AGENT_CATALOG
    ]
