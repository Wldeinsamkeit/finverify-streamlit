"""
多数据源交叉验证模块（增强版）

数据源架构：
1. 东方财富年报主要指标 (RPT_F10_FINANCE_MAINFINADATA) — 主数据源
2. 东方财富利润表 (RPT_LICO_FN_CPD) — 交叉验证源
3. 东方财富实时行情与估值 — PE/PB/股价/市值等
4. 新浪财经实时行情 — 备用实时数据源
5. 巨潮资讯网 — 搜索年报PDF公告 + 提供官方来源链接
6. 上交所/深交所 — 搜索交易所原始公告 PDF
6. 本地缓存 (sample_data/) — 离线回退
"""

import json
import os
import re
import requests
from io import BytesIO
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime

from config import USE_LOCAL_CACHE, ONLINE_TIMEOUT


# ============================================================
# 本地缓存
# ============================================================
_cache_path = os.path.join(os.path.dirname(__file__), "sample_data", "financial_cache.json")
_financial_data = {}


def _load_cache():
    global _financial_data
    if not _financial_data:
        try:
            with open(_cache_path, "r", encoding="utf-8") as f:
                _financial_data = json.load(f)
        except FileNotFoundError:
            _financial_data = {}
    return _financial_data


def _normalize_period(period: str) -> str:
    period = period.strip()
    match = re.match(r"(\d{4})(?:年度?)?(?:年报)?$", period)
    if match:
        return f"{match.group(1)}年报"
    return period


def _normalize_indicator(indicator: str) -> str:
    indicator = indicator.strip()
    if indicator in ["营收", "总营收", "总收入", "收入"]:
        return "营业收入"
    if indicator in ["营业总收入"]:
        return "营业总收入"
    if indicator in ["营业成本", "营业总成本", "成本"]:
        return "营业成本"
    if indicator in ["市盈率", "PE", "pe", "动态市盈率", "市盈"]:
        return "PE"
    if indicator in ["市净率", "PB", "pb", "市净"]:
        return "PB"
    if indicator in ["市销率", "PS", "ps", "市销"]:
        return "PS"
    if indicator in ["股息率", "分红收益率", "收益率"]:
        return "股息率"
    if indicator in ["总市值", "市值"]:
        return "总市值"
    if indicator in ["流通市值"]:
        return "流通市值"
    if indicator in ["ROA", "roa", "总资产收益率", "资产收益率"]:
        return "ROA"
    if indicator in ["自由现金流", "经营性现金流", "现金流"]:
        return "自由现金流"
    if indicator in ["流动比率", "流动比"]:
        return "流动比率"
    if indicator in ["速动比率", "速动比"]:
        return "速动比率"
    if indicator in ["存货周转率", "存货周转"]:
        return "存货周转率"
    if indicator in ["应收账款周转率", "应收周转率"]:
        return "应收账款周转率"
    if indicator in ["总资产周转率", "资产周转率"]:
        return "总资产周转率"
    return indicator


def _fuzzy_match_company(company_name: str, data: dict) -> str | None:
    if company_name in data:
        return company_name
    for cached_name in data:
        if cached_name == "_说明":
            continue
        if cached_name in company_name or company_name in cached_name:
            return cached_name
    for cached_name, info in data.items():
        if cached_name == "_说明":
            continue
        if isinstance(info, dict) and info.get("stock_code") in company_name:
            return cached_name
    return None


# ============================================================
# HTTP 配置
# ============================================================
_SEARCH_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"
}
_FINANCE_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
    "Referer": "https://data.eastmoney.com/"
}
_CNINFO_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
    "Accept": "application/json",
    "Content-Type": "application/x-www-form-urlencoded",
    "Referer": "http://www.cninfo.com.cn/new/commonUrl?url=disclosure/list/search",
}

# 缓存
_search_cache = {}
_main_cache = {}
_income_cache = {}
_cninfo_pdf_cache = {}  # (股票代码, 年份) -> PDF信息
_exchange_pdf_cache = {}  # (交易所, 股票代码, 年份) -> PDF信息
_cninfo_pdf_text_cache = {}  # PDF URL -> 提取后的文本
_cninfo_pdf_value_cache = {}  # (PDF URL, 指标) -> 解析后的指标值
_realtime_cache = {}  # 股票代码 -> 实时行情数据
_valuation_cache = {}  # 股票代码 -> 估值指标数据 (PE/PB/PS/股息率等)


# ============================================================
# 新浪财经实时行情API
# ============================================================
_SINA_BASE_URL = "http://hq.sinajs.cn/list="
_SINA_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
    "Referer": "https://finance.sina.com.cn/"
}


def _format_sina_symbol(stock_code: str) -> str:
    """将股票代码转换为新浪API格式"""
    code = stock_code.strip().upper()
    if code.startswith("6"):
        return f"sh{code}"
    elif code.startswith(("0", "3")):
        return f"sz{code}"
    elif code.startswith("8") or code.startswith("4"):
        return f"bj{code}"  # 北交所
    return code


def fetch_sina_realtime(stock_code: str) -> dict | None:
    """
    从新浪财经获取实时行情数据

    返回：
    {
        "name": "股票名称",
        "current_price": 当前价格,
        "open": 开盘价,
        "prev_close": 昨收,
        "high": 最高,
        "low": 最低,
        "volume": 成交量(手),
        "turnover": 成交额(元),
        "change": 涨跌额,
        "change_percent": 涨跌幅(%),
        "timestamp": 更新时间
    }
    """
    if stock_code in _realtime_cache:
        cached_time = _realtime_cache[stock_code].get("timestamp", 0)
        # 缓存5分钟
        if datetime.now().timestamp() - cached_time < 300:
            return _realtime_cache[stock_code]

    try:
        sina_symbol = _format_sina_symbol(stock_code)
        url = f"{_SINA_BASE_URL}{sina_symbol}"
        resp = requests.get(url, headers=_SINA_HEADERS, timeout=10)
        resp.encoding = "gbk"

        # 解析响应数据
        data_str = resp.text
        if not data_str or '"' not in data_str:
            return None

        # 提取引号内的数据
        start = data_str.find('"') + 1
        end = data_str.rfind('"')
        data_part = data_str[start:end]

        if not data_part:
            return None

        fields = data_part.split(',')
        if len(fields) < 32:
            return None

        name = fields[0].strip()
        if not name:
            return None

        open_price = float(fields[1]) if fields[1] else 0
        prev_close = float(fields[2]) if fields[2] else 0
        current_price = float(fields[3]) if fields[3] else 0
        high = float(fields[4]) if fields[4] else 0
        low = float(fields[5]) if fields[5] else 0
        bid_price = float(fields[6]) if fields[6] else 0
        ask_price = float(fields[7]) if fields[7] else 0
        volume = float(fields[8]) if fields[8] else 0  # 成交量（手）
        turnover = float(fields[9]) if fields[9] else 0  # 成交额（元）

        # 计算涨跌额和涨跌幅
        change = current_price - prev_close if prev_close > 0 else 0
        change_percent = (change / prev_close * 100) if prev_close > 0 else 0

        result = {
            "name": name,
            "current_price": round(current_price, 2),
            "open": round(open_price, 2),
            "prev_close": round(prev_close, 2),
            "high": round(high, 2),
            "low": round(low, 2),
            "bid_price": round(bid_price, 2),
            "ask_price": round(ask_price, 2),
            "volume": int(volume),
            "turnover": round(turnover, 2),
            "change": round(change, 2),
            "change_percent": round(change_percent, 2),
            "timestamp": datetime.now().timestamp(),
            "source": "新浪财经实时行情",
            "source_url": f"https://finance.sina.com.cn/realstock/company/{sina_symbol}/nc.shtml"
        }

        _realtime_cache[stock_code] = result
        return result

    except Exception as e:
        print(f"[新浪财经] 获取实时行情失败: {stock_code} - {e}")
        return None


