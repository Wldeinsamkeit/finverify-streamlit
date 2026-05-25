"""
数值比对模块
功能：将 LLM 提取的数据声明与权威数据进行比对，生成验证报告
"""

import re

from config import TOLERANCE_PERCENT
from connectors.official_data import query_official_data


# 验证状态
STATUS_MATCH = "一致"        # ✅ 数据一致
STATUS_MISMATCH = "有偏差"   # ⚠️ 数据有偏差
STATUS_NOT_FOUND = "无法验证" # ❌ 未找到官方数据


def _calculate_deviation(claimed: float, actual: float) -> float:
    """
    计算偏差百分比
    
    返回值为正数表示声明值偏高，负数表示偏低
    """
    if actual == 0:
        return float('inf') if claimed != 0 else 0
    return ((claimed - actual) / abs(actual)) * 100


def _compare_claimed_value(claim: dict, actual_value: float) -> tuple[float, str]:
    claimed_min = claim.get("claimed_min")
    claimed_max = claim.get("claimed_max")
    if claimed_min is not None and claimed_max is not None:
        if claimed_min <= actual_value <= claimed_max:
            return 0.0, "官方值落在声明区间内"
        nearest_bound = claimed_min if actual_value < claimed_min else claimed_max
        return _calculate_deviation(nearest_bound, actual_value), "按声明区间最近边界计算偏差"

    return _calculate_deviation(claim.get("claimed_number"), actual_value), "按声明值计算偏差"


def _parse_growth_rate_claim(claim: dict, official_data: dict) -> dict | None:
    """
    处理增长率类声明的验证
    
    如果声明是"同比增长XX%"，需要：
    1. 查询当期数据
    2. 查询上期数据
    3. 计算实际增长率
    4. 与声明值比对
    """
    # 从 period 推算上一期
    period = claim.get("period", "")
    match = re.match(r"(\d{4})", period)
    if not match:
        return None
    
    year = int(match.group(1))
    prev_period = f"{year - 1}年报"
    
    # 确定基础指标（"营收增速" -> "营业收入"，"净利润增速" -> "净利润"）
    indicator = claim.get("indicator", "")
    base_indicator = indicator.replace("增速", "").replace("增长率", "")
    if "扣非" in base_indicator or "非经常性损益" in base_indicator:
        base_indicator = "扣非净利润"
    elif "营收" in base_indicator or "营业" in base_indicator or "收入" in base_indicator:
        base_indicator = "营业收入"
    elif "净利" in base_indicator:
        base_indicator = "净利润"
    else:
        return None
    
    company = claim.get("company", "")
    
    # 查询当期和上期数据
    current = query_official_data(company, base_indicator, period)
    previous = query_official_data(company, base_indicator, prev_period)
    
    if not current or not previous:
        return None

    curr_val = current.get("value")
    prev_val = previous.get("value")
    if curr_val is None or prev_val is None or prev_val == 0:
        return None

    # 计算实际增长率
    actual_growth = ((curr_val - prev_val) / abs(prev_val)) * 100

    return {
        "actual_value": round(actual_growth, 2),
        "unit": "%",
        "source": f"根据{current.get('source', '')}和{previous.get('source', '')}计算",
        "source_url": current.get("source_url", ""),
        "company_matched": current.get("company_matched", company),
    }


def verify_single_claim(claim: dict) -> dict:
    """
    验证单条数据声明
    
    参数：
        claim: 从 LLM 提取的数据声明字典
    返回：
        {
            "claim": { ... },           # 原始声明
            "status": "一致/有偏差/无法验证",
            "official_value": 7771.02,   # 官方数据（如有）
            "official_unit": "亿元",
            "deviation_percent": 0.0,    # 偏差百分比
            "source": "2024年年度报告",
            "source_url": "http://...",
            "detail": "说明文字"
        }
    """
    company = claim.get("company", "")
    indicator = claim.get("indicator", "")
    period = claim.get("period", "")
    claimed_number = claim.get("claimed_number")
    value_type = claim.get("value_type", "金额")

    result = {
        "claim": claim,
        "status": STATUS_NOT_FOUND,
        "official_value": None,
        "official_unit": None,
        "deviation_percent": None,
        "source": None,
        "source_url": None,
        "detail": "",
        "cross_validation": [],
        "validation_count": 0,
        "validation_matched": 0,
    }

    # 如果没有提取到数字，无法验证
    if claimed_number is None:
        result["detail"] = "未能从声明中解析出具体数值"
        return result

    # 增长率类指标需要特殊处理
    if value_type == "增长率" or "增速" in indicator or "增长" in indicator:
        official = _parse_growth_rate_claim(claim, None)
    else:
        official = query_official_data(company, indicator, period)

    # 未找到官方数据
    if not official or official.get("value") is None:
        result["detail"] = f"未找到 {company} {period} 的 {indicator} 官方数据（在线查询和本地缓存均无结果）"
        return result

    # 有官方数据，进行比对
    actual_value = official.get("value")
    result["official_value"] = actual_value
    result["official_unit"] = official.get("unit", "")
    result["source"] = official.get("source", "")
    result["source_url"] = official.get("source_url", "")
    result["company_matched"] = official.get("company_matched", company)

    # 传递交叉验证数据
    result["cross_validation"] = official.get("cross_validation", [])
    result["validation_count"] = official.get("validation_count", 0)
    result["validation_matched"] = official.get("validation_matched", 0)

    # 计算偏差
    deviation, deviation_basis = _compare_claimed_value(claim, actual_value)
    result["deviation_percent"] = round(deviation, 2)

    # 判断状态
    if abs(deviation) <= TOLERANCE_PERCENT:
        result["status"] = STATUS_MATCH
        result["detail"] = f"数据一致（{deviation_basis}，偏差 {abs(deviation):.1f}%，在容许范围内）"
    else:
        result["status"] = STATUS_MISMATCH
        direction = "偏高" if deviation > 0 else "偏低"
        result["detail"] = (
            f"声明值 {claim.get('claimed_value', claimed_number)} "
            f"vs 官方值 {actual_value}{official.get('unit', '')}，"
            f"{direction} {abs(deviation):.1f}%（{deviation_basis}）"
        )

    return result


