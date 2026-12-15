"""Stateful LangGraph multi-agent workflow with conditional routing, tool routing, and checkpoints."""

from typing import Any, Awaitable, Callable, Literal, Optional

from langgraph.graph import END, StateGraph

from agents.analysis import run_analysis_agent
from agents.executor import run_executor_agent
from agents.planner import run_planner_agent
from agents.research import run_research_agent
from agents.verifier import run_verifier_agent
from services.gemini_client import (
    GeminiError,
    StageBudgetPolicy,
    TokenUsage,
    model_call_budget_var,
    stage_policy_var,
)
from workflows.state import AgentState

ALL_AGENTS = ["planner", "research", "analysis", "executor", "verifier"]

ProgressHook = Callable[[str, str, dict], Awaitable[None]]


def _accumulate_usage(state: AgentState, usage: TokenUsage, model: str) -> dict:
    budget = model_call_budget_var.get()
    next_calls = state.get("model_calls", 0) + 1
    if budget is not None:
        # Synchronize mocked-node calls and attempt-level HTTP calls monotonically
        if budget.used < next_calls:
            budget.used = next_calls
        else:
            next_calls = budget.used
    return {
        "model_calls": next_calls,
        "prompt_tokens": state.get("prompt_tokens", 0) + usage.prompt_tokens,
        "candidates_tokens": state.get("candidates_tokens", 0) + usage.candidates_tokens,
        "total_tokens": state.get("total_tokens", 0) + usage.total_tokens,
        "model_name": model,
    }


def _budget_exhausted(state: AgentState) -> bool:
    budget = model_call_budget_var.get()
    used = max(state.get("model_calls", 0), budget.used if budget is not None else 0)
    return used >= state.get("max_model_calls", 12)


def _snapshot_from_state(state: AgentState, updates: dict) -> dict:
    merged = {**state, **updates}
    return {
        "task_id": merged.get("task_id"),
        "instruction": merged.get("instruction"),
        "requested_category": merged.get("requested_category"),
        "classified_category": merged.get("classified_category"),
        "complexity": merged.get("complexity"),
        "plan_steps": merged.get("plan_steps", []),
        "selected_agents": merged.get("selected_agents", []),
        "skipped_agents": merged.get("skipped_agents", []),
        "selected_tools": merged.get("selected_tools", []),
        "search_queries": merged.get("search_queries", []),
        "research_sources": merged.get("research_sources", []),
        "research_findings": merged.get("research_findings"),
        "analysis_results": merged.get("analysis_results"),
        "charts_metadata": merged.get("charts_metadata", []),
        "analysis_insights": merged.get("analysis_insights"),
        "draft_output": merged.get("draft_output"),
        "generated_artifacts": merged.get("generated_artifacts", []),
        "attached_file_name": merged.get("attached_file_name"),
        "attached_stored_filename": merged.get("attached_stored_filename"),
        "attached_file_excerpt": merged.get("attached_file_excerpt"),
        "human_approval_required": merged.get("human_approval_required", True),
        "approval_granted": merged.get("approval_granted", True),
        "revision_count": merged.get("revision_count", 0),
        "max_revisions": merged.get("max_revisions", 1),
        "model_calls": merged.get("model_calls", 0),
        "max_model_calls": merged.get("max_model_calls", 12),
        "prompt_tokens": merged.get("prompt_tokens", 0),
        "candidates_tokens": merged.get("candidates_tokens", 0),
        "total_tokens": merged.get("total_tokens", 0),
        "model_name": merged.get("model_name", ""),
    }


