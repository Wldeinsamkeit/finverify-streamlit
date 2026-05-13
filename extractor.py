"""
数据声明提取模块
功能：调用在线 LLM，从金融文本中提取结构化的数据声明
"""

import json
from config import LLM_API_KEY, USE_LOCAL_MODEL
from config import XUANYUAN_ANALYSIS_MAX_TOKENS
from llm_client import format_llm_error, generate_text, last_used_provider_label, llm_provider_label
from local_llm import generate_with_local_model, local_model_available, parse_json_array

LAST_EXTRACT_ERROR = ""
LAST_EXTRACT_SOURCE = ""
LAST_LOCAL_MODEL_STATUS = ""
LAST_ZHIPU_ANALYSIS_ERROR = ""


def _postprocess_claims(claims: list[dict]) -> list[dict]:
    for claim in claims:
        sentence = claim.get("original_sentence", "")
        indicator = claim.get("indicator", "")
        if "营业总收入" in sentence and indicator in {"营业收入", "营收", "收入"}:
            claim["indicator"] = "营业总收入"
    return claims


def _compact_verification_results(verification_results: list, limit: int = 12) -> list[dict]:
    compacted = []
    for item in (verification_results or [])[:limit]:
        claim = item.get("claim", {}) if isinstance(item, dict) else {}
        compacted.append({
            "company": claim.get("company"),
            "indicator": claim.get("indicator"),
            "period": claim.get("period"),
            "claimed_value": claim.get("claimed_value"),
            "status": item.get("status") if isinstance(item, dict) else None,
            "official_value": item.get("official_value") if isinstance(item, dict) else None,
            "official_unit": item.get("official_unit") if isinstance(item, dict) else None,
            "deviation_percent": item.get("deviation_percent") if isinstance(item, dict) else None,
            "detail": item.get("detail", "")[:180] if isinstance(item, dict) else "",
            "source": item.get("source") if isinstance(item, dict) else None,
        })
    return compacted


# ============================================================
# 提取用的 Prompt（这是整个项目最核心的部分，需要反复调优）
# ============================================================
EXTRACTION_PROMPT = """你是一个专业的金融数据提取助手，具备强大的金融分析和推理能力。请从用户提供的金融分析文本中，提取所有涉及具体数值的财务数据声明。

提取规则：
1. 只提取包含具体数值的声明（如"营收120亿"、"同比增长18%"等）
2. 忽略模糊描述（如"业绩大幅增长"、"表现优异"等没有具体数字的内容）
3. 每条声明需要提取以下字段：
   - company: 公司名称（使用最常见的简称，如"比亚迪"而非"比亚迪股份有限公司"）
   - indicator: 财务指标（统一用以下名称：营业收入/净利润/归母净利润/毛利率/净利率/营收增速/净利润增速/PE/PB/ROE/RSI/MACD/市值等）
   - period: 时间周期（统一格式：YYYY年报/YYYYQ1/YYYYQ2/YYYYQ3/YYYY半年报）
   - claimed_value: 声明的具体数值（保留原文表述，如"120.5亿元"或"同比增长18%"）
   - claimed_number: 声明的纯数字（浮点数，如120.5或18.0。如果是增速/增长率类，填百分比数字如18.0；如果是金额类，统一换算为亿元）
   - value_type: 数值类型（"金额" 或 "百分比" 或 "增长率" 或 "比率"）
   - original_sentence: 原文中包含该数据的那句话
   - data_source: 数据来源（如"年报"、"研报预测"、"公告"等，如果原文提到）
   - risk_level: 风险等级（"confirmed"确认数据/"predicted"预测数据/"estimated"估算数据，根据原文语境判断）

4. 特殊处理：
   - 识别技术指标（PE、PB、ROE、RSI、MACD等）
   - 识别预测性陈述（如"预计"、"预计将达到"、"有望"等）
   - 识别风险表述（如"可能存在风险"、"面临挑战"等）
   - 识别对比数据（同比、环比、行业对比等）

请严格以 JSON 数组格式输出，不要输出其他任何内容。如果文本中没有可提取的数据声明，输出空数组 []。

示例输出：
[
  {
    "company": "比亚迪",
    "indicator": "净利润",
    "period": "2024年报",
    "claimed_value": "402.54亿元",
    "claimed_number": 402.54,
    "value_type": "金额",
    "original_sentence": "比亚迪2024年实现净利润402.54亿元"
  },
  {
    "company": "比亚迪",
    "indicator": "营收增速",
    "period": "2024年报",
    "claimed_value": "同比增长29%",
    "claimed_number": 29.0,
    "value_type": "增长率",
    "original_sentence": "营业收入同比增长29%"
  }
]"""