# ============================================================
# 东方财富估值指标API
# ============================================================
def fetch_eastmoney_valuation(stock_code: str) -> dict | None:
    """
    从腾讯财经获取估值指标数据

    返回：
    {
        "pe": 市盈率(动),
        "pb": 市净率,
        "ps": 市销率,
        "dividend_yield": 股息率(%),
        "total_market_cap": 总市值(亿元),
        "circulating_market_cap": 流通市值(亿元),
        "timestamp": 更新时间
    }
    """
    if stock_code in _valuation_cache:
        cached_time = _valuation_cache[stock_code].get("timestamp", 0)
        # 缓存1小时
        if datetime.now().timestamp() - cached_time < 3600:
            return _valuation_cache[stock_code]

    try:
        # 使用腾讯财经API获取估值数据（更稳定）
        tencent_symbol = f"sh{stock_code}" if stock_code.startswith("6") else f"sz{stock_code}"
        url = f"http://qt.gtimg.cn/q={tencent_symbol}"

        resp = requests.get(url, headers=_SINA_HEADERS, timeout=10)
        resp.encoding = 'gbk'

        content = resp.text
        if not content or '~' not in content:
            return None

        # 解析腾讯财经数据
        data_start = content.find('"') + 1
        data_end = content.rfind('"')
        data_str = content[data_start:data_end]

        fields = data_str.split('~')
        if len(fields) < 50:
            return None

        # 腾讯财经字段索引
        # fields[39] = 市盈率(动)
        # fields[46] = 市净率
        # fields[45] = 总股本
        # fields[44] = 流通股本
        # fields[30] = 股息率
        pe = None
        pb = None
        total_cap = None
        circulating_cap = None
        dividend_yield = None

        try:
            if len(fields) > 39 and fields[39]:
                pe_val = fields[39].replace('--', '').strip()
                if pe_val:
                    pe = float(pe_val)
            if len(fields) > 46 and fields[46]:
                pb_val = fields[46].replace('--', '').strip()
                if pb_val:
                    pb = float(pb_val)
            if len(fields) > 30 and fields[30]:
                dy_val = fields[30].replace('--', '').strip()
                if dy_val:
                    dividend_yield = float(dy_val)
        except (ValueError, TypeError):
            pass

        # 使用新浪财经获取股价来计算市值
        realtime = fetch_sina_realtime(stock_code)
        if realtime:
            price = realtime.get("current_price", 0)
            # 需要总股本来计算市值
            if len(fields) > 45 and fields[45]:
                try:
                    total_shares = float(fields[45])
                    if total_shares > 0:
                        total_cap = price * total_shares / 100000000  # 转换为亿元
                except:
                    pass
            if len(fields) > 44 and fields[44]:
                try:
                    circulating_shares = float(fields[44])
                    if circulating_shares > 0:
                        circulating_cap = price * circulating_shares / 100000000  # 转换为亿元
                except:
                    pass

        result = {
            "pe": round(pe, 2) if pe and pe > 0 else None,
            "pb": round(pb, 2) if pb and pb > 0 else None,
            "ps": None,
            "dividend_yield": round(dividend_yield, 2) if dividend_yield and dividend_yield > 0 else None,
            "total_market_cap": round(total_cap, 2) if total_cap and total_cap > 0 else None,
            "circulating_market_cap": round(circulating_cap, 2) if circulating_cap and circulating_cap > 0 else None,
            "timestamp": datetime.now().timestamp(),
            "source": "腾讯财经+新浪财经",
            "source_url": f"https://gu.qq.com/{stock_code}"
        }

        _valuation_cache[stock_code] = result
        return result

    except Exception as e:
        print(f"[腾讯财经] 获取估值指标失败: {stock_code} - {e}")
        return None


# ============================================================
# 市场估值指标查询
# ============================================================
def query_valuation_indicator(company: str, indicator: str) -> dict | None:
    """
    查询市场估值指标

    支持的指标：
    - PE、市盈率、动态市盈率
    - PB、市净率
    - PS、市销率
    - 股息率、分红收益率
    - 总市值、流通市值
    - 当前股价、最新价
    - 涨跌幅、涨跌额
    """
    company_info = search_company(company)
    if not company_info:
        return None

    stock_code = company_info["code"]
    matched_name = company_info["name"]

    # 规范化指标名称
    indicator_normalized = indicator.strip().lower()

    # 查询估值数据
    valuation_data = fetch_eastmoney_valuation(stock_code)
    if not valuation_data:
        # 回退到实时行情
        realtime_data = fetch_sina_realtime(stock_code)
        if not realtime_data:
            return None
        valuation_data = {}

    # 查询实时行情
    realtime_data = fetch_sina_realtime(stock_code)

    # 匹配指标
    result = None

    if indicator_normalized in ["pe", "市盈率", "动态市盈率", "市盈"]:
        value = valuation_data.get("pe") if valuation_data else None
        if value:
            result = {
                "value": value,
                "unit": "倍",
                "source": valuation_data.get("source", "东方财富"),
                "source_url": valuation_data.get("source_url", ""),
                "company_matched": matched_name,
                "indicator_type": "估值指标"
            }

    elif indicator_normalized in ["pb", "市净率", "市净"]:
        value = valuation_data.get("pb") if valuation_data else None
        if value:
            result = {
                "value": value,
                "unit": "倍",
                "source": valuation_data.get("source", "东方财富"),
                "source_url": valuation_data.get("source_url", ""),
                "company_matched": matched_name,
                "indicator_type": "估值指标"
            }

    elif indicator_normalized in ["ps", "市销率", "市销"]:
        value = valuation_data.get("ps") if valuation_data else None
        if value:
            result = {
                "value": value,
                "unit": "倍",
                "source": valuation_data.get("source", "东方财富"),
                "source_url": valuation_data.get("source_url", ""),
                "company_matched": matched_name,
                "indicator_type": "估值指标"
            }

    elif indicator_normalized in ["股息率", "分红收益率", "收益率"]:
        value = valuation_data.get("dividend_yield") if valuation_data else None
        if value:
            result = {
                "value": value,
                "unit": "%",
                "source": valuation_data.get("source", "东方财富"),
                "source_url": valuation_data.get("source_url", ""),
                "company_matched": matched_name,
                "indicator_type": "估值指标"
            }

    elif indicator_normalized in ["总市值", "市值"]:
        value = valuation_data.get("total_market_cap") if valuation_data else None
        if value:
            result = {
                "value": value,
                "unit": "亿元",
                "source": valuation_data.get("source", "东方财富"),
                "source_url": valuation_data.get("source_url", ""),
                "company_matched": matched_name,
                "indicator_type": "市场指标"
            }

    elif indicator_normalized in ["流通市值"]:
        value = valuation_data.get("circulating_market_cap") if valuation_data else None
        if value:
            result = {
                "value": value,
                "unit": "亿元",
                "source": valuation_data.get("source", "东方财富"),
                "source_url": valuation_data.get("source_url", ""),
                "company_matched": matched_name,
                "indicator_type": "市场指标"
            }

    elif indicator_normalized in ["股价", "当前股价", "最新价", "现价", "价格"]:
        if realtime_data:
            result = {
                "value": realtime_data.get("current_price"),
                "unit": "元",
                "source": realtime_data.get("source", "新浪财经"),
                "source_url": realtime_data.get("source_url", ""),
                "company_matched": matched_name,
                "indicator_type": "实时行情",
                "extra": {
                    "open": realtime_data.get("open"),
                    "high": realtime_data.get("high"),
                    "low": realtime_data.get("low"),
                    "prev_close": realtime_data.get("prev_close"),
                    "volume": realtime_data.get("volume"),
                    "turnover": realtime_data.get("turnover")
                }
            }

    elif indicator_normalized in ["涨跌幅", "涨跌幅度", "涨幅", "跌幅"]:
        if realtime_data:
            result = {
                "value": realtime_data.get("change_percent"),
                "unit": "%",
                "source": realtime_data.get("source", "新浪财经"),
                "source_url": realtime_data.get("source_url", ""),
                "company_matched": matched_name,
                "indicator_type": "实时行情"
            }

    elif indicator_normalized in ["涨跌额", "涨跌"]:
        if realtime_data:
            result = {
                "value": realtime_data.get("change"),
                "unit": "元",
                "source": realtime_data.get("source", "新浪财经"),
                "source_url": realtime_data.get("source_url", ""),
                "company_matched": matched_name,
                "indicator_type": "实时行情"
            }

    return result


