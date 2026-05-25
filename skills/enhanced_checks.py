"""Enhanced check skill group."""

from __future__ import annotations

from logic_checker import run_logic_checks
from misleading_checker import run_misleading_check
from skills.base import SkillInfo
from trend_checker import run_trend_checks


INFO = SkillInfo(
    name="enhanced_checks",
    description="运行逻辑校验、趋势异常和误导性信息识别",
    inputs=("text", "claims", "verification_results"),
    outputs=("logic_checks", "trend_checks", "misleading_result"),
)


def run_enhanced_checks(
    text: str,
    claims: list[dict],
    verification_results: list[dict],
    enable_logic: bool = True,
    enable_trend: bool = True,
    enable_misleading: bool = True,
) -> dict:
    logic_checks = run_logic_checks(claims, verification_results) if enable_logic else []
    trend_checks = run_trend_checks(claims) if enable_trend else []
    misleading_result = (
        run_misleading_check(text, claims, verification_results, logic_checks, trend_checks)
        if enable_misleading
        else None
    )
    return {
        "logic_checks": logic_checks,
        "trend_checks": trend_checks,
        "misleading_result": misleading_result,
    }

