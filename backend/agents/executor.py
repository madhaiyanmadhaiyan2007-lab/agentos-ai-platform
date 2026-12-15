"""Executor Agent: generates structured deliverables and PDF / Excel artifacts via allowlisted tools."""

import json
from typing import Any, Dict, List, Tuple

from services.gemini_client import TokenUsage, gemini_service
from services.security import wrap_untrusted_text
from tools import tool_registry
from tools.registry import ToolExecutionError, domain_event_var
from workflows.state import AgentState, ExecutorOutput, ReportSection


def _merge_section_code_examples(section: ReportSection) -> None:
    """Fold structured code_examples (array of indented lines) into clean fenced Markdown."""
    if not section.code_examples:
        return
    parts: List[str] = [section.content.rstrip()]
    for ex in section.code_examples:
        raw_lines = [str(line).rstrip("\r\n") for line in (ex.code_lines or [])]
        while raw_lines and not raw_lines[0].strip():
            raw_lines.pop(0)
        while raw_lines and not raw_lines[-1].strip():
            raw_lines.pop()
        if not raw_lines:
            continue
        code_body = "\n".join(raw_lines)
        first_sig = next((ln.strip() for ln in raw_lines if len(ln.strip()) >= 12), "")
        if first_sig and f"```{ex.language}".lower() in section.content.lower() and first_sig in section.content:
            continue
        caption_line = f"\n\n**{ex.caption.strip()}**\n" if (ex.caption or "").strip() else "\n\n"
        lang = (ex.language or "").strip() or "text"
        parts.append(f"{caption_line}```{lang}\n{code_body}\n```")
    section.content = "".join(parts).strip()
    section.code_examples = []


SYSTEM_INSTRUCTION = """You are the Executor Agent inside AgentOS.
Rules:
- Synthesize a comprehensive, authoritative, well-structured deliverable fulfilling the user's objective.
- Produce a clear title, thorough executive summary, 3-6 rich structured sections, and actionable recommendations/conclusions.
- Formatting rules for each section's `content`:
  * Always place real newline characters (`\\n`) before every subheading (`### Subheading`) and before every bullet item (`- Item`). Never put `###` headings or `- ` bullet items inline inside a paragraph sentence.
  * Separate paragraphs, subheadings, bullet lists, and code blocks cleanly with blank lines (`\\n\\n`).
- Code formatting rules whenever the topic involves programming, algorithms, data structures, SQL, or configuration:
  * Prefer populating `code_examples` on each relevant `ReportSection` (`language`, `caption`, and `code_lines` where EACH element in `code_lines` is ONE individual source line preserving exact 4-space leading indentation).
  * Whenever fenced Markdown code blocks (```java ... ```) appear inside `content`, ALWAYS emit real `\\n` line breaks after imports, `{`, `}`, `;`, and every statement with 4-space indentation—never flatten multi-statement code onto one line.
- When <computed_dataset_metrics> are present, quote ONLY the exact numbers computed by Pandas.
- When <verified_sources> are present, reference only those real URLs.
- Never claim to have run shell commands or external side effects.
- If revision_instructions are provided by the Verifier Agent, address every point directly."""


