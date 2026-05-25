"""Cninfo connector wrappers.

The heavy PDF parsing remains in data_source.py/evidence_locator.py for now.
This file gives future code a stable connector entrypoint without moving logic.
"""

from __future__ import annotations

from typing import Any

from data_source import query_cninfo_pdf_data, search_cninfo_annual_report
from evidence_locator import cninfo_search_url


class CninfoConnector:
    name = "cninfo"
    description = "巨潮资讯网公告与 PDF 数据连接器"

    def search_annual_report(self, stock_code: str, year: int, org_id: str = "") -> dict[str, Any] | None:
        return search_cninfo_annual_report(stock_code, year, org_id)

    def query_pdf_metric(self, pdf_info: dict[str, Any] | None, indicator: str) -> dict[str, Any] | None:
        return query_cninfo_pdf_data(pdf_info, indicator)

    def search_url(self, stock_code: str, title: str = "") -> str:
        return cninfo_search_url(stock_code, title)
