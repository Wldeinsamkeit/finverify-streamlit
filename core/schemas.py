"""
Canonical data shapes used by the FinVerify architecture.

The Streamlit UI still passes dictionaries today. These dataclasses provide a
clear contract for new workflow and connector code while keeping dict
compatibility through from_dict/to_dict helpers.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class Claim:
    company: str = ""
    indicator: str = ""
    period: str = ""
    claimed_value: str = ""
    claimed_number: float | None = None
    value_type: str = ""
    original_sentence: str = ""
    claimed_min: float | None = None
    claimed_max: float | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Claim":
        known = {
            "company",
            "indicator",
            "period",
            "claimed_value",
            "claimed_number",
            "value_type",
            "original_sentence",
            "claimed_min",
            "claimed_max",
        }
        values = {key: data.get(key) for key in known if key in data}
        values["metadata"] = {key: value for key, value in data.items() if key not in known}
        return cls(**values)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        metadata = data.pop("metadata", {}) or {}
        data.update(metadata)
        return data


@dataclass
class Evidence:
    source_name: str = ""
    source_url: str = ""
    source_type: str = ""
    value: float | None = None
    unit: str = ""
    matched: bool | None = None
    detail: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Evidence":
        known = {"source_name", "source_url", "source_type", "value", "unit", "matched", "detail"}
        values = {key: data.get(key) for key in known if key in data}
        values["metadata"] = {key: value for key, value in data.items() if key not in known}
        return cls(**values)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        metadata = data.pop("metadata", {}) or {}
        data.update(metadata)
        return data


@dataclass
class VerificationResult:
    claim: Claim
    status: str
    official_value: float | None = None
    official_unit: str = ""
    deviation_percent: float | None = None
    source: str = ""
    source_url: str = ""
    detail: str = ""
    evidence: list[Evidence] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "VerificationResult":
        claim = Claim.from_dict(data.get("claim", {}))
        evidence = [Evidence.from_dict(item) for item in data.get("cross_validation", []) or []]
        known = {
            "claim",
            "status",
            "official_value",
            "official_unit",
            "deviation_percent",
            "source",
            "source_url",
            "detail",
            "cross_validation",
        }
        metadata = {key: value for key, value in data.items() if key not in known}
        return cls(
            claim=claim,
            status=data.get("status", ""),
            official_value=data.get("official_value"),
            official_unit=data.get("official_unit", ""),
            deviation_percent=data.get("deviation_percent"),
            source=data.get("source", ""),
            source_url=data.get("source_url", ""),
            detail=data.get("detail", ""),
            evidence=evidence,
            metadata=metadata,
        )

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["claim"] = self.claim.to_dict()
        data["cross_validation"] = [item.to_dict() for item in self.evidence]
        data.pop("evidence", None)
        metadata = data.pop("metadata", {}) or {}
        data.update(metadata)
        return data


@dataclass
class WorkflowResult:
    input_text: str
    claims: list[dict[str, Any]]
    report: dict[str, Any] | None = None
    logic_checks: list[dict[str, Any]] = field(default_factory=list)
    trend_checks: list[dict[str, Any]] = field(default_factory=list)
    misleading_result: dict[str, Any] | None = None
    extraction_source: str = ""
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

