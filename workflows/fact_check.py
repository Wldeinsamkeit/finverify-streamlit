"""Single-text financial fact-check workflow.

This is a non-UI orchestration layer. app.py keeps its current Streamlit flow,
while tests and future interfaces can call this workflow directly.
"""

from __future__ import annotations

from core.schemas import WorkflowResult
from skills.enhanced_checks import run_enhanced_checks
from skills.extraction import run_extraction
from skills.verification import run_verification


def run_fact_check_workflow(
    text: str,
    use_ai_extraction: bool = True,
    verify_official: bool = True,
    include_enhanced_checks: bool = True,
) -> dict:
    errors: list[str] = []
    extraction = run_extraction(text, use_ai=use_ai_extraction)
    claims = extraction.get("claims", [])
    if extraction.get("error"):
        errors.append(extraction["error"])

    if not claims:
        return WorkflowResult(
            input_text=text,
            claims=[],
            extraction_source=extraction.get("source", ""),
            errors=errors or ["未能提取到可验证声明"],
        ).to_dict()

    report = None
    logic_checks = []
    trend_checks = []
    misleading_result = None

    if verify_official:
        report = run_verification(claims)
        if include_enhanced_checks:
            enhanced = run_enhanced_checks(text, claims, report.get("results", []))
            logic_checks = enhanced["logic_checks"]
            trend_checks = enhanced["trend_checks"]
            misleading_result = enhanced["misleading_result"]
    else:
        report = {
            "total": len(claims),
            "matched": 0,
            "mismatched": 0,
            "not_found": len(claims),
            "credibility_score": None,
            "results": [],
            "summary": "仅完成声明提取，未查询官方数据",
        }

    return WorkflowResult(
        input_text=text,
        claims=claims,
        report=report,
        logic_checks=logic_checks,
        trend_checks=trend_checks,
        misleading_result=misleading_result,
        extraction_source=extraction.get("source", ""),
        errors=errors,
    ).to_dict()