def build_agentos_graph(
    *,
    on_event: Optional[ProgressHook] = None,
    is_cancelled: Optional[Callable[[], bool]] = None,
    wait_for_approval: Optional[Callable[[Any], Awaitable[bool]]] = None,
    entry_point: Literal["planner", "executor", "verifier"] = "planner",
):
    """Compile a stateful LangGraph workflow wired with lifecycle hooks for DB/SSE."""

    async def _emit(event_name: str, agent_id: str, payload: dict) -> None:
        if on_event is not None:
            await on_event(event_name, agent_id, payload)

    def _check_abort(state: AgentState) -> Optional[dict]:
        if state.get("cancelled") or (is_cancelled is not None and is_cancelled()):
            return {"cancelled": True}
        if state.get("error_message"):
            return {"error_message": state["error_message"]}
        if _budget_exhausted(state):
            return {"error_message": "Model call limit reached for this task."}
        return None

    async def planner_node(state: AgentState) -> AgentState:
        abort = _check_abort(state)
        if abort:
            return abort  # type: ignore[return-value]

        await _emit("agent_start", "planner", {"message": "Analyzing objective & selecting agents/tools..."})
        tok = stage_policy_var.set(
            StageBudgetPolicy(
                stage_name="planner",
                max_stage_calls=3,
                reserve_downstream=4,
                preferred_primary_attempts=2,
            )
        )
        try:
            plan, usage, model = await run_planner_agent(state)
        except GeminiError as exc:
            await _emit("agent_failed", "planner", {"message": str(exc)})
            return {"error_message": str(exc)}
        finally:
            stage_policy_var.reset(tok)

        from tools import tool_registry

        skipped = [a for a in ALL_AGENTS if a not in plan.selected_agents]
        high_risk_tools = [
            t
            for t in plan.selected_tools
            if tool_registry.is_allowed(t)
            and (tool_registry.get(t).requires_approval or tool_registry.get(t).risk_level == "high")
        ]
        # Policy-enforced approval: external/high-risk actions ALWAYS require approval even if untrusted input tried to bypass
        needs_pause = bool(
            (state.get("human_approval_required") and plan.requires_human_approval)
            or high_risk_tools
        )
        approval_reason = plan.approval_reason
        approval_action = "executor_deliverable"
        approval_risk = "high" if high_risk_tools else ("medium" if needs_pause else "low")
        if high_risk_tools and not approval_reason:
            approval_reason = f"High-risk or policy-gated tool(s) selected: {', '.join(high_risk_tools)}"
            approval_action = high_risk_tools[0]

        updates = {
            "classified_category": plan.category,
            "complexity": plan.complexity,
            "plan_steps": plan.steps,
            "selected_agents": plan.selected_agents,
            "skipped_agents": skipped,
            "selected_tools": plan.selected_tools,
            "search_queries": plan.search_queries,
            "requires_approval_pause": needs_pause,
            "approval_reason": approval_reason,
            "approval_action": approval_action,
            "approval_risk_level": approval_risk,
            "approval_parameters": {
                "category": plan.category,
                "selected_tools": plan.selected_tools,
                "steps": plan.steps,
            },
            **_accumulate_usage(state, usage, model),
        }
        await _emit(
            "agent_done",
            "planner",
            {
                "message": (
                    f"Planned {len(plan.steps)} steps ({plan.complexity}); "
                    f"tools: {', '.join(plan.selected_tools) if plan.selected_tools else 'none'}"
                ),
                "progress": 20,
                "selected_agents": plan.selected_agents,
                "selected_tools": plan.selected_tools,
                "skipped_agents": skipped,
                "steps": plan.steps,
                "state_snapshot": _snapshot_from_state(state, updates),
            },
        )
        for tool_name in plan.selected_tools:
            await _emit("tool_selected", "planner", {"tool_name": tool_name})
        for skipped_id in skipped:
            await _emit("agent_skipped", skipped_id, {"message": "Skipped by Planner conditional routing"})
        return updates  # type: ignore[return-value]

    async def research_node(state: AgentState) -> AgentState:
        abort = _check_abort(state)
        if abort:
            return abort  # type: ignore[return-value]

        await _emit("agent_start", "research", {"message": "Executing web research & organizing sources..."})
        selected = state.get("selected_agents", [])
        downstream_reserve = 3 if "analysis" in selected else 2
        tok = stage_policy_var.set(
            StageBudgetPolicy(
                stage_name="research",
                max_stage_calls=3,
                reserve_downstream=downstream_reserve,
                preferred_primary_attempts=2,
            )
        )
        try:
            findings, usage, model, sources = await run_research_agent(state)
        except GeminiError as exc:
            await _emit("agent_failed", "research", {"message": str(exc)})
            return {"error_message": str(exc)}
        finally:
            stage_policy_var.reset(tok)

        updates = {
            "research_findings": findings.model_dump(),
            "research_sources": sources,
            **_accumulate_usage(state, usage, model),
        }
        await _emit(
            "agent_done",
            "research",
            {
                "message": f"Synthesized {len(sources)} cited sources & {len(findings.supplied_context_facts)} grounded facts",
                "progress": 42,
                "state_snapshot": _snapshot_from_state(state, updates),
            },
        )
        return updates  # type: ignore[return-value]

    async def analysis_node(state: AgentState) -> AgentState:
        abort = _check_abort(state)
        if abort:
            return abort  # type: ignore[return-value]

        await _emit("agent_start", "analysis", {"message": "Running deterministic dataset analysis & charts..."})
        tok = stage_policy_var.set(
            StageBudgetPolicy(
                stage_name="analysis",
                max_stage_calls=2,
                reserve_downstream=2,
                preferred_primary_attempts=2,
            )
        )
        try:
            insights, usage, model, analysis_results, charts_meta = await run_analysis_agent(state)
        except GeminiError as exc:
            await _emit("agent_failed", "analysis", {"message": str(exc)})
            return {"error_message": str(exc)}
        finally:
            stage_policy_var.reset(tok)

        updates = {
            "analysis_insights": insights.model_dump(),
            "analysis_results": analysis_results,
            "charts_metadata": charts_meta,
            **_accumulate_usage(state, usage, model),
        }
        await _emit(
            "agent_done",
            "analysis",
            {
                "message": f"Extracted {len(insights.key_insights)} insights & {len(charts_meta)} charts",
                "progress": 64,
                "state_snapshot": _snapshot_from_state(state, updates),
            },
        )
        return updates  # type: ignore[return-value]

    async def approval_gate_node(state: AgentState) -> AgentState:
        abort = _check_abort(state)
        if abort:
            return abort  # type: ignore[return-value]

        if state.get("requires_approval_pause") and not state.get("approval_granted"):
            reason = state.get("approval_reason") or "Sensitive or external action requires operator approval."
            if wait_for_approval is not None:
                approved = await wait_for_approval(
                    {
                        "action_name": state.get("approval_action") or "executor_deliverable",
                        "tool_name": (state.get("selected_tools") or [None])[0] if state.get("selected_tools") else None,
                        "purpose": reason,
                        "risk_level": state.get("approval_risk_level") or "medium",
                        "parameters": state.get("approval_parameters")
                        or {
                            "selected_tools": state.get("selected_tools", []),
                            "steps": state.get("plan_steps", []),
                        },
                    }
                )
                if not approved:
                    return {"cancelled": True}
                return {"approval_granted": True}
        return {"approval_granted": True}

    async def executor_node(state: AgentState) -> AgentState:
        abort = _check_abort(state)
        if abort:
            return abort  # type: ignore[return-value]

        is_revision = state.get("revision_count", 0) > 0
        await _emit(
            "agent_start",
            "executor",
            {
                "message": "Revising structured deliverable & reports..." if is_revision else "Generating structured deliverable & report files..."
            },
        )
        tok = stage_policy_var.set(
            StageBudgetPolicy(
                stage_name="executor",
                max_stage_calls=4,
                reserve_downstream=1,
                preferred_primary_attempts=2,
            )
        )
        try:
            output, usage, model, generated_artifacts = await run_executor_agent(state)
        except GeminiError as exc:
            await _emit("agent_failed", "executor", {"message": str(exc)})
            return {"error_message": str(exc)}
        finally:
            stage_policy_var.reset(tok)

        updates = {
            "draft_output": output.model_dump(),
            "generated_artifacts": generated_artifacts,
            "needs_revision": False,
            **_accumulate_usage(state, usage, model),
        }
        await _emit(
            "agent_done",
            "executor",
            {
                "message": (
                    f"Generated '{output.title}'"
                    + (f" ({len(generated_artifacts)} artifact(s))" if generated_artifacts else "")
                ),
                "progress": 84,
                "state_snapshot": _snapshot_from_state(state, updates),
            },
        )
        return updates  # type: ignore[return-value]

    async def verifier_node(state: AgentState) -> AgentState:
        abort = _check_abort(state)
        if abort:
            return abort  # type: ignore[return-value]

        await _emit("agent_start", "verifier", {"message": "Validating output, citations, metrics & artifacts..."})
        tok = stage_policy_var.set(
            StageBudgetPolicy(
                stage_name="verifier",
                max_stage_calls=3,
                reserve_downstream=0,
                preferred_primary_attempts=2,
            )
        )
        try:
            verification, usage, model = await run_verifier_agent(state)
        except GeminiError as exc:
            await _emit("agent_failed", "verifier", {"message": str(exc)})
            return {
                "error_message": str(exc),
                "current_agent": "verifier",
            }
        finally:
            stage_policy_var.reset(tok)

        budget = model_call_budget_var.get()
        current_revisions = state.get("revision_count", 0)
        max_revisions = state.get("max_revisions", 1)
        next_calls = max(state.get("model_calls", 0) + 1, budget.used if budget is not None else 0)
        max_calls = state.get("max_model_calls", 12)

        # Require at least 2 calls left (1 for revision Executor + 1 for re-Verification)
        will_revise = (
            not verification.passed
            and current_revisions < max_revisions
            and (next_calls + 2) <= max_calls
        )

        if will_revise:
            await _emit(
                "agent_revision",
                "verifier",
                {
                    "message": f"Requested bounded revision ({current_revisions + 1}/{max_revisions}): {verification.summary}",
                    "progress": 76,
                },
            )
        else:
            await _emit(
                "agent_done",
                "verifier",
                {
                    "message": f"Score {verification.completeness_score}/100: {verification.summary}",
                    "progress": 96,
                },
            )

        return {
            "verification_result": verification.model_dump(),
            "revision_count": current_revisions + 1 if will_revise else current_revisions,
            "needs_revision": will_revise,
            **_accumulate_usage(state, usage, model),
        }

    def route_after_planner(state: AgentState) -> str:
        if state.get("cancelled") or state.get("error_message"):
            return END
        selected = state.get("selected_agents", [])
        if "research" in selected:
            return "research"
        if "analysis" in selected:
            return "analysis"
        return "approval_gate"

    def route_after_research(state: AgentState) -> str:
        if state.get("cancelled") or state.get("error_message"):
            return END
        selected = state.get("selected_agents", [])
        if "analysis" in selected:
            return "analysis"
        return "approval_gate"

    def route_after_analysis(state: AgentState) -> str:
        if state.get("cancelled") or state.get("error_message"):
            return END
        return "approval_gate"

    def route_after_approval(state: AgentState) -> str:
        if state.get("cancelled") or state.get("error_message"):
            return END
        return "executor"

    def route_after_executor(state: AgentState) -> str:
        if state.get("cancelled") or state.get("error_message"):
            return END
        return "verifier"

    def route_after_verifier(state: AgentState) -> str:
        if state.get("cancelled") or state.get("error_message"):
            return END
        if state.get("needs_revision") and not _budget_exhausted(state):
            return "executor"
        return END

    graph = StateGraph(AgentState)
    graph.add_node("planner", planner_node)
    graph.add_node("research", research_node)
    graph.add_node("analysis", analysis_node)
    graph.add_node("approval_gate", approval_gate_node)
    graph.add_node("executor", executor_node)
    graph.add_node("verifier", verifier_node)

    graph.set_entry_point(entry_point)
    graph.add_conditional_edges("planner", route_after_planner)
    graph.add_conditional_edges("research", route_after_research)
    graph.add_conditional_edges("analysis", route_after_analysis)
    graph.add_conditional_edges("approval_gate", route_after_approval)
    graph.add_conditional_edges("executor", route_after_executor)
    graph.add_conditional_edges("verifier", route_after_verifier)

    return graph.compile()