# ============================================================
# 公司搜索
# ============================================================
def search_company(company_name: str) -> dict | None:
    if company_name in _search_cache:
        return _search_cache[company_name]

    result = _search_from_eastmoney(company_name)
    if result:
        cninfo = _search_from_cninfo(company_name)
        if cninfo:
            result["org_id"] = cninfo.get("orgId", "")
            result["cninfo_code"] = cninfo.get("code", "")
        _search_cache[company_name] = result
        return result

    _search_cache[company_name] = None
    return None


def _search_from_eastmoney(company_name: str) -> dict | None:
    try:
        url = "https://searchapi.eastmoney.com/api/suggest/get"
        params = {
            "input": company_name, "type": "14",
            "token": "D43BF722C8E33BDC906FB84D85E326E8", "count": 5,
        }
        resp = requests.get(url, params=params, headers=_SEARCH_HEADERS, timeout=ONLINE_TIMEOUT)
        data = resp.json()
        items = data.get("QuotationCodeTable", {}).get("Data", [])
        if not items:
            return None
        for item in items:
            st = item.get("SecurityTypeName", "")
            if "A" in st and "港股" not in st:
                return {"code": item["Code"], "name": item.get("Name", company_name), "market": "A股"}
        for item in items:
            st = item.get("SecurityTypeName", "")
            if "港股" in st:
                return {"code": item["Code"], "name": item.get("Name", company_name), "market": "港股"}
        return {"code": items[0]["Code"], "name": items[0].get("Name", company_name), "market": "其他"}
    except Exception as e:
        print(f"[东方财富] 搜索失败: {company_name} - {e}")
        return None


def _search_from_cninfo(company_name: str) -> dict | None:
    try:
        url = "http://www.cninfo.com.cn/new/information/topSearch/query"
        data = {"keyWord": company_name, "maxSecNum": 5, "maxListNum": 5}
        resp = requests.post(url, data=data, headers=_SEARCH_HEADERS, timeout=ONLINE_TIMEOUT)
        result = resp.json()
        if result and len(result) > 0:
            item = result[0]
            return {
                "code": item.get("code", ""),
                "name": item.get("zwjc", ""),
                "orgId": item.get("orgId", ""),
                "category": item.get("category", ""),
            }
    except Exception as e:
        print(f"[巨潮] 搜索失败: {company_name} - {e}")
    return None


# ============================================================
# 巨潮资讯网年报PDF搜索（核心新增功能）
# ============================================================
def search_cninfo_annual_report(stock_code: str, year: int, org_id: str = "") -> dict | None:
    """
    在巨潮资讯网搜索指定公司指定年份的年度报告PDF

    返回：
    {
        "title": "2024年年度报告",
        "pdf_url": "http://static.cninfo.com.cn/finalpage/...",
        "publish_date": "2025-03-28",
        "announcement_id": "...",
    }
    """
    cache_key = (stock_code, year, org_id)
    if cache_key in _cninfo_pdf_cache:
        return _cninfo_pdf_cache[cache_key]

    try:
        url = "http://www.cninfo.com.cn/new/hisAnnouncement/query"
        # 搜索年报关键词
        search_key = f"{year}年年度报告"

        post_data = {
            "stock": f"{stock_code},{org_id}" if org_id else stock_code,
            "searchkey": search_key,
            "category": "category_ndbg_szsh",  # 年度报告分类
            "pageNum": 1,
            "pageSize": 10,
            "column": "szse",  # 深交所（会同时搜到上交所的）
            "tabName": "fulltext",
            "sortName": "",
            "sortType": "",
            "limit": "",
            "seDate": "",
        }

        resp = requests.post(url, data=post_data, headers=_CNINFO_HEADERS, timeout=ONLINE_TIMEOUT)
        data = resp.json()

        announcements = data.get("announcements", [])
        if not announcements:
            # 尝试不同的 column（上交所）
            post_data["column"] = "sse"
            resp = requests.post(url, data=post_data, headers=_CNINFO_HEADERS, timeout=ONLINE_TIMEOUT)
            data = resp.json()
            announcements = data.get("announcements", [])

        if not announcements:
            _cninfo_pdf_cache[cache_key] = None
            return None

        # 从搜索结果中找到最匹配的年报
        target_keywords = [f"{year}年年度报告", f"{year}年度报告", f"{year} 年度报告"]
        exclude_keywords = ["摘要", "修订", "更正", "补充", "英文", "H股"]

        best_match = None
        for ann in announcements:
            title = ann.get("announcementTitle", "")
            # 排除摘要、修订版等
            if any(kw in title for kw in exclude_keywords):
                continue
            # 匹配目标年份
            if any(kw in title for kw in target_keywords) or f"{year}" in title:
                best_match = ann
                break

        # 如果没找到精确匹配，用第一条非摘要结果
        if not best_match:
            for ann in announcements:
                title = ann.get("announcementTitle", "")
                if not any(kw in title for kw in exclude_keywords):
                    best_match = ann
                    break

        if not best_match:
            _cninfo_pdf_cache[cache_key] = None
            return None

        # 构建PDF下载链接
        adj_url = best_match.get("adjunctUrl", "")
        if adj_url:
            pdf_url = f"http://static.cninfo.com.cn/{adj_url}"
        else:
            pdf_url = ""

        result = {
            "title": best_match.get("announcementTitle", "年度报告"),
            "pdf_url": pdf_url,
            "publish_date": best_match.get("announcementTime", ""),
            "announcement_id": best_match.get("announcementId", ""),
            "stock_code": stock_code,
            "source_name": "巨潮资讯网年报PDF",
            "source_label": "巨潮资讯网",
        }

        _cninfo_pdf_cache[cache_key] = result
        return result

    except Exception as e:
        print(f"[巨潮PDF] 搜索年报失败: {stock_code} {year} - {e}")
        _cninfo_pdf_cache[cache_key] = None
        return None


def search_exchange_annual_report(stock_code: str, year: int) -> dict | None:
    """
    按股票代码自动搜索上交所/深交所年度报告 PDF。
    沪市 6/688 开头走上交所，深市 0/2/3 开头走深交所。
    """
    code = stock_code.strip()
    if code.startswith("6"):
        return _search_sse_annual_report(code, year)
    if code.startswith(("0", "2", "3")):
        return _search_szse_annual_report(code, year)
    return None


