"""Verification skill: compare extracted claims with official sources."""

from __future__ import annotations

from comparator import verify_all_claims
from skills.base import SkillInfo


INFO = SkillInfo(
    name="verification",
    description="查询官方数据并计算声明值与官方值偏差",
    inputs=("claims",),
    outputs=("report",),
)


def run_verification(claims: list[dict]) -> dict:
    return verify_all_claims(claims)