def extract_claims(text: str) -> list[dict]:
    """
    从金融文本中提取数据声明

    参数：
        text: 用户输入的金融分析文本
    返回：
        提取出的数据声明列表，每个元素是一个字典
    """
    global LAST_EXTRACT_ERROR, LAST_EXTRACT_SOURCE
    LAST_EXTRACT_ERROR = ""
    LAST_EXTRACT_SOURCE = ""
    user_prompt = f"请从以下文本中提取财务数据声明：\n\n{text}"

    if USE_LOCAL_MODEL:
        local_result = generate_with_local_model(EXTRACTION_PROMPT, user_prompt)
        claims = parse_json_array(local_result or "")
        if claims is not None:
            LAST_EXTRACT_SOURCE = "轩辕本地模型"
            return _postprocess_claims(claims)
        print("[本地模型] 未返回合法 JSON，回退在线 API")

    try:
        result_text = generate_text(
            user_prompt=user_prompt,
            system_prompt=EXTRACTION_PROMPT,
            max_tokens=2000,
        )

        # 清理可能的 markdown 代码块标记
        if result_text.startswith("```"):
            result_text = result_text.split("\n", 1)[1]  # 去掉第一行
        if result_text.endswith("```"):
            result_text = result_text[:-3]
        result_text = result_text.strip()

        claims = json.loads(result_text)
        LAST_EXTRACT_SOURCE = last_used_provider_label()
        return _postprocess_claims(claims)

    except json.JSONDecodeError as e:
        LAST_EXTRACT_ERROR = f"LLM 返回的不是合法 JSON: {e}"
        print(f"[错误] {LAST_EXTRACT_ERROR}")
        print(f"[原始返回] {result_text}")
        return []
    except Exception as e:
        LAST_EXTRACT_ERROR = f"API 调用失败: {format_llm_error(e)}"
        print(f"[错误] {LAST_EXTRACT_ERROR}")
        return []


def get_last_extract_error() -> str:
    return LAST_EXTRACT_ERROR


def get_last_extract_source() -> str:
    return LAST_EXTRACT_SOURCE


def get_last_local_model_status() -> str:
    return LAST_LOCAL_MODEL_STATUS


def get_last_zhipu_analysis_error() -> str:
    return LAST_ZHIPU_ANALYSIS_ERROR


def analyze_risks_with_glm5(text: str, claims: list[dict]) -> dict:
    """
    使用在线 LLM 进行风险识别分析

    参数：
        text: 原始文本
        claims: 提取的数据声明
    返回：
        风险分析结果
    """
    if not LLM_API_KEY:
        return {"risk_level": "未知", "total_score": 0, "risks": [], "_error": "未配置 LLM_API_KEY"}

    risk_prompt = f"""你是一个专业的金融风险分析专家。请分析以下金融文本中的潜在风险。

【文本内容】
{text}

【提取的数据声明】
{json.dumps(claims, ensure_ascii=False, indent=2)}

【任务】
请识别并列出以下风险：
1. 逻辑矛盾 - 数据之间的逻辑冲突
2. 夸大宣传 - 过度夸大的表述
3. 未披露风险 - 隐瞒或淡化的风险因素
4. 预测性陈述 - 带有不确定性的预测
5. 误导性陈述 - 可能误导投资者的表述

请以JSON格式返回：
{{
  "risk_level": "低/中/高",
  "total_score": 0-100,
  "risks": [
    {{
      "type": "风险类型",
      "description": "风险描述",
      "severity": "严重程度",
      "evidence": "原文证据"
    }}
  ]
}}"""

    try:
        result_text = generate_text(risk_prompt, max_tokens=2000, use_review_model=True)

        # 清理markdown标记
        if "```" in result_text:
            result_text = result_text.split("```")[1]
            if result_text.startswith("json"):
                result_text = result_text[4:]

        risk_analysis = json.loads(result_text.strip())
        return risk_analysis

    except Exception as e:
        error_message = format_llm_error(e)
        print(f"[错误] 风险分析失败: {error_message}")
        return {"risk_level": "未知", "total_score": 0, "risks": [], "_error": error_message}