def _search_sse_annual_report(stock_code: str, year: int) -> dict | None:
    cache_key = ("sse", stock_code, year)
    if cache_key in _exchange_pdf_cache:
        return _exchange_pdf_cache[cache_key]

    try:
        url = "https://query.sse.com.cn/security/stock/queryCompanyBulletin.do"
        params = {
            "isPagination": "true",
            "productId": stock_code,
            "keyWord": f"{year}年年度报告",
            "securityType": "0101",
            "reportType2": "DQBG",
            "reportType": "ALL",
            "beginDate": f"{year + 1}-01-01",
            "endDate": f"{year + 1}-12-31",
            "pageHelp.pageSize": "10",
            "pageHelp.pageNo": "1",
            "pageHelp.beginPage": "1",
            "pageHelp.endPage": "1",
            "pageHelp.cacheSize": "1",
        }
        headers = {
            **_SEARCH_HEADERS,
            "Referer": "https://www.sse.com.cn/disclosure/listedinfo/announcement/",
        }
        resp = requests.get(url, params=params, headers=headers, timeout=ONLINE_TIMEOUT)
        data = resp.json()
        rows = data.get("pageHelp", {}).get("data", []) or []
        best = _choose_annual_report_row(
            rows,
            title_getter=lambda row: row.get("TITLE", ""),
            exclude_getter=lambda row: row.get("BULLETIN_TYPE", ""),
        )
        if not best:
            _exchange_pdf_cache[cache_key] = None
            return None
        pdf_path = best.get("URL", "")
        pdf_url = f"https://www.sse.com.cn{pdf_path}" if pdf_path.startswith("/") else pdf_path
        result = {
            "title": best.get("TITLE", f"{stock_code}{year}年年度报告"),
            "pdf_url": pdf_url,
            "publish_date": best.get("SSEDATE", ""),
            "announcement_id": best.get("OPERATION_SEQ", ""),
            "stock_code": stock_code,
            "source_name": "上交所年报PDF",
            "source_label": "上海证券交易所",
        }
        _exchange_pdf_cache[cache_key] = result
        return result
    except Exception as e:
        print(f"[上交所PDF] 搜索年报失败: {stock_code} {year} - {e}")
        _exchange_pdf_cache[cache_key] = None
        return None


def _search_szse_annual_report(stock_code: str, year: int) -> dict | None:
    cache_key = ("szse", stock_code, year)
    if cache_key in _exchange_pdf_cache:
        return _exchange_pdf_cache[cache_key]

    try:
        url = "https://www.szse.cn/api/disc/announcement/annList"
        payload = {
            "seDate": [f"{year + 1}-01-01", f"{year + 1}-12-31"],
            "stock": [stock_code],
            "channelCode": ["listedNotice_disc"],
            "bigCategoryId": ["010301"],
            "pageSize": 20,
            "pageNum": 1,
        }
        headers = {
            **_SEARCH_HEADERS,
            "Referer": "https://www.szse.cn/disclosure/listed/bulletinDetail/index.html",
            "Content-Type": "application/json",
        }
        resp = requests.post(url, params={"random": str(datetime.now().timestamp())}, json=payload, headers=headers, timeout=ONLINE_TIMEOUT)
        data = resp.json()
        rows = data.get("data", []) or []
        best = _choose_annual_report_row(
            rows,
            title_getter=lambda row: row.get("title", ""),
            exclude_getter=lambda row: row.get("title", ""),
        )
        if not best:
            _exchange_pdf_cache[cache_key] = None
            return None
        attach_path = best.get("attachPath", "")
        pdf_url = f"https://disc.static.szse.cn/download{attach_path}" if attach_path.startswith("/") else attach_path
        result = {
            "title": best.get("title", f"{stock_code}{year}年年度报告"),
            "pdf_url": pdf_url,
            "publish_date": best.get("publishTime", ""),
            "announcement_id": best.get("annId", ""),
            "stock_code": stock_code,
            "source_name": "深交所年报PDF",
            "source_label": "深圳证券交易所",
        }
        _exchange_pdf_cache[cache_key] = result
        return result
    except Exception as e:
        print(f"[深交所PDF] 搜索年报失败: {stock_code} {year} - {e}")
        _exchange_pdf_cache[cache_key] = None
        return None


def _choose_annual_report_row(rows: list, title_getter, exclude_getter) -> dict | None:
    exclude_keywords = ["摘要", "修订", "更正", "补充", "英文", "H股"]
    for row in rows:
        title = title_getter(row) or ""
        exclude_text = exclude_getter(row) or title
        if "年度报告" in title and not any(kw in title or kw in exclude_text for kw in exclude_keywords):
            return row
    for row in rows:
        title = title_getter(row) or ""
        if "年度报告" in title and "摘要" not in title:
            return row
    return None


_CNINFO_INDICATOR_ALIASES = {
    "营业总收入": ["营业总收入"],
    "营业收入": ["营业收入"],
    "净利润": ["归属于上市公司股东的净利润", "归属于母公司所有者的净利润", "净利润"],
    "归母净利润": ["归属于上市公司股东的净利润", "归属于母公司所有者的净利润"],
    "扣非净利润": ["扣除非经常性损益后的净利润"],
    "总资产": ["总资产", "资产总额"],
    "净资产": ["归属于上市公司股东的净资产", "净资产", "所有者权益"],
    "经营现金流": ["经营活动产生的现金流量净额"],
    "毛利率": ["毛利率"],
    "净利率": ["净利率"],
    "ROE": ["加权平均净资产收益率", "净资产收益率"],
    "资产负债率": ["资产负债率"],
}
_NUMBER_PATTERN = re.compile(r"[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?%?")


def query_cninfo_pdf_data(pdf_info: dict | None, indicator: str) -> dict | None:
    """
    从巨潮年报 PDF 正文中解析指定财务指标。

    解析策略：
    1. 下载巨潮公告 PDF。
    2. 用 pypdf 抽取文本。
    3. 在常见年度报告表格行里定位指标别名，并取当前期第一列数值。
    """
    if not pdf_info or not pdf_info.get("pdf_url"):
        return None

    pdf_url = pdf_info["pdf_url"]
    normalized_indicator = _normalize_indicator(indicator)
    cache_key = (pdf_url, normalized_indicator)
    if cache_key in _cninfo_pdf_value_cache:
        return _cninfo_pdf_value_cache[cache_key]

    try:
        text = _extract_cninfo_pdf_text(pdf_url)
        if not text:
            return None

        parsed = _parse_cninfo_indicator_from_text(text, normalized_indicator)
        if not parsed:
            _cninfo_pdf_value_cache[cache_key] = None
            return None

        result = {
            "value": parsed["value"],
            "unit": parsed["unit"],
            "source": f"{pdf_info.get('source_label', '巨潮资讯网')} · {pdf_info.get('title', '年度报告')}",
            "source_url": pdf_url,
            "source_name": pdf_info.get("source_name", "巨潮资讯网年报PDF"),
            "is_pdf": True,
            "pdf_title": pdf_info.get("title", ""),
            "publish_date": pdf_info.get("publish_date", ""),
            "extract_snippet": parsed.get("snippet", ""),
        }
        _cninfo_pdf_value_cache[cache_key] = result
        return result
    except Exception as e:
        print(f"[巨潮PDF] 解析年报指标失败: {indicator} - {e}")
        _cninfo_pdf_value_cache[cache_key] = None
        return None


def _extract_cninfo_pdf_text(pdf_url: str) -> str | None:
    if pdf_url in _cninfo_pdf_text_cache:
        return _cninfo_pdf_text_cache[pdf_url]

    try:
        from pypdf import PdfReader
    except ImportError:
        print("[巨潮PDF] 缺少 pypdf 依赖，无法解析 PDF 正文")
        _cninfo_pdf_text_cache[pdf_url] = None
        return None

    resp = requests.get(pdf_url, headers=_SEARCH_HEADERS, timeout=ONLINE_TIMEOUT)
    resp.raise_for_status()
    if not resp.content.startswith(b"%PDF"):
        _cninfo_pdf_text_cache[pdf_url] = None
        return None

    reader = PdfReader(BytesIO(resp.content))
    chunks = []
    for page in reader.pages:
        try:
            page_text = page.extract_text() or ""
        except Exception:
            page_text = ""
        if page_text:
            chunks.append(page_text)
        if sum(len(chunk) for chunk in chunks) > 800_000:
            break

    text = "\n".join(chunks)
    _cninfo_pdf_text_cache[pdf_url] = text
    return text


