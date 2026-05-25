"""Project-level registry for FinVerify components."""

from __future__ import annotations

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class ComponentRegistration:
    name: str
    layer: str
    module: str
    description: str
    status: str = "active"

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


CONNECTORS = [
    ComponentRegistration("official_data", "connector", "connectors.official_data", "兼容旧 data_source.py 的官方数据总入口"),
    ComponentRegistration("cninfo", "connector", "connectors.cninfo", "巨潮资讯公告搜索和 PDF 指标抽取"),
    ComponentRegistration("exchange", "connector", "connectors.exchange", "上交所/深交所公告搜索薄封装"),
]

SKILLS = [
    ComponentRegistration("extraction", "skill", "skills.extraction", "LLM + 本地规则的数据声明提取"),
    ComponentRegistration("verification", "skill", "skills.verification", "官方数据查询和数值偏差比对"),
    ComponentRegistration("enhanced_checks", "skill", "skills.enhanced_checks", "逻辑校验、趋势检测、误导性识别"),
]

WORKFLOWS = [
    ComponentRegistration("fact_check", "workflow", "workflows.fact_check", "单段金融文本验证工作流"),
]


def describe_architecture() -> dict[str, list[dict[str, str]]]:
    return {
        "connectors": [item.to_dict() for item in CONNECTORS],
        "skills": [item.to_dict() for item in SKILLS],
        "workflows": [item.to_dict() for item in WORKFLOWS],
    }

