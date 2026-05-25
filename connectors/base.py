"""Common connector contracts."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass
class ConnectorResult:
    value: float | None = None
    unit: str = ""
    source: str = ""
    source_url: str = ""
    raw: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        data = dict(self.raw)
        data.update(
            {
                "value": self.value,
                "unit": self.unit,
                "source": self.source,
                "source_url": self.source_url,
            }
        )
        return data


class FinancialDataConnector(Protocol):
    name: str

    def query_metric(self, company: str, indicator: str, period: str) -> dict[str, Any] | None:
        """Return official metric data for one company/indicator/period."""