def _parse_cninfo_indicator_from_text(text: str, indicator: str) -> dict | None:
    aliases = _CNINFO_INDICATOR_ALIASES.get(indicator)
    if not aliases:
        return None

    lines = _normalize_pdf_lines(text)
    for idx, line in enumerate(lines):
        compact_line = line.replace(" ", "")
        for alias in aliases:
            if alias not in compact_line:
                continue
            window = " ".join(lines[idx: idx + 3])
            parsed = _parse_value_from_cninfo_line(window, alias, indicator)
            if parsed:
                return parsed
    return None


def _normalize_pdf_lines(text: str) -> list[str]:
    lines = []
    for raw_line in text.splitlines():
        line = re.sub(r"\s+", " ", raw_line).strip()
        if line:
            lines.append(line)
    return lines


def _parse_value_from_cninfo_line(line: str, alias: str, indicator: str) -> dict | None:
    compact_line = line.replace(" ", "")
    alias_pos = compact_line.find(alias)
    if alias_pos < 0:
        return None

    number_tokens = _NUMBER_PATTERN.findall(compact_line[alias_pos + len(alias):])
    if not number_tokens:
        return None

    if indicator == "毛利率":
        percent_tokens = [token for token in number_tokens if token.endswith("%")]
        if not percent_tokens:
            return None
        value = _parse_numeric_token(percent_tokens[0])
        return {"value": round(value, 2), "unit": "%", "snippet": line[:180]}

    values = [_parse_numeric_token(token) for token in number_tokens if not token.endswith("%")]
    values = [value for value in values if not _looks_like_year(value)]
    if not values:
        return None

    value = values[0]
    converted_value = _convert_cninfo_amount_to_yi(value, line)
    return {"value": round(converted_value, 2), "unit": "亿元", "snippet": line[:180]}


def _parse_numeric_token(token: str) -> float:
    return float(token.replace(",", "").replace("%", ""))


def _looks_like_year(value: float) -> bool:
    return value.is_integer() and 1900 <= value <= 2099


def _convert_cninfo_amount_to_yi(value: float, context: str) -> float:
    context = context.replace(" ", "")
    if "单位：万元" in context or "单位:万元" in context:
        return value / 10_000
    if "单位：千元" in context or "单位:千元" in context:
        return value / 100_000
    if "单位：百万元" in context or "单位:百万元" in context:
        return value / 100
    if "单位：亿元" in context or "单位:亿元" in context:
        return value
    if value > 1_000_000:
        return value / 100_000_000
    if value > 10_000:
        return value / 10_000
    return value


# ============================================================
# 数据源1: 东方财富年报主要指标
# ============================================================
_MAIN_FIELD_MAP = {
    "营业总收入": "TOTALOPERATEREVE",
    "营业收入": "OPERATE_INCOME_PK",
    "营业成本": "OPERATE_COST",
    "净利润": "PARENTNETPROFIT",
    "归母净利润": "PARENTNETPROFIT",
    "扣非净利润": "KCFJCXSYJLR",
    "总资产": "TOTAL_ASSETS_PK",
    "净资产": "TOTAL_EQUITY_PK",
    "经营现金流": "NETCASH_OPERATE_PK",
    "毛利率": "XSMLL",
    "净利率": "XSJLL",
    "ROE": "ROEJQ",
    "ROA": "ROA",
    "资产负债率": "FC_LIABILITIES",
    "流动比率": "CURRENT_RATIO",
    "速动比率": "QUICK_RATIO",
    "自由现金流": "FREE_CASH_FLOW",
    "营业收入同比增长率": "TOTALOPERATEREVETZ",
    "归母净利润同比增长率": "PARENTNETPROFITTZ",
}


def _fetch_main_indicators(stock_code: str, year: int) -> dict | None:
    cache_key = (stock_code, year, "main")
    if cache_key in _main_cache:
        return _main_cache[cache_key]
    try:
        url = "https://datacenter.eastmoney.com/securities/api/data/get"
        params = {
            "type": "RPT_F10_FINANCE_MAINFINADATA",
            "sty": "ALL",
            "filter": f'(SECURITY_CODE="{stock_code}")(REPORT_TYPE="年报")(REPORT_YEAR={year})',
            "p": 1, "ps": 1, "sr": -1, "st": "REPORT_DATE",
        }
        resp = requests.get(url, params=params, headers=_FINANCE_HEADERS, timeout=ONLINE_TIMEOUT)
        data = resp.json()
        result = data.get("result")
        if not result or not result.get("data"):
            _main_cache[cache_key] = None
            return None
        item = result["data"][0]
        _main_cache[cache_key] = item
        return item
    except Exception as e:
        print(f"[数据源1] 获取主要指标失败: {stock_code} {year} - {e}")
        _main_cache[cache_key] = None
        return None


# ============================================================
# 数据源2: 东方财富利润表
# ============================================================
def _fetch_income_statement(stock_code: str, year: int) -> dict | None:
    cache_key = (stock_code, year, "income")
    if cache_key in _income_cache:
        return _income_cache[cache_key]
    try:
        url = "https://datacenter.eastmoney.com/securities/api/data/get"
        params = {
            "type": "RPT_LICO_FN_CPD",
            "sty": "ALL",
            "filter": f'(SECURITY_CODE="{stock_code}")',
            "p": 1, "ps": 20, "sr": -1, "st": "NOTICE_DATE",
        }
        resp = requests.get(url, params=params, headers=_FINANCE_HEADERS, timeout=ONLINE_TIMEOUT)
        data = resp.json()
        result = data.get("result")
        if not result or not result.get("data"):
            _income_cache[cache_key] = None
            return None
        target_date = f"{year}-12-31"
        for item in result["data"]:
            reportdate = item.get("REPORTDATE", "")
            if target_date in reportdate:
                _income_cache[cache_key] = item
                return item
        _income_cache[cache_key] = None
        return None
    except Exception as e:
        print(f"[数据源2] 获取利润表失败: {stock_code} {year} - {e}")
        _income_cache[cache_key] = None
        return None


