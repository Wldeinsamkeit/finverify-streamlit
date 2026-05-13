"""
金融文本兜底解析器。

目标是在大模型不可用时，仍尽量从常见金融文本中提取可验证的数据声明。
它不替代 LLM，只做确定性、可解释的规则补位。
"""

import re


KNOWN_COMPANIES = [
    "比亚迪", "贵州茅台", "宁德时代", "万科A", "中国平安", "招商银行",
    "腾讯控股", "美的集团", "五粮液", "恒瑞医药", "长江电力", "海天味业",
    "迈瑞医疗", "万华化学", "伊利股份", "格力电器", "海康威视", "立讯精密",
    "中国中免", "紫金矿业", "顺丰控股", "东方财富", "药明康德",
    "中芯国际", "韦尔股份", "北方华创", "中微公司", "澜起科技",
    "兆易创新", "卓胜微", "圣邦股份", "紫光国微", "华大九天",
    "科大讯飞", "中科创达", "金山办公", "用友网络", "广联达",
    "水晶光电", "华工科技", "中国出版",
]

NUMBER_CORE_RE = r'(?:-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)'
NUMBER_RE = rf'({NUMBER_CORE_RE})'
AMOUNT_PREFIX = r'(?:实现|达到|达|高达|低至|维持在|为|约|约为|预计|预计达到|亏损|亏损约|录得|取得)?\s*(?:[:：])?'
AMOUNT_VALUE_RE = rf'{NUMBER_RE}\s*(?:(?:亿元|万元|元)(?:\s*[-至~—]\s*{NUMBER_CORE_RE}\s*(?:亿元|万元|元)?)?|\s*[-至~—]\s*{NUMBER_CORE_RE}\s*(?:亿元|万元|元))'
PERCENT_VALUE_RE = rf'{NUMBER_RE}\s*(?:%(?:\s*[-至~—]\s*{NUMBER_CORE_RE}\s*%)?|\s*[-至~—]\s*{NUMBER_CORE_RE}\s*%)'
RATIO_VALUE_RE = rf'{NUMBER_RE}(?:\s*[-至~—]\s*{NUMBER_CORE_RE})?\s*(?:倍)?'

INDICATOR_RULES = [
    ("营业总收入", rf'营业总收入{AMOUNT_PREFIX}\s*{AMOUNT_VALUE_RE}'),
    ("营业收入", rf'(?<!总)(?:营业收入|营收|收入){AMOUNT_PREFIX}\s*{AMOUNT_VALUE_RE}'),
    ("营业成本", rf'(?:营业成本|营业总成本|成本){AMOUNT_PREFIX}\s*{AMOUNT_VALUE_RE}'),
    ("归母净利润", rf'(?:归母净利润|归属于上市公司股东的净利润){AMOUNT_PREFIX}\s*{AMOUNT_VALUE_RE}'),
    ("净利润", rf'(?<!归母)(?<!扣非)(?<!股东的)(?:净利润|净利|纯利){AMOUNT_PREFIX}\s*{AMOUNT_VALUE_RE}'),
    ("扣非净利润", rf'(?:扣非净利润|扣除非经常性损益后归属于上市公司股东的净利润|扣除非经常性损益后的净利润){AMOUNT_PREFIX}\s*{AMOUNT_VALUE_RE}'),
    ("总资产", rf'(?:总资产|资产总额){AMOUNT_PREFIX}\s*{AMOUNT_VALUE_RE}'),
    ("净资产", rf'(?:净资产|归母净资产|所有者权益){AMOUNT_PREFIX}\s*{AMOUNT_VALUE_RE}'),
    ("经营现金流", rf'(?:经营现金流|经营现金流净额|经营性现金流|经营性现金流净额|经营活动现金流量净额){AMOUNT_PREFIX}\s*{AMOUNT_VALUE_RE}'),
    ("毛利率", rf'毛利率{AMOUNT_PREFIX}\s*{PERCENT_VALUE_RE}'),
    ("净利率", rf'净利率{AMOUNT_PREFIX}\s*{PERCENT_VALUE_RE}'),
    ("ROE", rf'(?:ROE|净资产收益率){AMOUNT_PREFIX}\s*{PERCENT_VALUE_RE}'),
    ("资产负债率", rf'资产负债率{AMOUNT_PREFIX}\s*{PERCENT_VALUE_RE}'),
    ("营业收入同比增长率", rf'(?:营业收入|营收|收入)同比(?:增长|增加|提升|下降|减少|增幅){AMOUNT_PREFIX}\s*{PERCENT_VALUE_RE}'),
    ("净利润同比增长率", rf'(?:净利润|净利|归母净利润|盈利)同比(?:增长|增加|提升|下降|减少|增幅){AMOUNT_PREFIX}\s*{PERCENT_VALUE_RE}'),
    ("PE", rf'(?:PE|市盈率){AMOUNT_PREFIX}\s*{RATIO_VALUE_RE}'),
    ("PB", rf'(?:PB|市净率){AMOUNT_PREFIX}\s*{RATIO_VALUE_RE}'),
    ("市值", rf'(?:市值|总市值){AMOUNT_PREFIX}\s*{AMOUNT_VALUE_RE}'),
]


