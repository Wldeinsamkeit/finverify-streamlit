"""Exchange announcement connector wrappers."""

from __future__ import annotations

from typing import Any

from data_source import search_exchange_annual_report


class ExchangeConnector:
    name = "exchange"
    description = "上交所/深交所公告搜索连接器"

    def search_annual_report(self, stock_code: str, year: int) -> dict[str, Any] | None:
        return search_exchange_annual_report(stock_code, year)