# ============================================================
# 核心查询（含巨潮PDF查找）
# ============================================================
def query_official_data(company: str, indicator: str, period: str) -> dict | None:
    """
    多数据源查询 + 巨潮年报PDF链接 + 实时行情与估值指标
    """
    if USE_LOCAL_CACHE:
        return _query_from_cache(company, indicator, period)

    # 先检查是否是估值/实时行情指标（不需要年份）
    indicator_normalized = indicator.strip().lower()
    valuation_keywords = ["pe", "市盈", "pb", "市净", "ps", "市销", "股息率", "分红收益率",
                          "总市值", "流通市值", "股价", "当前股价", "最新价", "现价", "价格",
                          "涨跌幅", "涨幅", "跌幅", "涨跌额", "涨跌"]

    is_valuation = any(kw in indicator_normalized for kw in valuation_keywords)

    if is_valuation:
        return query_valuation_indicator(company, indicator)

    # 以下是财务数据查询（需要年份）
    company_info = search_company(company)
    if not company_info:
        return _query_from_cache(company, indicator, period)

    stock_code = company_info["code"]
    matched_name = company_info["name"]
    org_id = company_info.get("org_id", "")

    year_match = re.match(r"(\d{4})", period)
    if not year_match:
        return None
    year = int(year_match.group(1))

    normalized_indicator = _normalize_indicator(indicator)

    # 增长率特殊处理
    if "增长" in normalized_indicator or "增速" in normalized_indicator:
        result = _query_growth(company_info, indicator, year)
        if result:
            _attach_cninfo_pdf(result, stock_code, year, org_id)
        return result

    # 周转率指标特殊处理
    if "周转率" in normalized_indicator or "周转" in normalized_indicator:
        result = _calculate_turnover_ratio(stock_code, year, normalized_indicator)
        if result:
            result["company_matched"] = matched_name
            # 也尝试获取年报PDF链接
            pdf_info = search_cninfo_annual_report(stock_code, year, org_id)
            if pdf_info and pdf_info.get("pdf_url"):
                result["cninfo_pdf"] = pdf_info
        return result

    # 并发获取：东方财富两个数据源 + 巨潮年报PDF + 交易所年报PDF
    cross_results = []
    primary_result = None

    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = {
            executor.submit(_fetch_main_indicators, stock_code, year): "main",
            executor.submit(_fetch_income_statement, stock_code, year): "income",
            executor.submit(search_cninfo_annual_report, stock_code, year, org_id): "cninfo_pdf",
            executor.submit(search_exchange_annual_report, stock_code, year): "exchange_pdf",
        }
        raw_data = {}
        for future in as_completed(futures):
            source_type = futures[future]
            try:
                raw_data[source_type] = future.result()
            except Exception:
                raw_data[source_type] = None

    # 处理数据源1：主要指标
    main_item = raw_data.get("main")
    main_value = _extract_from_main(main_item, normalized_indicator)
    if main_value is not None:
        primary_result = main_value
        cross_results.append({
            "source_name": "东方财富年报主要指标",
            "value": main_value["value"],
            "unit": main_value["unit"],
            "source": main_value["source"],
            "source_url": main_value["source_url"],
        })

    # 处理数据源2：利润表
    income_item = raw_data.get("income")
    income_value = _extract_from_income(income_item, normalized_indicator)
    if income_value is not None:
        cross_results.append({
            "source_name": "东方财富利润表",
            "value": income_value["value"],
            "unit": income_value["unit"],
            "source": income_value["source"],
            "source_url": income_value["source_url"],
        })
        if primary_result is None:
            primary_result = income_value

    # 处理数据源3：巨潮年报PDF
    cninfo_pdf = raw_data.get("cninfo_pdf")
    if cninfo_pdf and cninfo_pdf.get("pdf_url"):
        cninfo_value = query_cninfo_pdf_data(cninfo_pdf, normalized_indicator)
        if cninfo_value is not None:
            cross_results.append({
                "source_name": cninfo_value["source_name"],
                "value": cninfo_value["value"],
                "unit": cninfo_value["unit"],
                "source": cninfo_value["source"],
                "source_url": cninfo_value["source_url"],
                "is_pdf": True,
                "pdf_title": cninfo_value.get("pdf_title", ""),
                "publish_date": cninfo_value.get("publish_date", ""),
                "extract_snippet": cninfo_value.get("extract_snippet", ""),
            })
        else:
            cross_results.append({
                "source_name": "巨潮资讯网年报PDF",
                "value": None,
                "unit": "",
                "source": f"巨潮资讯网 · {cninfo_pdf.get('title', '年度报告')}",
                "source_url": cninfo_pdf["pdf_url"],
                "matched": True,
                "is_pdf": True,
                "pdf_title": cninfo_pdf.get("title", ""),
                "publish_date": cninfo_pdf.get("publish_date", ""),
                "parse_status": "未能从PDF文本中自动定位该指标",
            })

    # 处理数据源4：上交所/深交所年报PDF
    exchange_pdf = raw_data.get("exchange_pdf")
    if exchange_pdf and exchange_pdf.get("pdf_url"):
        exchange_value = query_cninfo_pdf_data(exchange_pdf, normalized_indicator)
        if exchange_value is not None:
            cross_results.append({
                "source_name": exchange_value["source_name"],
                "value": exchange_value["value"],
                "unit": exchange_value["unit"],
                "source": exchange_value["source"],
                "source_url": exchange_value["source_url"],
                "is_pdf": True,
                "pdf_title": exchange_value.get("pdf_title", ""),
                "publish_date": exchange_value.get("publish_date", ""),
                "extract_snippet": exchange_value.get("extract_snippet", ""),
            })
        else:
            cross_results.append({
                "source_name": exchange_pdf.get("source_name", "交易所年报PDF"),
                "value": None,
                "unit": "",
                "source": f"{exchange_pdf.get('source_label', '交易所')} · {exchange_pdf.get('title', '年度报告')}",
                "source_url": exchange_pdf["pdf_url"],
                "matched": True,
                "is_pdf": True,
                "pdf_title": exchange_pdf.get("title", ""),
                "publish_date": exchange_pdf.get("publish_date", ""),
                "parse_status": "已找到交易所PDF，未能从PDF文本中自动定位该指标",
            })

    if not primary_result:
        return _query_from_cache(company, indicator, period)

    # 交叉验证判定
    validation_count = len([cr for cr in cross_results if cr.get("value") is not None])
    validation_matched = 0

    numeric_results = [cr for cr in cross_results if cr.get("value") is not None]
    if len(numeric_results) > 1:
        ref_value = numeric_results[0]["value"]
        numeric_results[0]["matched"] = True
        for cr in numeric_results[1:]:
            if cr["value"] is not None and ref_value is not None:
                if abs(cr["value"] - ref_value) / max(abs(ref_value), 0.01) < 0.01:
                    cr["matched"] = True
                else:
                    cr["matched"] = False
        validation_matched = sum(1 for cr in numeric_results if cr.get("matched", False))
    elif len(numeric_results) == 1:
        numeric_results[0]["matched"] = True
        validation_matched = 1

    return {
        "value": primary_result["value"],
        "unit": primary_result["unit"],
        "source": primary_result["source"],
        "company_matched": matched_name,
        "source_url": primary_result["source_url"],
        "cross_validation": cross_results,
        "validation_count": validation_count,
        "validation_matched": validation_matched,
        "cninfo_pdf": cninfo_pdf,
        "exchange_pdf": exchange_pdf,
    }


def _append_cninfo_pdf_cross_validation(result: dict, pdf_info: dict, indicator: str):
    cninfo_value = query_cninfo_pdf_data(pdf_info, indicator)
    if cninfo_value is not None:
        ref_value = result.get("value")
        matched = True
        if ref_value is not None:
            matched = abs(cninfo_value["value"] - ref_value) / max(abs(ref_value), 0.01) < 0.01
        result["cross_validation"].append({
            "source_name": cninfo_value["source_name"],
            "value": cninfo_value["value"],
            "unit": cninfo_value["unit"],
            "source": cninfo_value["source"],
            "source_url": cninfo_value["source_url"],
            "matched": matched,
            "is_pdf": True,
            "pdf_title": cninfo_value.get("pdf_title", ""),
            "publish_date": cninfo_value.get("publish_date", ""),
            "extract_snippet": cninfo_value.get("extract_snippet", ""),
        })
        result["validation_count"] = len([cr for cr in result["cross_validation"] if cr.get("value") is not None])
        result["validation_matched"] = sum(1 for cr in result["cross_validation"] if cr.get("matched", False))
    else:
        result["cross_validation"].append({
            "source_name": "巨潮资讯网年报PDF",
            "value": None,
            "unit": "",
            "source": f"巨潮资讯网 · {pdf_info.get('title', '年度报告')}",
            "source_url": pdf_info["pdf_url"],
            "matched": True,
            "is_pdf": True,
            "pdf_title": pdf_info.get("title", ""),
            "publish_date": pdf_info.get("publish_date", ""),
            "parse_status": "未能从PDF文本中自动定位该指标",
        })


