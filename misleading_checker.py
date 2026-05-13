"""
误导性信息识别模板。
"""

import json
import re

from config import LLM_API_KEY
from llm_client import format_llm_error, generate_text, llm_provider_label


def run_misleading_check(
    text: str,
    claims: list[dict],
    verification_results: list[dict],
    logic_checks: list[dict] | None = None,
    trend_checks: list[dict] | None = None,
) -> dict:
    rule_result = _run_rule_checks(text, claims, verification_results, logic_checks or [], trend_checks or [])
    if not LLM_API_KEY:
        rule_result["provider"] = "规则识别"
        rule_result["status"] = "fallback"
        rule_result["reason"] = "未配置 LLM_API_KEY，已使用规则模板识别"
        return rule_result

    llm_result = _run_llm_check(text, claims, verification_results, logic_checks or [], trend_checks or [])
    if llm_result:
        llm_result["provider"] = llm_provider_label()
        llm_result["status"] = "available"
        llm_result["rule_risks"] = rule_result.get("risks", [])
        return llm_result

    rule_result["provider"] = "规则识别"
    rule_result["status"] = "fallback"
    rule_result["reason"] = f"{llm_provider_label()}识别失败，已回退规则模板"
    return rule_result


def _run_rule_checks(
    text: str,
    claims: list[dict],
    verification_results: list[dict],
    logic_checks: list[dict],
    trend_checks: list[dict],
) -> dict:
    risks = []
    if re.search(r"预计|预告|有望|将|预计将|预计达到", text):
        risks.append(_risk("预测性陈述", "中", "文本包含预计/预告等词", "应明确标记为预测或业绩预告，不应当作已审计事实"))

    if any("-" in str(c.get("claimed_value", "")) or "至" in str(c.get("claimed_value", "")) for c in claims):
        risks.append(_risk("区间表述", "中", "文本包含区间值", "展示时同时保留下限和上限，避免只强调上限"))

    indicators = {c.get("indicator") for c in claims}
    if "营业总收入" in indicators and "营业收入" in indicators:
        risks.append(_risk("口径混淆", "中", "同时出现营业总收入和营业收入", "需说明两者差异，避免把利息收入等项目误当主营收入"))

    if any(r.get("status") == "有偏差" for r in verification_results):
        risks.append(_risk("官方数据偏差", "高", "存在与官方数据不一致的声明", "优先以东方财富和巨潮公告原文为准"))

    if any(item.get("status") == "异常" for item in logic_checks):
        risks.append(_risk("指标逻辑异常", "高", "多指标逻辑校验发现异常", "需要复核公式口径或原文数据来源"))

    if any(item.get("status") == "异常" for item in trend_checks):
        risks.append(_risk("趋势突变", "中", "历史趋势检测发现突变", "需结合公告解释、行业周期和一次性因素核实"))

    if re.search(r"大幅|暴增|爆发|强劲|高增长|确定性|必然|翻倍", text) and len(claims) <= 2:
        risks.append(_risk("选择性披露", "中", "强结论配套数据较少", "应补充利润、现金流、扣非净利润等反向指标"))

    level = _risk_level(risks)
    return {
        "type": "misleading_check",
        "risk_level": level,
        "total_score": _risk_score(level, len(risks)),
        "risks": risks,
        "summary": "未发现明显误导性线索" if not risks else f"发现 {len(risks)} 个潜在误导性线索",
    }


def _run_llm_check(
    text: str,
    claims: list[dict],
    verification_results: list[dict],
    logic_checks: list[dict],
    trend_checks: list[dict],
) -> dict | None:
    prompt = f"""你是金融文本误导性信息识别专家。请基于原文、结构化声明、官方验证结果、指标逻辑校验和历史趋势异常检测，判断文本是否存在误导性表达。

重点检查：
1. 选择性披露：只说利好，不说利润、现金流、扣非等反向指标。
2. 口径混淆：营业总收入、营业收入、净利润、归母净利润、扣非净利润混用。
3. 预测伪装成事实：预计、预告、有望等被写成确定结果。
4. 区间表述误导：只强调上限，不说明下限。
5. 同比基数误导：低基数导致高增长。
6. 非经常性损益影响：归母净利润好看但扣非较弱。
7. 断章取义：只引用公告部分利好内容。

【原文】
{text}

【数据声明】
{json.dumps(claims, ensure_ascii=False)}

【官方验证结果】
{json.dumps(verification_results, ensure_ascii=False)}

【逻辑校验】
{json.dumps(logic_checks, ensure_ascii=False)}

【趋势检测】
{json.dumps(trend_checks, ensure_ascii=False)}

请只输出 JSON：
{{
  "type": "misleading_check",
  "risk_level": "低/中/高",
  "total_score": 0,
  "summary": "一句话总结",
  "risks": [
    {{
      "risk_type": "风险类型",
      "severity": "低/中/高",
      "evidence": "原文证据",
      "explanation": "为什么可能误导",
      "suggestion": "如何修正或核验"
    }}
  ]
}}"""
    try:
        result_text = generate_text(prompt, max_tokens=1800, use_review_model=True)
        if result_text.startswith("```"):
            result_text = result_text.split("\n", 1)[1]
        if result_text.endswith("```"):
            result_text = result_text[:-3]
        result_text = result_text.strip()
        if result_text.startswith("json"):
            result_text = result_text[4:].strip()
        return json.loads(result_text)
    except Exception as exc:
        print(f"[误导性识别] {llm_provider_label()}调用失败: {format_llm_error(exc)}")
        return None


def _risk(risk_type: str, severity: str, evidence: str, suggestion: str) -> dict:
    return {
        "risk_type": risk_type,
        "severity": severity,
        "evidence": evidence,
        "explanation": evidence,
        "suggestion": suggestion,
    }


def _risk_level(risks: list[dict]) -> str:
    if any(r.get("severity") == "高" for r in risks):
        return "高"
    if len(risks) >= 2 or any(r.get("severity") == "中" for r in risks):
        return "中"
    return "低"


def _risk_score(level: str, count: int) -> int:
    base = {"低": 20, "中": 55, "高": 85}.get(level, 30)
    return min(100, base + max(0, count - 1) * 5)