def parse_claims_fallback(text: str) -> list[dict]:
    claims = []
    last_company = None
    last_period = None
    for sentence in _split_sentences(text):
        company = _extract_company(sentence)
        if not company:
            company = last_company
        if not company:
            continue
        last_company = company
        period = _extract_period(sentence)
        if period == "未知期间" and last_period:
            period = last_period
        elif period != "未知期间":
            last_period = period
        for indicator, pattern in INDICATOR_RULES:
            for match in re.finditer(pattern, sentence, flags=re.IGNORECASE):
                raw_number = _extract_first_number(match.group(0))
                if raw_number is None:
                    continue
                unit = _extract_unit(match)
                number = _normalize_number(raw_number, unit, indicator)
                number = _apply_value_direction(number, match.group(0), unit)
                value_type = _infer_value_type(indicator, unit)
                claimed_value = _extract_claimed_value(match.group(0), unit)
                claim = {
                    "company": company,
                    "indicator": indicator,
                    "period": period,
                    "claimed_value": claimed_value,
                    "claimed_number": number,
                    "value_type": value_type,
                    "original_sentence": sentence,
                }
                _attach_claimed_range(claim, claimed_value, unit, indicator, match.group(0))
                claims.append(claim)
        claims.extend(_parse_contextual_growth(sentence, company, period))
    return _dedupe_claims(claims)


def _split_sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r'[。！？；;\n]', text) if len(s.strip()) >= 6]


def _extract_company(sentence: str) -> str | None:
    for company in KNOWN_COMPANIES:
        if company in sentence:
            return company

    match = re.search(
        r'([\u4e00-\u9fa5A-Za-z0-9]{2,24}?)(?:股份有限公司|集团股份有限公司|有限公司|集团|公司)?'
        r'\s*(?:19\d{2}|20\d{2})年',
        sentence,
    )
    if not match:
        announcement_match = re.search(
            r'^([\u4e00-\u9fa5A-Za-z0-9]{2,24}?)(?:公告|披露|发布|预计)',
            sentence,
        )
        if not announcement_match:
            return None
        company = announcement_match.group(1)
        return re.sub(r'^(根据|最新|报告期内|其中|同期|此外|同时|与此同时|预计|截至)', '', company)

    company = match.group(1)
    return re.sub(r'^(根据|最新|报告期内|其中|同期|此外|同时|与此同时|预计|截至)', '', company)


def _extract_period(sentence: str) -> str:
    quarter_match = re.search(r'(19\d{2}|20\d{2})年?\s*(?:第?([一二三四1234])季度|第?([一二三四1234])季|Q([1-4]))', sentence, re.IGNORECASE)
    if quarter_match:
        quarter = quarter_match.group(2) or quarter_match.group(3) or quarter_match.group(4)
        quarter_map = {"一": "1", "二": "2", "三": "3", "四": "4"}
        return f"{quarter_match.group(1)}Q{quarter_map.get(quarter, quarter)}"

    half_match = re.search(r'(19\d{2}|20\d{2})年?(?:上半年|半年报|中报)', sentence)
    if half_match:
        return f"{half_match.group(1)}半年报"

    year_match = re.search(r'(19\d{2}|20\d{2})年', sentence)
    if year_match:
        return f"{year_match.group(1)}年报"

    return "未知期间"


def _extract_unit(match: re.Match) -> str:
    text = match.group(0)
    for unit in ("亿元", "万元", "元"):
        if unit in text:
            return unit
    if "%" in text:
        return "%"
    if "倍" in text:
        return "倍"
    return ""


def _extract_first_number(text: str) -> str | None:
    match = re.search(NUMBER_RE, text)
    return match.group(1) if match else None


