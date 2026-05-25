"""Compatibility connector for the current official-data lookup engine."""

from __future__ import annotations

from typing import Any

from data_source import query_official_data as _query_official_data


class OfficialDataConnector:
    name = "official_data"
    description = "现有官方数据总入口：东方财富 + 巨潮 + 交易所 + 本地缓存"

    def query_metric(self, company: str, indicator: str, period: str) -> dict[str, Any] | None:
        return _query_official_data(company, indicator, period)


def query_official_data(company: str, indicator: str, period: str) -> dict[str, Any] | None:
    return OfficialDataConnector().query_metric(company, indicator, period)

