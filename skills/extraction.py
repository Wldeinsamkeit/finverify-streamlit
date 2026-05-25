"""Extraction skill: LLM first, deterministic rules as fallback."""

from __future__ import annotations

from claim_parser import parse_claims_fallback
from extractor import extract_claims, get_last_extract_error, get_last_extract_source
from skills.base import SkillInfo


INFO = SkillInfo(
    name="extraction",
    description="从金融文本中提取公司、期间、指标、数值和原句",
    inputs=("text", "use_ai"),
    outputs=("claims", "source", "error"),
)


def run_extraction(text: str, use_ai: bool = True, precomputed_claims: list[dict] | None = None) -> dict:
    claims = precomputed_claims or []
    source = ""
    error = ""

    if not claims and use_ai:
        claims = extract_claims(text)
        source = get_last_extract_source()
        error = get_last_extract_error()

    if not claims:
        claims = parse_claims_fallback(text)
        source = "本地规则" if claims else source

    return {"claims": claims, "source": source, "error": error}

