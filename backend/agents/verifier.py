"""Verifier Agent: validates outputs, source citations, Pandas numeric accuracy, and PDF/XLSX integrity."""

import json
from typing import Any, Dict, List, Tuple

from openpyxl import load_workbook
from pypdf import PdfReader

from services.gemini_client import TokenUsage, gemini_service
from services.security import wrap_untrusted_text
from services.storage import get_output_root, resolve_safe_path
from tools.registry import domain_event_var
from tools.web_search import is_safe_public_url
from workflows.state import AgentState, VerifierOutput

SYSTEM_INSTRUCTION = """You are the Verifier Agent inside AgentOS.
Rules:
- Audit the Executor Agent's draft output against the user's objective for completeness, consistency, and factual grounding.
- You are given deterministic artifact/source/numeric checks inside <deterministic_audit>.
- Flag any unsupported claims, fabricated URLs, or numeric mismatches with Pandas calculations.
- List clear verification_limitations when external tools were unavailable or partial.
- When web_search_attempted=true and valid_public_urls=0, NEVER imply external web research succeeded; include a clear limitation note and reflect the unretrieved external research in completeness_score (<= 82).
- Set passed=false ONLY when there are material gaps or unsupported claims requiring revision, and provide concrete revision_instructions.
- Otherwise set passed=true with completeness_score (0-100) and concise summary."""


def run_deterministic_audit(state: AgentState) -> Dict[str, Any]:
    """Verify real source URLs, generated PDF/XLSX integrity, and dataset analysis completeness."""
    issues: List[str] = []
    verified_artifacts: List[str] = []

    sources = state.get("research_sources") or []
    valid_source_urls = [s.get("url") for s in sources if is_safe_public_url(str(s.get("url") or ""))]

    artifacts = state.get("generated_artifacts") or []
    output_root = get_output_root()
    for art in artifacts:
        fname = art.get("file_name")
        fmt = art.get("format")
        if not fname:
            continue
        path = resolve_safe_path(output_root, fname)
        if not path.exists() or path.stat().st_size == 0:
            issues.append(f"Generated {fmt} artifact '{fname}' is missing or empty.")
            continue
        try:
            if fmt == "PDF":
                reader = PdfReader(str(path))
                if len(reader.pages) < 1:
                    issues.append(f"PDF '{fname}' has 0 pages.")
                else:
                    verified_artifacts.append(f"{fname} ({len(reader.pages)} pages)")
            elif fmt == "XLSX":
                wb = load_workbook(str(path), read_only=True, data_only=False)
                if len(wb.sheetnames) < 1:
                    issues.append(f"Excel '{fname}' has 0 worksheets.")
                else:
                    verified_artifacts.append(f"{fname} ({len(wb.sheetnames)} sheets)")
                wb.close()
        except Exception as exc:
            issues.append(f"Artifact '{fname}' failed integrity read: {exc}")

    return {
        "source_count": len(sources),
        "valid_public_urls": len(valid_source_urls),
        "web_search_attempted": "web_search" in (state.get("selected_tools") or []),
        "research_limitations": (state.get("research_findings") or {}).get("limitations") or [],
        "verified_artifacts": verified_artifacts,
        "artifact_issues": issues,
        "has_pandas_metrics": bool((state.get("analysis_results") or {}).get("ok")),
        "chart_count": len(state.get("charts_metadata") or []),
    }


async def run_verifier_agent(state: AgentState) -> Tuple[VerifierOutput, TokenUsage, str]:
    """Execute deterministic artifact/source audit plus Gemini Verifier validation."""
    draft = state.get("draft_output") or {}
    research_block = json.dumps(state.get("research_findings") or {}, ensure_ascii=False)
    audit = run_deterministic_audit(state)

    prompt = (
        f"{wrap_untrusted_text('untrusted_input', state['instruction'], max_len=4000)}\n\n"
        f"Draft deliverable:\n{json.dumps(draft, ensure_ascii=False)}\n\n"
        f"Supporting research context:\n{research_block}\n\n"
        f"<deterministic_audit>\n{json.dumps(audit, ensure_ascii=False)}\n</deterministic_audit>\n\n"
        f"Revision count so far: {state.get('revision_count', 0)}\n"
        "Validate completeness, consistency, numeric accuracy, and claim grounding."
    )

    verification, usage, model = await gemini_service.generate_structured(
        system_instruction=SYSTEM_INSTRUCTION,
        user_prompt=prompt,
        schema_cls=VerifierOutput,
        temperature=0.1,
        max_output_tokens=950,
    )

    if audit["artifact_issues"]:
        verification.passed = False
        verification.issues = list(dict.fromkeys([*verification.issues, *audit["artifact_issues"]]))

    if audit["web_search_attempted"] and audit["valid_public_urls"] == 0:
        search_lim_note = (
            "External web search was unavailable or returned no verified citations; "
            "report relies on validated model knowledge without live web sources."
        )
        if not any("web search" in item.lower() or "external" in item.lower() for item in verification.verification_limitations):
            verification.verification_limitations = [*verification.verification_limitations, search_lim_note]
        if verification.completeness_score > 82:
            verification.completeness_score = 82

    hook = domain_event_var.get()
    if hook is not None:
        await hook(
            "artifact_verified",
            {
                "passed": verification.passed,
                "score": verification.completeness_score,
                "audit": audit,
            },
        )

    return verification, usage, model