async def run_executor_agent(state: AgentState) -> Tuple[ExecutorOutput, TokenUsage, str, List[Dict[str, Any]]]:
    """Execute Executor Agent via Gemini and invoke PDF / Excel report tools when selected."""
    plan_steps = "\n".join(f"- {s}" for s in state.get("plan_steps", []))
    research_block = (
        json.dumps(state["research_findings"], ensure_ascii=False)
        if state.get("research_findings")
        else "Not requested by Planner."
    )
    analysis_block = (
        json.dumps(state["analysis_insights"], ensure_ascii=False)
        if state.get("analysis_insights")
        else "Not requested by Planner."
    )

    metrics_block = ""
    if state.get("analysis_results"):
        ar = state["analysis_results"]
        metrics_block = (
            "\n<computed_dataset_metrics>\n"
            + json.dumps(
                {
                    "row_count": ar.get("row_count"),
                    "column_count": ar.get("column_count"),
                    "business_metrics": ar.get("business_metrics"),
                    "numeric_summaries": ar.get("numeric_summaries"),
                    "grouped_aggregations": ar.get("grouped_aggregations"),
                },
                ensure_ascii=False,
            )
            + "\n</computed_dataset_metrics>"
        )

    sources = state.get("research_sources") or []
    sources_block = (
        "\n<verified_sources>\n" + json.dumps(sources[:8], ensure_ascii=False) + "\n</verified_sources>"
        if sources
        else ""
    )

    revision_block = ""
    if state.get("verification_result") and not state["verification_result"].get("passed", True):
        revision_block = (
            "\n\nREVISION REQUESTED BY VERIFIER:\n"
            f"Issues: {json.dumps(state['verification_result'].get('issues', []))}\n"
            f"Instructions: {state['verification_result'].get('revision_instructions', '')}"
        )

    prompt = (
        f"Category: {state.get('classified_category', state.get('requested_category'))}\n"
        f"{wrap_untrusted_text('untrusted_input', state['instruction'], max_len=4000)}\n\n"
        f"Plan:\n{plan_steps}\n\n"
        f"Research output:\n{research_block}\n\n"
        f"Analysis output:\n{analysis_block}"
        f"{metrics_block}"
        f"{sources_block}"
        f"{revision_block}\n\n"
        "Generate a thorough, authoritative structured deliverable with clean Markdown newlines, bullets, subheadings, and properly indented multi-line code_examples where relevant."
    )

    output, usage, model = await gemini_service.generate_structured(
        system_instruction=SYSTEM_INSTRUCTION,
        user_prompt=prompt,
        schema_cls=ExecutorOutput,
        temperature=0.2,
        max_output_tokens=3200,
    )
    for sec in output.sections:
        _merge_section_code_examples(sec)

    selected_tools = state.get("selected_tools") or []
    generated_artifacts: List[Dict[str, Any]] = []
    hook = domain_event_var.get()
    sections_list = [s.model_dump() for s in output.sections]
    category = state.get("classified_category") or state.get("requested_category") or "Research"

    if "pdf_report_generator" in selected_tools:
        try:
            pdf_out, _meta = await tool_registry.invoke(
                "pdf_report_generator",
                {
                    "task_id": state["task_id"],
                    "title": output.title,
                    "objective": state["instruction"],
                    "category": category,
                    "summary": output.summary,
                    "sections": sections_list,
                    "recommendations": output.recommendations,
                    "sources": sources,
                    "analysis_data": state.get("analysis_results"),
                    "charts": state.get("charts_metadata") or [],
                    "verification_status": "Pending Verification",
                    "verification_notes": ["Report generated prior to final Verifier audit."],
                    "model_name": model,
                },
            )
            if pdf_out.ok:
                art = {
                    "id": pdf_out.report_id,
                    "format": "PDF",
                    "file_name": pdf_out.file_name,
                    "size_bytes": pdf_out.size_bytes,
                    "title": output.title,
                }
                generated_artifacts.append(art)
                if hook is not None:
                    await hook("report_generated", art)
        except ToolExecutionError:
            pass

    if "excel_report_generator" in selected_tools:
        try:
            xlsx_out, _meta = await tool_registry.invoke(
                "excel_report_generator",
                {
                    "task_id": state["task_id"],
                    "title": output.title,
                    "objective": state["instruction"],
                    "category": category,
                    "summary": output.summary,
                    "recommendations": output.recommendations,
                    "sources": sources,
                    "analysis_data": state.get("analysis_results"),
                    "stored_csv_filename": state.get("attached_stored_filename"),
                    "verification_status": "Pending Verification",
                    "model_name": model,
                },
            )
            if xlsx_out.ok:
                art = {
                    "id": xlsx_out.report_id,
                    "format": "XLSX",
                    "file_name": xlsx_out.file_name,
                    "size_bytes": xlsx_out.size_bytes,
                    "worksheets": xlsx_out.worksheets,
                    "title": f"{output.title} (Workbook)",
                }
                generated_artifacts.append(art)
                if hook is not None:
                    await hook("report_generated", art)
        except ToolExecutionError:
            pass

    return output, usage, model, generated_artifacts