def generate_zhipu_analysis(text: str, claims: list[dict], verification_results: list) -> dict:
    global LAST_ZHIPU_ANALYSIS_ERROR
    LAST_ZHIPU_ANALYSIS_ERROR = ""
    if not LLM_API_KEY:
        LAST_ZHIPU_ANALYSIS_ERROR = "未配置 LLM_API_KEY"
        return {
            "provider": llm_provider_label(),
            "status": "unavailable",
            "reason": LAST_ZHIPU_ANALYSIS_ERROR,
            "risk_analysis": {"risk_level": "未知", "total_score": 0, "risks": []},
            "interpretation": "",
        }

    risk_analysis = analyze_risks_with_glm5(text, claims)
    interpretation = generate_professional_interpretation(text, claims, verification_results)
    errors = []
    if risk_analysis.get("_error"):
        errors.append(risk_analysis["_error"])
    if interpretation == "解读生成失败":
        errors.append(LAST_ZHIPU_ANALYSIS_ERROR or "专业解读生成失败")
    if errors and interpretation == "解读生成失败":
        deduped_errors = list(dict.fromkeys(error for error in errors if error))
        LAST_ZHIPU_ANALYSIS_ERROR = "；".join(deduped_errors)
        return {
            "provider": llm_provider_label(),
            "status": "failed",
            "reason": LAST_ZHIPU_ANALYSIS_ERROR,
            "risk_analysis": risk_analysis,
            "interpretation": interpretation,
        }

    return {
        "provider": llm_provider_label(),
        "status": "available",
        "reason": "；".join(dict.fromkeys(errors)) if errors else "",
        "risk_analysis": risk_analysis,
        "interpretation": interpretation,
    }


def generate_xuanyuan_financial_review(text: str, claims: list[dict], verification_results: list) -> dict:
    global LAST_LOCAL_MODEL_STATUS
    available, reason = local_model_available()
    if not available:
        LAST_LOCAL_MODEL_STATUS = f"不可用：{reason}"
        return {
            "provider": "轩辕金融模型",
            "status": "unavailable",
            "reason": reason,
            "review": "",
        }

    system_prompt = """你是轩辕金融大模型，定位是金融场景专家复核员。
你不负责重新编造官方数据，只基于用户文本、结构化声明和已完成的数据验证结果做专业判断。
请重点补充通用模型容易遗漏的金融语境：指标口径、归母/扣非/净利润混淆、年报/预测/估算差异、行业周期、异常表述、投资者误导风险。
输出要精炼，使用中文 Markdown。"""

    user_prompt = f"""请对以下金融文本和验证结果进行专家复核。

【原始文本】
{text}

【提取的数据声明】
{json.dumps(claims, ensure_ascii=False, indent=2)}

【官方验证结果】
{json.dumps(verification_results, ensure_ascii=False, indent=2)}

请输出：
1. 轩辕金融复核结论
2. 需要重点警惕的金融口径问题
3. 对在线通用模型分析的专业补充
4. 给最终用户的验证建议
"""

    review = generate_with_local_model(
        system_prompt,
        user_prompt,
        max_tokens=XUANYUAN_ANALYSIS_MAX_TOKENS,
    )
    if not review:
        LAST_LOCAL_MODEL_STATUS = "推理失败或返回为空"
        return {
            "provider": "轩辕金融模型",
            "status": "failed",
            "reason": "本地模型加载或推理失败",
            "review": "",
        }

    LAST_LOCAL_MODEL_STATUS = "已运行：轩辕本地 GGUF 模型完成金融复核"
    return {
        "provider": "轩辕金融模型",
        "status": "available",
        "reason": "",
        "review": review,
    }


def generate_model_cross_analysis(zhipu_analysis: dict | None, xuanyuan_review: dict | None) -> dict:
    zhipu_ok = bool(zhipu_analysis and zhipu_analysis.get("status") == "available")
    xuanyuan_ok = bool(xuanyuan_review and xuanyuan_review.get("status") == "available")
    zhipu_status = zhipu_analysis.get("status", "disabled") if zhipu_analysis else "disabled"
    xuanyuan_status = xuanyuan_review.get("status", "disabled") if xuanyuan_review else "disabled"
    zhipu_reason = zhipu_analysis.get("reason", "") if zhipu_analysis else ""
    provider = llm_provider_label()

    if zhipu_ok and xuanyuan_ok:
        mode = "双模型交叉分析"
        conclusion = (
            f"已启用{provider}通用分析和轩辕金融专家复核。{provider}用于覆盖通用风险、文本逻辑和表达质量，"
            "轩辕用于补充金融口径、指标解释和投资语境判断。最终结论建议优先以官方数据验证结果为硬依据，"
            "再参考两类模型分析的交集与差异。"
        )
    elif zhipu_ok:
        mode = f"{provider}单模型分析"
        conclusion = (
            f"当前未加载轩辕本地模型，系统以{provider}完成专业分析。基础数据验证仍然可用，"
            "但金融行业口径和投研语境的补充能力会弱于双模型模式。"
        )
    elif xuanyuan_ok:
        mode = "轩辕单模型分析"
        conclusion = (
            "当前仅轩辕本地模型可用。它适合做金融专业复核，但通用文本风险覆盖可能不如双模型模式完整。"
        )
    elif zhipu_status == "failed":
        mode = f"基础验证模式（{provider}已调用但失败）"
        if any(word in zhipu_reason for word in ("额度", "资源包", "余额")):
            conclusion = (
                f"{provider} API 已经发起调用，但中转平台返回额度或资源包不可用。官方数据源验证仍然有效；"
                "需要确认中转 API 余额、资源包适用模型和 API Key 所属账号。"
            )
        else:
            conclusion = f"{provider} API 已经发起调用，但返回错误：{zhipu_reason or '未知错误'}。官方数据源验证仍然有效。"
    else:
        mode = "基础验证模式"
        conclusion = "当前未启用可用的模型分析，仅展示官方数据源交叉验证结果。"

    return {
        "mode": mode,
        "conclusion": conclusion,
        "zhipu_available": zhipu_ok,
        "xuanyuan_available": xuanyuan_ok,
        "zhipu_status": zhipu_status,
        "xuanyuan_status": xuanyuan_status,
        "zhipu_reason": zhipu_reason,
    }