def _extract_claimed_value(text: str, unit: str) -> str:
    if unit in ("亿元", "万元", "元"):
        match = re.search(
            rf'{NUMBER_CORE_RE}\s*(?:(?:亿元|万元|元)(?:\s*[-至~—]\s*{NUMBER_CORE_RE}\s*(?:亿元|万元|元)?)?|\s*[-至~—]\s*{NUMBER_CORE_RE}\s*(?:亿元|万元|元))',
            text,
        )
    elif unit == "%":
        match = re.search(
            rf'{NUMBER_CORE_RE}\s*(?:%(?:\s*[-至~—]\s*{NUMBER_CORE_RE}\s*%)?|\s*[-至~—]\s*{NUMBER_CORE_RE}\s*%)',
            text,
        )
    elif unit == "倍":
        match = re.search(rf'{NUMBER_CORE_RE}(?:\s*[-至~—]\s*{NUMBER_CORE_RE})?\s*倍?', text)
    else:
        match = re.search(NUMBER_CORE_RE, text)
    if not match:
        raw_number = _extract_first_number(text) or ""
        return f"{raw_number}{unit}"
    return re.sub(r"\s+", "", match.group(0))


def _normalize_number(raw: str, unit: str, indicator: str) -> float:
    value = float(raw.replace(",", ""))
    if unit == "万元":
        return round(value / 10_000, 4)
    if unit == "元":
        return round(value / 100_000_000, 4)
    return value


def _apply_value_direction(value: float, text: str, unit: str) -> float:
    if unit == "%" and any(word in text for word in ("下降", "减少")):
        return -abs(value)
    if unit in ("亿元", "万元", "元") and "亏损" in text:
        return -abs(value)
    return value


def _attach_claimed_range(
    claim: dict,
    claimed_value: str,
    unit: str,
    indicator: str,
    source_text: str,
) -> None:
    numbers = re.findall(NUMBER_CORE_RE, claimed_value)
    if len(numbers) < 2:
        return
    bounds = [
        _apply_value_direction(_normalize_number(raw.lstrip("-"), unit, indicator), source_text, unit)
        for raw in numbers[:2]
    ]
    claim["claimed_min"] = min(bounds)
    claim["claimed_max"] = max(bounds)


def _infer_value_type(indicator: str, unit: str) -> str:
    if unit == "%":
        return "增长率" if "增长率" in indicator else "百分比"
    if indicator in ("PE", "PB"):
        return "比率"
    return "金额"


def _dedupe_claims(claims: list[dict]) -> list[dict]:
    claims = _drop_shadowed_claims(claims)
    seen = set()
    unique = []
    for claim in claims:
        key = (
            claim["company"],
            claim["indicator"],
            claim["period"],
            claim["claimed_number"],
            claim["original_sentence"],
        )
        if key in seen:
            continue
        seen.add(key)
        unique.append(claim)
    return unique


def _drop_shadowed_claims(claims: list[dict]) -> list[dict]:
    has_koufei = {
        (c["company"], c["period"], c["claimed_number"], c["original_sentence"])
        for c in claims
        if c["indicator"] == "扣非净利润"
    }
    filtered = []
    for claim in claims:
        key = (claim["company"], claim["period"], claim["claimed_number"], claim["original_sentence"])
        if claim["indicator"] == "归母净利润" and key in has_koufei:
            continue
        filtered.append(claim)
    return filtered


def _parse_contextual_growth(sentence: str, company: str, period: str) -> list[dict]:
    claims = []
    growth_pattern = re.compile(
        rf'(?P<direction>同比(?:增长|增加|提升|下降|减少|增幅)|'
        rf'比上年同期(?:的)?\s*{NUMBER_CORE_RE}\s*(?:亿元|万元|元|%)?\s*'
        rf'(?:增长|增加|提升|下降|减少|增幅))'
        rf'{AMOUNT_PREFIX}\s*(?P<value>{PERCENT_VALUE_RE})'
    )
    for match in growth_pattern.finditer(sentence):
        prefix = sentence[:match.start()]
        indicator = _infer_growth_indicator(prefix)

        raw = _extract_first_number(match.group("value"))
        if raw is None:
            continue
        claimed_value = _extract_claimed_value(match.group("value"), "%")
        claimed_number = _apply_value_direction(
            float(raw.replace(",", "")),
            match.group("direction"),
            "%",
        )
        claim = {
            "company": company,
            "indicator": indicator,
            "period": period,
            "claimed_value": claimed_value,
            "claimed_number": claimed_number,
            "value_type": "增长率",
            "original_sentence": sentence,
        }
        _attach_claimed_range(claim, claimed_value, "%", indicator, match.group("direction"))
        claims.append(claim)
    return claims


def _infer_growth_indicator(prefix: str) -> str:
    window = prefix[-120:]
    if re.search(r'(营业收入|营业总收入|营收|收入)', window):
        return "营业收入同比增长率"
    if re.search(r'(扣非净利润|扣除非经常性损益)', window):
        return "扣非净利润同比增长率"
    if re.search(r'(归母净利润|归属于上市公司股东的净利润|净利润|净利|纯利|盈利)', window):
        return "净利润同比增长率"
    return "同比增长率"