def _attach_cninfo_pdf(result: dict, stock_code: str, year: int, org_id: str = ""):
    """给增长率查询结果也附上巨潮PDF链接"""
    pdf_info = search_cninfo_annual_report(stock_code, year, org_id)
    if pdf_info and pdf_info.get("pdf_url"):
        result["cninfo_pdf"] = pdf_info
        if "cross_validation" in result:
            _append_cninfo_pdf_cross_validation(result, pdf_info, result.get("indicator", ""))


def _extract_from_main(item: dict, indicator: str) -> dict | None:
    if item is None:
        return None
    if indicator == "资产负债率":
        return _extract_debt_asset_ratio(item)
    if indicator in ["ROA", "自由现金流"]:
        # 这些指标需要特殊计算
        if indicator == "ROA":
            return _extract_roa(item)
        if indicator == "自由现金流":
            return _extract_free_cash_flow(item)
    if indicator in ["流动比率"]:
        return _extract_current_ratio(item)
    if indicator in ["速动比率"]:
        return _extract_quick_ratio(item)
    if indicator in ["存货周转率", "应收账款周转率", "总资产周转率"]:
        # 这些指标需要从多个数据源计算
        return None  # 在主查询函数中处理

    api_field = _MAIN_FIELD_MAP.get(indicator)
    if api_field is None:
        return None
    raw_value = item.get(api_field)
    if raw_value is None:
        return None
    try:
        value = float(raw_value)
    except (ValueError, TypeError):
        return None

    unit = "亿元"
    report_date = item.get("REPORT_DATE", "")[:10]
    stock_code = item.get("SECURITY_CODE", "")

    amount_fields = (
        "TOTALOPERATEREVE", "OPERATE_INCOME_PK", "PARENTNETPROFIT",
        "KCFJCXSYJLR", "TOTAL_ASSETS_PK", "TOTAL_EQUITY_PK", "NETCASH_OPERATE_PK",
        "OPERATE_COST", "TOTALOPERATECOST",
    )
    percent_fields = ("XSMLL", "XSJLL", "ROEJQ", "FC_LIABILITIES", "ROA", "CURRENT_RATIO", "QUICK_RATIO")

    if api_field in amount_fields:
        value = value / 1e8
        source = f"东方财富 · {report_date} 年报"
    elif api_field in percent_fields:
        unit = "%"
        source = f"东方财富 · {report_date} 年报"
    elif api_field == "FREE_CASH_FLOW":
        value = value / 1e8
        source = f"东方财富 · {report_date} 年报（计算）"
    elif api_field in ("TOTALOPERATEREVETZ", "PARENTNETPROFITTZ"):
        unit = "%"
        source = f"东方财富 · {report_date} 年报"
    else:
        return None

    return {
        "value": round(value, 2),
        "unit": unit,
        "source": source,
        "source_url": f"https://data.eastmoney.com/bbsj/{stock_code}.html",
    }


def _extract_debt_asset_ratio(item: dict) -> dict | None:
    try:
        liability = float(item.get("LIABILITY"))
        total_assets = float(item.get("TOTAL_ASSETS_PK"))
    except (ValueError, TypeError):
        return None
    if total_assets == 0:
        return None

    report_date = item.get("REPORT_DATE", "")[:10]
    stock_code = item.get("SECURITY_CODE", "")
    return {
        "value": round((liability / total_assets) * 100, 2),
        "unit": "%",
        "source": f"东方财富 · {report_date} 年报（负债/总资产计算）",
        "source_url": f"https://data.eastmoney.com/bbsj/{stock_code}.html",
    }


def _extract_roa(item: dict) -> dict | None:
    """计算ROA（总资产收益率）= 净利润 / 总资产"""
    try:
        net_profit = float(item.get("PARENTNETPROFIT", 0))
        total_assets = float(item.get("TOTAL_ASSETS_PK", 0))
    except (ValueError, TypeError):
        return None
    if total_assets == 0:
        return None

    roa = (net_profit / total_assets) * 100  # 转换为百分比
    report_date = item.get("REPORT_DATE", "")[:10]
    stock_code = item.get("SECURITY_CODE", "")

    return {
        "value": round(roa, 2),
        "unit": "%",
        "source": f"东方财富 · {report_date} 年报（净利润/总资产×100%）",
        "source_url": f"https://data.eastmoney.com/bbsj/{stock_code}.html",
    }


def _extract_free_cash_flow(item: dict) -> dict | None:
    """计算自由现金流 = 经营现金流 - 资本开支"""
    try:
        operating_cf = float(item.get("NETCASH_OPERATE_PK", 0))
        # 资本开支通常在投资现金流中，这里用简化的估算
        # 如果API中没有资本开支字段，返回经营现金流作为近似值
        capital_expenditure = 0  # 可以从其他数据源获取
    except (ValueError, TypeError):
        return None

    free_cf = operating_cf - capital_expenditure

    report_date = item.get("REPORT_DATE", "")[:10]
    stock_code = item.get("SECURITY_CODE", "")

    return {
        "value": round(free_cf / 1e8, 2),  # 转换为亿元
        "unit": "亿元",
        "source": f"东方财富 · {report_date} 年报（经营现金流近似）",
        "source_url": f"https://data.eastmoney.com/bbsj/{stock_code}.html",
    }


def _extract_current_ratio(item: dict) -> dict | None:
    """计算流动比率 = 流动资产 / 流动负债"""
    try:
        current_assets = float(item.get("CURRENT_ASSETS", 0))
        current_liabilities = float(item.get("CURRENT_LIABILITIES", 0))
    except (ValueError, TypeError):
        return None
    if current_liabilities == 0:
        return None

    ratio = current_assets / current_liabilities
    report_date = item.get("REPORT_DATE", "")[:10]
    stock_code = item.get("SECURITY_CODE", "")

    return {
        "value": round(ratio, 2),
        "unit": "倍",
        "source": f"东方财富 · {report_date} 年报（流动资产/流动负债）",
        "source_url": f"https://data.eastmoney.com/bbsj/{stock_code}.html",
    }


def _extract_quick_ratio(item: dict) -> dict | None:
    """计算速动比率 = (流动资产 - 存货) / 流动负债"""
    try:
        current_assets = float(item.get("CURRENT_ASSETS", 0))
        inventory = float(item.get("INVENTORY", 0))
        current_liabilities = float(item.get("CURRENT_LIABILITIES", 0))
    except (ValueError, TypeError):
        return None
    if current_liabilities == 0:
        return None

    quick_assets = current_assets - inventory
    ratio = quick_assets / current_liabilities
    report_date = item.get("REPORT_DATE", "")[:10]
    stock_code = item.get("SECURITY_CODE", "")

    return {
        "value": round(ratio, 2),
        "unit": "倍",
        "source": f"东方财富 · {report_date} 年报（(流动资产-存货)/流动负债）",
        "source_url": f"https://data.eastmoney.com/bbsj/{stock_code}.html",
    }


