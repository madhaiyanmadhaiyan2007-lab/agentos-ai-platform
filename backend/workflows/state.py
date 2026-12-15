"""Shared LangGraph workflow state and structured agent contracts."""

from typing import Any, Dict, List, Literal, Optional
from typing_extensions import TypedDict

from pydantic import BaseModel, Field


ToolNameLiteral = Literal[
    "web_search",
    "csv_analyzer",
    "chart_generator",
    "pdf_report_generator",
    "excel_report_generator",
]


class PlannerPlan(BaseModel):
    """Structured output contract for Planner Agent."""

    category: Literal["Research", "Data Analysis", "Report Generation", "Project Planning"]
    complexity: Literal["simple", "complex"]
    objective_summary: str = Field(..., min_length=3, max_length=600)
    steps: List[str] = Field(..., min_length=1, max_length=6)
    selected_agents: List[Literal["planner", "research", "analysis", "executor", "verifier"]]
    selected_tools: List[ToolNameLiteral] = Field(default_factory=list)
    search_queries: List[str] = Field(default_factory=list, max_length=3)
    requires_human_approval: bool = False
    approval_reason: str = ""


class ResearchOutput(BaseModel):
    """Structured output contract for Research Agent."""

    supplied_context_facts: List[str] = Field(default_factory=list)
    model_knowledge_notes: List[str] = Field(default_factory=list)
    key_themes: List[str] = Field(default_factory=list)
    limitations: str = (
        "Findings distinguish between retrieved web sources / user context and AI-generated interpretation."
    )


class AnalysisOutput(BaseModel):
    """Structured output contract for Analysis Agent."""

    patterns: List[str] = Field(default_factory=list)
    key_insights: List[str] = Field(default_factory=list)
    conclusions: List[str] = Field(default_factory=list)
    data_observations: List[str] = Field(default_factory=list)


class CodeExample(BaseModel):
    """Structured code snippet preserving explicit indentation and line breaks from LLM JSON."""

    language: str = Field(default="text", max_length=24)
    caption: str = Field(default="", max_length=160)
    code_lines: List[str] = Field(default_factory=list)


class ReportSection(BaseModel):
    heading: str = Field(..., min_length=1, max_length=140)
    content: str = Field(..., min_length=1, max_length=6000)
    code_examples: List[CodeExample] = Field(default_factory=list, exclude=True)


class ExecutorOutput(BaseModel):
    """Structured output contract for Executor Agent."""

    title: str = Field(..., min_length=3, max_length=180)
    summary: str = Field(..., min_length=10, max_length=1800)
    sections: List[ReportSection] = Field(..., min_length=1, max_length=8)
    recommendations: List[str] = Field(default_factory=list)


class VerifierOutput(BaseModel):
    """Structured output contract for Verifier Agent."""

    passed: bool
    completeness_score: int = Field(..., ge=0, le=100)
    unsupported_claims: List[str] = Field(default_factory=list)
    issues: List[str] = Field(default_factory=list)
    verification_limitations: List[str] = Field(default_factory=list)
    revision_instructions: str = ""
    summary: str = Field(..., min_length=5, max_length=500)


class AgentState(TypedDict, total=False):
    """Shared state passed across LangGraph nodes."""

    task_id: str
    instruction: str
    requested_category: str
    attached_file_name: Optional[str]
    attached_stored_filename: Optional[str]
    attached_file_excerpt: Optional[str]
    human_approval_required: bool
    approval_granted: bool
    requires_approval_pause: bool
    approval_reason: str
    approval_action: str
    approval_risk_level: str
    approval_parameters: Dict[str, Any]

    # Planning & Routing
    classified_category: str
    complexity: str
    plan_steps: List[str]
    selected_agents: List[str]
    skipped_agents: List[str]
    selected_tools: List[str]
    search_queries: List[str]

    # Tool & Agent Outputs
    research_sources: List[Dict[str, Any]]
    research_findings: Optional[Dict[str, Any]]
    analysis_results: Optional[Dict[str, Any]]
    charts_metadata: List[Dict[str, Any]]
    analysis_insights: Optional[Dict[str, Any]]
    draft_output: Optional[Dict[str, Any]]
    generated_artifacts: List[Dict[str, Any]]
    verification_result: Optional[Dict[str, Any]]

    # Control, Bounded Retries & Telemetry
    revision_count: int
    max_revisions: int
    needs_revision: bool
    model_calls: int
    max_model_calls: int
    prompt_tokens: int
    candidates_tokens: int
    total_tokens: int
    model_name: str
    cancelled: bool
    error_message: Optional[str]
    current_agent: str
