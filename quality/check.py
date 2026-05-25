"""Fast architecture and parsing checks for FinVerify."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from claim_parser import parse_claims_fallback
from connectors.registry import describe_connectors
from core.registry import describe_architecture
from workflows.fact_check import run_fact_check_workflow


def _load_fixtures() -> list[dict]:
    path = Path(__file__).with_name("fixtures") / "basic_cases.json"
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> int:
    architecture = describe_architecture()
    connectors = describe_connectors()
    if not architecture["connectors"] or not connectors:
        print("FAIL: architecture registry is empty")
        return 1

    for item in _load_fixtures():
        claims = parse_claims_fallback(item["text"])
        if len(claims) < item["min_claims"]:
            print(f"FAIL: {item['name']} expected at least {item['min_claims']} claims, got {len(claims)}")
            return 1

        companies = {claim.get("company") for claim in claims}
        missing = [name for name in item.get("expected_companies", []) if name not in companies]
        if missing:
            print(f"FAIL: {item['name']} missing companies: {missing}; got {sorted(companies)}")
            return 1

        workflow = run_fact_check_workflow(
            item["text"],
            use_ai_extraction=False,
            verify_official=False,
            include_enhanced_checks=False,
        )
        if len(workflow.get("claims", [])) < item["min_claims"]:
            print(f"FAIL: workflow {item['name']} did not preserve extracted claims")
            return 1

    print("OK: architecture registry, connectors, extraction fixtures, and workflow smoke test passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

