"""
轩辕金融模型调用模块
功能：使用轩辕模型进行专业金融分析
- 风险识别
- 专业解读
- 投研报告生成
"""

import json
import requests
from config import (
    XUANYUAN_API_KEY,
    XUANYUAN_SECRET_KEY,
    XUANYUAN_MODEL,
    XUANYUAN_ENDPOINT,
    XUANYUAN_ENABLE_RISK_ANALYSIS,
    XUANYUAN_ENABLE_PROFESSIONAL_INTERPRETATION,
    XUANYUAN_ENABLE_RESEARCH_REPORT
)


class XuanyuanAnalyzer:
    """轩辕金融模型分析器"""

    def __init__(self):
        self.api_key = XUANYUAN_API_KEY
        self.secret_key = XUANYUAN_SECRET_KEY
        self.model = XUANYUAN_MODEL
        self.endpoint = XUANYUAN_ENDPOINT
        self.access_token = None

    def get_access_token(self):
        """获取百度千帆平台的访问令牌"""
        if self.access_token:
            return self.access_token

        url = "https://aip.baidubce.com/oauth/2.0/token"
        params = {
            "grant_type": "client_credentials",
            "client_id": self.api_key,
            "client_secret": self.secret_key
        }

        try:
            response = requests.post(url, params=params, timeout=10)
            result = response.json()
            self.access_token = result.get("access_token")
            return self.access_token
        except Exception as e:
            print(f"[轩辕] 获取访问令牌失败: {e}")
            return None

    def call_model(self, messages, temperature=0.7, max_tokens=2000):
        """调用轩辕模型"""
        access_token = self.get_access_token()
        if not access_token:
            return None

        url = f"{self.endpoint}?access_token={access_token}"

        payload = {
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens
        }

        try:
            response = requests.post(url, json=payload, timeout=30)
            return response.json()
        except Exception as e:
            print(f"[轩辕] API调用失败: {e}")
            return None

    def analyze_risks(self, text, claims):
        """
        风险识别分析

        识别文本中的：
        - 逻辑矛盾
        - 夸大宣传
        - 未披露风险
        - 预测性陈述
        - 风险提示
        """
        if not XUANYUAN_ENABLE_RISK_ANALYSIS:
            return {"enabled": False, "risks": []}

        prompt = f"""你是一个专业的金融风险分析专家。请分析以下金融文本中的潜在风险。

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

        messages = [
            {"role": "user", "content": prompt}
        ]

        result = self.call_model(messages, temperature=0.3)

        if result and "result" in result:
            try:
                response_text = result["result"]
                # 清理可能的markdown标记
                if "```" in response_text:
                    response_text = response_text.split("```")[1]
                    if response_text.startswith("json"):
                        response_text = response_text[4:]
                risk_analysis = json.loads(response_text.strip())
                risk_analysis["enabled"] = True
                return risk_analysis
            except json.JSONDecodeError:
                return {"enabled": True, "error": "解析失败", "raw": result.get("result", "")}

        return {"enabled": True, "risks": []}

    def professional_interpretation(self, text, claims, verification_results):
        """
        专业金融解读

        提供：
        - 数据的专业解读
        - 行业背景分析
        - 同行业对比
        - 投资逻辑分析
        """
        if not XUANYUAN_ENABLE_PROFESSIONAL_INTERPRETATION:
            return {"enabled": False, "interpretation": ""}

        prompt = f"""你是一个专业的金融分析师。请对以下金融文本和验证结果进行专业解读。

【原始文本】
{text}

【数据声明】
{json.dumps(claims, ensure_ascii=False, indent=2)}

【验证结果】
{json.dumps(verification_results, ensure_ascii=False, indent=2)}

【任务】
请提供专业解读，包括：
1. 数据质量评估 - 数据的可靠性和准确性
2. 行业地位分析 - 公司在行业中的位置
3. 财务健康度 - 财务状况的健康程度
4. 投资价值分析 - 基于数据的投资价值判断
5. 关键关注点 - 投资者应关注的关键问题

请以专业但不晦涩的语言输出，适合普通投资者理解。"""

        messages = [
            {"role": "user", "content": prompt}
        ]

        result = self.call_model(messages, temperature=0.5, max_tokens=3000)

        if result and "result" in result:
            return {
                "enabled": True,
                "interpretation": result["result"]
            }

        return {"enabled": True, "interpretation": "解读生成失败"}

    def generate_research_report(self, text, claims, verification_results, risk_analysis, interpretation):
        """
        生成投研报告

        整合所有分析，生成专业的投研报告
        """
        if not XUANYUAN_ENABLE_RESEARCH_REPORT:
            return {"enabled": False, "report": ""}

        prompt = f"""你是一个专业的投资研究分析师。请基于以下信息生成一份完整的投研报告。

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

        messages = [
            {"role": "user", "content": prompt}
        ]

        result = self.call_model(messages, temperature=0.6, max_tokens=4000)

        if result and "result" in result:
            return {
                "enabled": True,
                "report": result["result"]
            }

        return {"enabled": True, "report": "报告生成失败"}

    def comprehensive_analysis(self, text, claims, verification_results):
        """
        综合分析 - 一次性调用所有轩辕功能
        """
        results = {
            "xuanyuan_enabled": True,
            "risk_analysis": None,
            "interpretation": None,
            "research_report": None
        }

        # 检查API配置
        if not self.api_key or not self.secret_key:
            results["xuanyuan_enabled"] = False
            results["error"] = "轩辕模型未配置API Key"
            return results

        # 1. 风险分析
        if XUANYUAN_ENABLE_RISK_ANALYSIS:
            results["risk_analysis"] = self.analyze_risks(text, claims)

        # 2. 专业解读
        if XUANYUAN_ENABLE_PROFESSIONAL_INTERPRETATION:
            interpretation_text = interpretation.get("interpretation", "") if interpretation else ""
            results["interpretation"] = self.professional_interpretation(
                text, claims, verification_results
            )

        # 3. 投研报告
        if XUANYUAN_ENABLE_RESEARCH_REPORT:
            interpretation_text = results.get("interpretation", {}).get("interpretation", "")
            results["research_report"] = self.generate_research_report(
                text, claims, verification_results,
                results.get("risk_analysis", {}),
                interpretation_text
            )

        return results


# 单例模式
_analyzer = None

def get_xuanyuan_analyzer():
    """获取轩辕分析器单例"""
    global _analyzer
    if _analyzer is None:
        _analyzer = XuanyuanAnalyzer()
    return _analyzer


# 测试代码
if __name__ == "__main__":
    analyzer = get_xuanyuan_analyzer()

    test_text = """
    贵州茅台2024年营业收入为1741.44亿元，归母净利润857.21亿元，毛利率高达92.1%。
    预计2025年营收将突破2000亿元，净利润有望达到1000亿元。
    目前茅台估值合理，PE为35倍，具备长期投资价值。
    """

    test_claims = [
        {
            "company": "贵州茅台",
            "indicator": "营业收入",
            "period": "2024年报",
            "claimed_value": "1741.44亿元",
            "claimed_number": 1741.44,
            "value_type": "金额"
        }
    ]

    test_verification = [
        {
            "indicator": "营业收入",
            "claimed_value": "1741.44亿元",
            "official_value": "1741.44亿元",
            "match": True,
            "deviation": 0
        }
    ]

    results = analyzer.comprehensive_analysis(test_text, test_claims, test_verification)
    print(json.dumps(results, ensure_ascii=False, indent=2))