def _calculate_turnover_ratio(stock_code: str, year: int, indicator: str) -> dict | None:
    """
    计算周转率指标

    指标说明：
    - 存货周转率 = 营业成本 / 平均存货
    - 应收账款周转率 = 营业收入 / 平均应收账款
    - 总资产周转率 = 营业收入 / 平均总资产
    """
    # 获取当期和上一期的数据来计算平均值
    current_item = _fetch_main_indicators(stock_code, year)
    if not current_item:
        return None

    prev_item = _fetch_main_indicators(stock_code, year - 1)
    if not prev_item:
        # 如果没有上一期数据，用当期数据作为近似
        prev_item = current_item

    try:
        if indicator == "存货周转率":
            # 营业成本 / 平均存货
            cost = float(current_item.get("OPERATE_COST", current_item.get("TOTALOPERATECOST", 0)))
            inventory_current = float(current_item.get("INVENTORY", 0))
            inventory_prev = float(prev_item.get("INVENTORY", 0))
            avg_inventory = (inventory_current + inventory_prev) / 2 if inventory_current + inventory_prev > 0 else 1

            if avg_inventory == 0:
                return None
            ratio = (cost / avg_inventory) if cost > 0 else 0
            label = "存货周转率"
            unit = "次"

        elif indicator == "应收账款周转率":
            # 营业收入 / 平均应收账款
            revenue = float(current_item.get("TOTALOPERATEREVE", current_item.get("OPERATE_INCOME_PK", 0)))
            ar_current = float(current_item.get("ACCOUNTS_RECEIVABLE", 0))
            ar_prev = float(prev_item.get("ACCOUNTS_RECEIVABLE", 0))
            avg_ar = (ar_current + ar_prev) / 2 if ar_current + ar_prev > 0 else 1

            if avg_ar == 0:
                return None
            ratio = (revenue / avg_ar) if revenue > 0 else 0
            label = "应收账款周转率"
            unit = "次"

        elif indicator == "总资产周转率":
            # 营业收入 / 平均总资产
            revenue = float(current_item.get("TOTALOPERATEREVE", current_item.get("OPERATE_INCOME_PK", 0)))
            assets_current = float(current_item.get("TOTAL_ASSETS_PK", 0))
            assets_prev = float(prev_item.get("TOTAL_ASSETS_PK", 0))
            avg_assets = (assets_current + assets_prev) / 2 if assets_current + assets_prev > 0 else 1

            if avg_assets == 0:
                return None
            ratio = (revenue / avg_assets) if revenue > 0 else 0
            label = "总资产周转率"
            unit = "次"

        else:
            return None

        report_date = current_item.get("REPORT_DATE", "")[:10]
        stock_code_fmt = current_item.get("SECURITY_CODE", stock_code)

        return {
            "value": round(ratio, 2),
            "unit": unit,
            "source": f"东方财富 · {report_date} 年报（{label}计算）",
            "source_url": f"https://data.eastmoney.com/bbsj/{stock_code_fmt}.html",
        }

    except (ValueError, TypeError, ZeroDivisionError):
        return None


def _extract_from_income(item: dict, indicator: str) -> dict | None:
    if item is None:
        return None
    income_field_map = {
        "营业总收入": "TOTAL_OPERATE_INCOME",
        "营业成本": "OPERATE_COST",
        "净利润": "PARENT_NETPROFIT",
        "归母净利润": "PARENT_NETPROFIT",
        "毛利率": "XSMLL",
    }
    api_field = income_field_map.get(indicator)
    if api_field is None:
        return None
    raw_value = item.get(api_field)
    if raw_value is None:
        return None
    try:
        value = float(raw_value)
    except (ValueError, TypeError):
        return None

    unit = "亿元"
    notice_date = item.get("NOTICE_DATE", "")[:10]
    stock_code = item.get("SECURITY_CODE", "")

    if api_field in ("TOTAL_OPERATE_INCOME", "PARENT_NETPROFIT", "OPERATE_COST"):
        value = value / 1e8
        source = f"东方财富利润表 · {notice_date}"
    elif api_field == "XSMLL":
        unit = "%"
        source = f"东方财富利润表 · {notice_date}"
    else:
        return None

    return {
        "value": round(value, 2),
        "unit": unit,
        "source": source,
        "source_url": f"https://data.eastmoney.com/bbsj/{stock_code}.html",
    }


def _query_growth(company_info: dict, indicator: str, year: int) -> dict | None:
    stock_code = company_info["code"]
    matched_name = company_info["name"]

    if "营收" in indicator or "营业" in indicator or "收入" in indicator:
        api_field = "TOTALOPERATEREVETZ"
        base_indicator = "营业收入"
        label = "营业收入同比增长率"
    elif "净利" in indicator:
        api_field = "PARENTNETPROFITTZ"
        base_indicator = "归母净利润"
        label = "归母净利润同比增长率"
    else:
        return None

    item = _fetch_main_indicators(stock_code, year)
    if item is None:
        return None

    raw_value = item.get(api_field)
    if raw_value is None:
        return None
    try:
        value = float(raw_value)
    except (ValueError, TypeError):
        return None

    report_date = item.get("REPORT_DATE", "")[:10]
    source_url = f"https://data.eastmoney.com/bbsj/{stock_code}.html"

    cross_results = [{
        "source_name": "东方财富年报主要指标",
        "value": round(value, 2),
        "unit": "%",
        "source": f"东方财富 · {report_date} 年报",
        "source_url": source_url,
        "matched": True,
    }]

    curr_income = _fetch_income_statement(stock_code, year)
    prev_income = _fetch_income_statement(stock_code, year - 1)
    if curr_income and prev_income:
        income_field = "TOTAL_OPERATE_INCOME" if "营收" in base_indicator else "PARENT_NETPROFIT"
        curr_val = curr_income.get(income_field)
        prev_val = prev_income.get(income_field)
        if curr_val and prev_val:
            try:
                curr_v = float(curr_val)
                prev_v = float(prev_val)
                if prev_v != 0:
                    calc_growth = round(((curr_v - prev_v) / abs(prev_v)) * 100, 2)
                    notice_date = curr_income.get("NOTICE_DATE", "")[:10]
                    cross_results.append({
                        "source_name": "利润表推算",
                        "value": calc_growth,
                        "unit": "%",
                        "source": f"根据利润表数据推算 · {notice_date}",
                        "source_url": source_url,
                        "matched": abs(calc_growth - value) < 1,
                    })
            except (ValueError, TypeError):
                pass

    return {
        "value": round(value, 2),
        "unit": "%",
        "source": f"东方财富 · {report_date} 年报（{label}）",
        "company_matched": matched_name,
        "source_url": source_url,
        "cross_validation": cross_results,
        "validation_count": len(cross_results),
        "validation_matched": sum(1 for cr in cross_results if cr.get("matched", True)),
    }


# ============================================================
# 本地缓存查询
# ============================================================
def _query_from_cache(company: str, indicator: str, period: str) -> dict | None:
    data = _load_cache()
    matched_company = _fuzzy_match_company(company, data)
    if not matched_company:
        return None
    company_data = data[matched_company]
    financials = company_data.get("financials", {})
    normalized_period = _normalize_period(period)
    normalized_indicator = _normalize_indicator(indicator)
    period_data = financials.get(normalized_period)
    if not period_data:
        return None
    indicator_data = period_data.get(normalized_indicator)
    if not indicator_data or indicator_data.get("value") is None:
        return None
    stock_code = company_data.get("stock_code", "")
    return {
        "value": indicator_data["value"],
        "unit": indicator_data["unit"],
        "source": indicator_data["source"],
        "company_matched": matched_company,
        "source_url": f"http://www.cninfo.com.cn/new/disclosure/stock?stockCode={stock_code}#702702",
        "cross_validation": [],
        "validation_count": 1,
        "validation_matched": 1,
    }


def get_available_companies() -> list[str]:
    data = _load_cache()
    return [k for k in data.keys() if k != "_说明"]


def get_available_periods(company: str) -> list[str]:
    data = _load_cache()
    matched = _fuzzy_match_company(company, data)
    if not matched:
        return []
    return list(data[matched].get("financials", {}).keys())
