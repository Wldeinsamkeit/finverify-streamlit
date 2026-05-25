"""
多指标逻辑校验模板。

根据已提取声明和官方验证结果，检查常见财务指标之间是否自洽。
"""

from collections import defaultdict

from config import TOLERANCE_PERCENT
from connectors.official_data import query_official_data


def run_logic_checks(claims: list[dict], verification_results: list[dict]) -> list[dict]:
    checks = []
    grouped = _group_metrics(claims, verification_results)
    for (company, period), metrics in grouped.items():
        checks.extend(_check_margin(company, period, metrics, "毛利率", "营业收入", "营业成本"))
        checks.extend(_check_margin(company, period, metrics, "净利率", "营业收入", "净利润"))
        checks.extend(_check_margin(company, period, metrics, "ROE", "净资产", "归母净利润"))
        checks.extend(_check_debt_ratio(company, period, metrics))
        checks.extend(_check_profit_cashflow(company, period, metrics))
    return checks


def _group_metrics(claims: list[dict], verification_results: list[dict]) -> dict:
    grouped = defaultdict(dict)
    for claim in claims:
        company = claim.get("company")
        period = claim.get("period")
        indicator = _normalize_indicator(claim.get("indicator", ""))
        value = claim.get("claimed_number")
        if company and period and indicator and value is not None:
            grouped[(company, period)][indicator] = {
                "value": value,
                "source": "文本声明",
                "unit": claim.get("value_type", ""),
            }

    for result in verification_results:
        claim = result.get("claim", {})
        company = claim.get("company")
        period = claim.get("period")
        indicator = _normalize_indicator(claim.get("indicator", ""))
        value = result.get("official_value")
        if company and period and indicator and value is not None:
            grouped[(company, period)][indicator] = {
                "value": value,
                "source": result.get("source") or "官方数据",
                "unit": result.get("official_unit", ""),
            }
    return grouped


def _normalize_indicator(indicator: str) -> str:
    aliases = {
        "营收": "营业收入",
        "收入": "营业收入",
        "归母净利润": "归母净利润",
        "净利润": "净利润",
        "净利": "净利润",
        "经营现金流": "经营现金流",
    }
    return aliases.get(indicator, indicator)


def _get_metric(company: str, period: str, metrics: dict, indicator: str) -> dict | None:
    indicator = _normalize_indicator(indicator)
    if indicator in metrics:
        return metrics[indicator]

    official = query_official_data(company, indicator, period)
    if official and official.get("value") is not None:
        metric = {
            "value": official["value"],
            "source": official.get("source", "官方数据"),
            "unit": official.get("unit", ""),
        }
        metrics[indicator] = metric
        return metric
    return None


def _check_margin(company: str, period: str, metrics: dict, target: str, denominator_name: str, numerator_name: str) -> list[dict]:
    target_metric = _get_metric(company, period, metrics, target)
    denominator_metric = _get_metric(company, period, metrics, denominator_name)
    numerator_metric = _get_metric(company, period, metrics, numerator_name)

    formula_map = {
        "毛利率": "毛利率 = (营业收入 - 营业成本) / 营业收入",
        "净利率": "净利率 = 净利润 / 营业收入",
        "ROE": "ROE = 归母净利润 / 净资产",
    }
    formula = formula_map.get(target, f"{target} = {numerator_name} / {denominator_name}")

    if not target_metric:
        return []
    if not denominator_metric or not numerator_metric:
        return [_build_check(company, period, target, formula, "数据不足", target_metric.get("value"), None, "缺少公式计算所需的基础指标")]

    denominator = denominator_metric["value"]
    numerator = numerator_metric["value"]
    if denominator == 0:
        return [_build_check(company, period, target, formula, "数据不足", target_metric.get("value"), None, "分母为0，无法计算")]

    if target == "毛利率":
        calculated = ((denominator - numerator) / denominator) * 100
    else:
        calculated = (numerator / denominator) * 100

    deviation = abs(target_metric["value"] - calculated)
    status = "通过" if deviation <= TOLERANCE_PERCENT else "异常"
    detail = f"声明/官方 {target} 为 {target_metric['value']:.2f}%，公式计算为 {calculated:.2f}%，差异 {deviation:.2f} 个百分点"
    return [_build_check(company, period, target, formula, status, target_metric["value"], calculated, detail)]


def _check_debt_ratio(company: str, period: str, metrics: dict) -> list[dict]:
    ratio_metric = _get_metric(company, period, metrics, "资产负债率")
    total_assets = _get_metric(company, period, metrics, "总资产")
    if not ratio_metric:
        return []
    if not total_assets:
        return [_build_check(company, period, "资产负债率", "资产负债率 = 总负债 / 总资产", "数据不足", ratio_metric.get("value"), None, "缺少总资产或总负债数据")]
    return []


def _check_profit_cashflow(company: str, period: str, metrics: dict) -> list[dict]:
    net_profit = _get_metric(company, period, metrics, "净利润") or _get_metric(company, period, metrics, "归母净利润")
    cashflow = _get_metric(company, period, metrics, "经营现金流")
    if not net_profit or not cashflow:
        return []

    if net_profit["value"] > 0 and cashflow["value"] < 0:
        return [_build_check(
            company,
            period,
            "利润现金流匹配",
            "净利润为正时，经营现金流不应长期为负",
            "异常",
            net_profit["value"],
            cashflow["value"],
            "利润为正但经营现金流为负，可能存在回款压力或利润含金量风险",
        )]
    return [_build_check(
        company,
        period,
        "利润现金流匹配",
        "净利润与经营现金流方向匹配",
        "通过",
        net_profit["value"],
        cashflow["value"],
        "净利润与经营现金流未出现明显方向冲突",
    )]


def _build_check(
    company: str,
    period: str,
    indicator: str,
    formula: str,
    status: str,
    claimed_value: float | None,
    calculated_value: float | None,
    detail: str,
) -> dict:
    return {
        "type": "logic_check",
        "company": company,
        "period": period,
        "indicator": indicator,
        "formula": formula,
        "claimed_value": claimed_value,
        "calculated_value": None if calculated_value is None else round(calculated_value, 2),
        "status": status,
        "detail": detail,
    }
