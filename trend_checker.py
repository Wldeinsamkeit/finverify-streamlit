"""
历史趋势异常检测模板。
"""

import re

from connectors.official_data import query_official_data


CORE_TREND_INDICATORS = ["营业收入", "归母净利润", "毛利率", "经营现金流"]
TREND_INDICATORS = ["营业收入", "归母净利润", "扣非净利润", "毛利率", "净利率", "经营现金流", "资产负债率", "ROE"]


def run_trend_checks(claims: list[dict], years_back: int = 3) -> list[dict]:
    targets = _collect_targets(claims)
    checks = []
    for company, year in targets:
        for indicator in _select_indicators_for_company(claims, company):
            checks.append(_check_indicator_trend(company, indicator, year, years_back))
    return checks


def _collect_targets(claims: list[dict]) -> set[tuple[str, int]]:
    targets = set()
    for claim in claims:
        company = claim.get("company")
        period = claim.get("period", "")
        match = re.match(r"(\d{4})", period)
        if company and match:
            targets.add((company, int(match.group(1))))
    return targets


def _select_indicators_for_company(claims: list[dict], company: str) -> list[str]:
    selected = set(CORE_TREND_INDICATORS)
    for claim in claims:
        if claim.get("company") != company:
            continue
        indicator = _normalize_indicator(claim.get("indicator", ""))
        if indicator in TREND_INDICATORS:
            selected.add(indicator)
    return [indicator for indicator in TREND_INDICATORS if indicator in selected]


def _normalize_indicator(indicator: str) -> str:
    if indicator in ("净利润", "净利", "净利润同比增长率"):
        return "归母净利润"
    if indicator in ("营收", "收入", "营业收入同比增长率"):
        return "营业收入"
    return indicator


def _check_indicator_trend(company: str, indicator: str, year: int, years_back: int) -> dict:
    years = list(range(year - years_back + 1, year + 1))
    values = []
    sources = []
    for current_year in years:
        data = query_official_data(company, indicator, f"{current_year}年报")
        if data and data.get("value") is not None:
            values.append(data["value"])
            sources.append(data.get("source", "官方数据"))
        else:
            values.append(None)
            sources.append("")

    available = [(y, v) for y, v in zip(years, values) if v is not None]
    if len(available) < 2:
        return _build_check(company, indicator, years, values, "数据不足", "近年官方数据不足，无法判断趋势")

    alerts = []
    for idx in range(1, len(available)):
        prev_year, prev_value = available[idx - 1]
        curr_year, curr_value = available[idx]
        if prev_value == 0:
            continue
        change = ((curr_value - prev_value) / abs(prev_value)) * 100
        if _is_abnormal(indicator, change, prev_value, curr_value):
            alerts.append(f"{curr_year}年较{prev_year}年变化 {change:.1f}%")

    status = "异常" if alerts else "正常"
    detail = "；".join(alerts) if alerts else "近年趋势未触发异常阈值"
    return _build_check(company, indicator, years, values, status, detail, sources)


def _is_abnormal(indicator: str, change: float, prev_value: float, curr_value: float) -> bool:
    if indicator in ("营业收入", "经营现金流"):
        return abs(change) >= 50
    if indicator in ("归母净利润", "扣非净利润"):
        return abs(change) >= 80 or (prev_value * curr_value < 0)
    if indicator in ("毛利率", "净利率", "资产负债率", "ROE"):
        return abs(curr_value - prev_value) >= 5
    return abs(change) >= 60


def _build_check(
    company: str,
    indicator: str,
    years: list[int],
    values: list[float | None],
    status: str,
    detail: str,
    sources: list[str] | None = None,
) -> dict:
    return {
        "type": "trend_check",
        "company": company,
        "indicator": indicator,
        "years": years,
        "values": values,
        "status": status,
        "detail": detail,
        "sources": sources or [],
    }