def generate_professional_interpretation(text: str, claims: list[dict], verification_results: list) -> str:
    """
    使用在线 LLM 生成专业金融解读

    参数：
        text: 原始文本
        claims: 提取的数据声明
        verification_results: 验证结果
    返回：
        专业解读文本
    """
    global LAST_ZHIPU_ANALYSIS_ERROR
    if not LLM_API_KEY:
        return "解读生成失败"

    interpretation_prompt = f"""你是一个专业的金融分析师。请对以下金融文本和验证结果进行专业解读。

【原始文本】
{text}

【数据声明】
{json.dumps(claims[:12], ensure_ascii=False, indent=2)}

【验证结果】
{json.dumps(_compact_verification_results(verification_results), ensure_ascii=False, indent=2)}

【任务】
请提供专业解读，包括：
1. 数据质量评估 - 数据的可靠性和准确性
2. 行业地位分析 - 公司在行业中的位置
3. 财务健康度 - 财务状况的健康程度
4. 投资价值分析 - 基于数据的投资价值判断
5. 关键关注点 - 投资者应关注的关键问题

请用不超过900字输出，适合普通投资者理解。不要重复逐条抄写原始JSON。"""

    try:
        return generate_text(interpretation_prompt, max_tokens=1200, use_review_model=True)

    except Exception as e:
        error_message = format_llm_error(e)
        LAST_ZHIPU_ANALYSIS_ERROR = error_message
        print(f"[错误] 专业解读生成失败: {error_message}")
        return "解读生成失败"


def generate_research_report(text: str, claims: list[dict], verification_results: list,
                            risk_analysis: dict, interpretation: str) -> str:
    """
    使用在线 LLM 生成投研报告

    参数：
        text: 原始文本
        claims: 提取的数据声明
        verification_results: 验证结果
        risk_analysis: 风险分析
        interpretation: 专业解读
    返回：
        投研报告文本
    """
    report_prompt = f"""你是一个专业的投资研究分析师。请基于以下信息生成一份完整的投研报告。

【原始文本】
{text}

【数据声明】
{json.dumps(claims, ensure_ascii=False, indent=2)}

【验证结果】
{json.dumps(verification_results, ensure_ascii=False, indent=2)}

【风险分析】
{json.dumps(risk_analysis, ensure_ascii=False, indent=2)}

【专业解读】
{interpretation}

【任务】
请生成一份结构化的投研报告，包括：

# 投资研究报告

## 一、摘要
- 核心发现概述
- 投资建议评级（买入/持有/卖出）

## 二、数据验证结果
- 数据真实性评估
- 与官方数据对比
- 数据可信度评分

## 三、风险分析
- 主要风险点
- 风险等级评估
- 风险应对建议

## 四、投资逻辑
- 核心投资逻辑
- 关键驱动因素
- 潜在催化剂

## 五、专业建议
- 投资建议
- 关注要点
- 风险提示

请以专业的格式输出，使用markdown格式。"""

    try:
        return generate_text(report_prompt, max_tokens=4000, use_review_model=True)

    except Exception as e:
        print(f"[错误] 投研报告生成失败: {e}")
        return "报告生成失败"


# ============================================================
# 本地测试
# ============================================================
if __name__ == "__main__":
    test_text = """
    根据最新财报，比亚迪2024年实现营业收入7771亿元，同比增长29%，净利润达到402.54亿元。
    同期，宁德时代2024年营业收入为3620亿元，归母净利润501.69亿元，毛利率达到26.53%。
    值得注意的是，贵州茅台2024年营收突破2000亿元大关，净利润同比增长30%。
    """
    # 注意：上面的文本中茅台数据是故意写错的，用于测试验证功能
    
    claims = extract_claims(test_text)
    print(json.dumps(claims, ensure_ascii=False, indent=2))