def verify_all_claims(claims: list[dict]) -> dict:
    """
    验证所有数据声明，生成汇总报告
    
    参数：
        claims: LLM 提取的数据声明列表
    返回：
        {
            "total": 5,            # 总数据点数
            "matched": 3,          # 一致数量
            "mismatched": 1,       # 偏差数量
            "not_found": 1,        # 无法验证数量
            "credibility_score": 75.0,  # 可信度评分
            "results": [ ... ],    # 每条声明的验证详情
            "summary": "..."       # 文字摘要
        }
    """
    results = []
    matched = 0
    mismatched = 0
    not_found = 0

    for claim in claims:
        result = verify_single_claim(claim)
        results.append(result)

        if result["status"] == STATUS_MATCH:
            matched += 1
        elif result["status"] == STATUS_MISMATCH:
            mismatched += 1
        else:
            not_found += 1

    total = len(claims)

    # 计算可信度评分：基于全部数据点（无法验证的视为未通过）
    if total > 0:
        credibility_score = (matched / total) * 100
    else:
        credibility_score = None  # 没有数据

    # 生成摘要
    if total == 0:
        summary = "未从文本中提取到可验证的财务数据声明。"
    elif credibility_score is not None:
        verifiable = matched + mismatched
        summary = (
            f"共提取 {total} 条数据声明，其中 {verifiable} 条完成交叉验证：\n"
            f"  ✅ {matched} 条与官方数据一致\n"
            f"  ⚠️ {mismatched} 条与官方数据存在偏差\n"
            f"  ❓ {not_found} 条无法找到对应官方数据\n"
            f"可信度评分：{credibility_score:.0f}%（一致数/总数）"
        )
    else:
        summary = (
            f"共提取 {total} 条数据声明，均无法在数据库中找到对应的官方数据。\n"
            f"建议手动核实或等待数据库扩充。"
        )

    return {
        "total": total,
        "matched": matched,
        "mismatched": mismatched,
        "not_found": not_found,
        "credibility_score": credibility_score,
        "results": results,
        "summary": summary,
    }


# ============================================================
# 本地测试
# ============================================================
if __name__ == "__main__":
    # 模拟提取结果进行测试
    test_claims = [
        {
            "company": "比亚迪",
            "indicator": "营业收入",
            "period": "2024年报",
            "claimed_value": "7771亿元",
            "claimed_number": 7771.0,
            "value_type": "金额",
            "original_sentence": "比亚迪2024年实现营业收入7771亿元"
        },
        {
            "company": "贵州茅台",
            "indicator": "营业收入",
            "period": "2024年报",
            "claimed_value": "2000亿元",
            "claimed_number": 2000.0,
            "value_type": "金额",
            "original_sentence": "贵州茅台2024年营收突破2000亿元大关"
        },
        {
            "company": "不存在的公司",
            "indicator": "净利润",
            "period": "2024年报",
            "claimed_value": "50亿元",
            "claimed_number": 50.0,
            "value_type": "金额",
            "original_sentence": "该公司净利润50亿元"
        },
    ]

    report = verify_all_claims(test_claims)
    print(report["summary"])
    print()
    for r in report["results"]:
        status_icon = {"一致": "✅", "有偏差": "⚠️", "无法验证": "❌"}[r["status"]]
        print(f"{status_icon} {r['claim']['company']} {r['claim']['indicator']}: {r['detail']}")
