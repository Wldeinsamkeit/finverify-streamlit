# 数鉴云 —— 金融信息交叉验证工具
# Streamlit 主界面 v2.1 (修复渲染问题)

import streamlit as st
import streamlit.components.v1 as components
import json
import time
import re
import random
from pathlib import Path
import plotly.graph_objects as go

try:
    import extractor
    from claim_parser import parse_claims_fallback
    from extractor import extract_claims
    from comparator import verify_all_claims, STATUS_MATCH, STATUS_MISMATCH, STATUS_NOT_FOUND
    from evidence_locator import build_eastmoney_evidence, locate_cninfo_pdf_evidence
    from config import (
        ENABLE_ACCUMULATION_CACHE,
        ENABLE_AI_EXTRACTION,
        ENABLE_LOGIC_CHECKS,
        ENABLE_MISLEADING_CHECK,
        ENABLE_TREND_CHECKS,
        ENABLE_USER_FEEDBACK,
        LLM_PROVIDER_NAME,
        VERIFICATION_CACHE_TTL_DAYS,
    )
    from feedback_store import create_run, get_feedback_summary, init_feedback_db, save_claim_feedback
    from logic_checker import run_logic_checks
    from misleading_checker import run_misleading_check
    from trend_checker import run_trend_checks
    from verification_cache import (
        get_cache_stats,
        get_cached_analysis_by_claims,
        get_cached_analysis_by_text,
        init_verification_cache,
        save_analysis_cache,
    )
except ImportError as exc:
    st.error(f"应用启动依赖加载失败：{exc}")
    st.stop()


EXAMPLE_TEXT = """根据最新年报数据，比亚迪2024年实现营业收入7771.02亿元，同比增长29%，净利润达到402.54亿元，展现了强劲的增长势头。

与此同时，贵州茅台2024年营业收入为1741.44亿元，归母净利润857.21亿元，毛利率高达92.1%，延续了白酒龙头的稳健表现。

新能源赛道方面，宁德时代2024年营业收入为3620亿元，归母净利润501.69亿元，毛利率维持在26.53%的较高水平。

地产行业持续承压，万科A 2024年实现营业收入3400亿元，净利润亏损约200亿元。"""

# ============================================================
# 页面配置
# ============================================================
st.set_page_config(page_title="数鉴云 | FinVerify", page_icon="🔍", layout="wide", initial_sidebar_state="expanded")

# ============================================================
# 全局样式（仅 Streamlit 原生组件用）
# ============================================================
st.markdown("""
<style>
    .stApp { background: #0a0a0f; }
    .stButton > button {
        background: linear-gradient(135deg, #00d4aa 0%, #00b4d8 100%) !important;
        color: #0a0a0f !important; border: none !important; border-radius: 8px !important;
        padding: 12px 32px !important; font-size: 15px !important; font-weight: 600 !important;
    }
    .stButton > button:hover { box-shadow: 0 0 24px rgba(0,212,170,0.4) !important; }
    .stTextArea textarea {
        background-color: #12121a !important; color: #e8e8f0 !important;
        border: 1px solid #2a2a40 !important; border-radius: 8px !important; font-size: 15px !important;
    }
    .stTextArea textarea:focus { border-color: #00d4aa !important; box-shadow: 0 0 12px rgba(0,212,170,0.15) !important; }
    hr { border-color: #1e1e30 !important; }
    section[data-testid="stSidebar"] { background-color: #0e0e16 !important; border-right: 1px solid #1e1e30 !important; }
    section[data-testid="stSidebar"] * { color: #c8c8d8 !important; }
</style>
""", unsafe_allow_html=True)

if 'page' not in st.session_state:
    st.session_state.page = 'welcome'
if ENABLE_USER_FEEDBACK:
    init_feedback_db()
if ENABLE_ACCUMULATION_CACHE:
    init_verification_cache()


def render_html(html: str, height: int | None = None, scrolling: bool = False) -> None:
    if hasattr(st, "html"):
        st.html(html)
    else:
        components.html(html, height=height, scrolling=scrolling)


def render_evidence_panel(result: dict, index: int):
    claim = result.get("claim", {})
    eastmoney_rows = build_eastmoney_evidence(result)
    pdf_rows = [item for item in result.get("cross_validation", []) or [] if item.get("is_pdf")]
    if not eastmoney_rows and not pdf_rows:
        return

    company = claim.get("company", "?")
    period = claim.get("period", "?")
    indicator = claim.get("indicator", "?")
    claimed_value = claim.get("claimed_value", "?")
    official_value = result.get("official_value")
    official_unit = result.get("official_unit", "")
    status_text = result.get("status", "未知")
    status_color = "#00d4aa" if status_text == STATUS_MATCH else ("#ff9f43" if status_text == STATUS_MISMATCH else "#8a8aa8")

    st.markdown(f"""
    <style>
        .evidence-panel {{
            background:#0f0f18;
            border:1px solid #24243a;
            border-left:4px solid {status_color};
            border-radius:8px;
            padding:16px 18px;
            margin:8px 0 18px;
        }}
        .evidence-panel .row {{
            color:#d8d8e8;
            font-size:14px;
            line-height:1.8;
        }}
        .evidence-panel .label {{
            color:#7c7c96;
            display:inline-block;
            min-width:72px;
        }}
        .evidence-panel .status {{
            color:{status_color};
            font-weight:700;
        }}
    </style>
    <div class="evidence-panel">
        <div class="row"><span class="label">数据：</span>{company} {period} {indicator} {claimed_value}</div>
        <div class="row"><span class="label">验证结果：</span><span class="status">{status_text}</span></div>
    </div>
    """, unsafe_allow_html=True)

    if eastmoney_rows:
        em_main = eastmoney_rows[0]
        em_value = em_main.get("value")
        em_value_text = f"{em_value}{em_main.get('unit', '')}" if em_value is not None else "—"
        st.markdown(
            f"**来源一：东方财富公开数据**  \n"
            f"字段：`{indicator}` ｜ 接口值：`{em_value_text}` ｜ 报告期：`{period}` ｜ "
            f"数据来源：`{em_main.get('source_name', '东方财富财务数据接口')}`"
        )
        if len(eastmoney_rows) > 1:
            st.caption(f"东方财富交叉字段 {len(eastmoney_rows)} 条")
            for row in eastmoney_rows:
                value = row.get("value")
                unit = row.get("unit", "")
                value_text = f"{value}{unit}" if value is not None else "—"
                matched_text = "一致" if row.get("matched", True) else "不一致"
                st.markdown(f"- {row.get('source_name', '东方财富')}：`{value_text}`（{matched_text}）")
    else:
        em_main = {}

    if pdf_rows:
        pdf_row = pdf_rows[0]
        title = pdf_row.get("pdf_title") or pdf_row.get("source") or "年度报告"
        pdf_value = pdf_row.get("value")
        pdf_value_text = f"{pdf_value}{pdf_row.get('unit', '')}" if pdf_value is not None else "已找到 PDF，待定位具体页"
        evidence_key = f"pdf_evidence_hits_{index}_0"
        show_one_key = f"pdf_evidence_one_{index}_0"
        show_all_key = f"pdf_evidence_all_{index}_0"

        def ensure_pdf_evidence():
            if evidence_key not in st.session_state:
                with st.spinner("正在下载巨潮 PDF、搜索指标和金额、生成高亮截图..."):
                    st.session_state[evidence_key] = locate_cninfo_pdf_evidence(
                        pdf_url=pdf_row.get("source_url", ""),
                        indicator=indicator,
                        official_value=pdf_value if pdf_value is not None else official_value,
                        claimed_value=claimed_value,
                        source_title=title,
                    )
            return st.session_state.get(evidence_key, [])

        if evidence_key not in st.session_state:
            ensure_pdf_evidence()
        evidence = st.session_state.get(evidence_key, [])
        valid_hits = [hit for hit in evidence if not hit.get("error")]
        if valid_hits:
            pages_text = "、".join(f"第 {hit.get('page')} 页" for hit in valid_hits)
            source_two = f"**来源二：巨潮资讯网 {title} PDF**  {pages_text}"
        else:
            source_two = f"**来源二：巨潮资讯网 {title} PDF**  `点击下方按钮后定位页码`"
        st.markdown(f"{source_two}  \nPDF 自动解析值：`{pdf_value_text}`")
        if len(pdf_rows) > 1:
            with st.expander(f"查看其他官方PDF来源 {len(pdf_rows) - 1} 个", expanded=False):
                for extra_idx, extra_row in enumerate(pdf_rows[1:], start=3):
                    extra_title = extra_row.get("pdf_title") or extra_row.get("source") or "年度报告"
                    extra_url = extra_row.get("source_url", "")
                    extra_name = extra_row.get("source_name", "官方PDF")
                    extra_value = extra_row.get("value")
                    extra_unit = extra_row.get("unit", "")
                    value_text = f"{extra_value}{extra_unit}" if extra_value is not None else extra_row.get("parse_status", "已找到PDF，未自动解析数值")
                    st.markdown(f"**来源{extra_idx}：{extra_name}**  \n[{extra_title}]({extra_url}) ｜ `{value_text}`")

        btn_cols = st.columns([1, 1, 1, 1])
        if em_main.get("source_url"):
            btn_cols[0].link_button("打开东方财富来源页", em_main["source_url"], width="stretch")
        else:
            btn_cols[0].button("打开东方财富来源页", disabled=True, width="stretch", key=f"em_disabled_{index}")

        first_pdf_url = valid_hits[0].get("page_url") if valid_hits else pdf_row.get("source_url", "")
        first_page = valid_hits[0].get("page") if valid_hits else ""
        pdf_btn_text = f"打开巨潮原PDF第{first_page}页" if first_page else "打开巨潮原PDF"
        if first_pdf_url:
            btn_cols[1].link_button(pdf_btn_text, first_pdf_url, width="stretch")
        else:
            btn_cols[1].button("打开巨潮原PDF", disabled=True, width="stretch", key=f"pdf_disabled_{index}")

        if btn_cols[2].button("查看平台内高亮证据截图", key=f"pdf_show_one_{index}", width="stretch"):
            ensure_pdf_evidence()
            st.session_state[show_one_key] = True
            st.session_state[show_all_key] = False
            st.rerun()

        all_text = f"查看全部匹配位置 {len(valid_hits)}处" if valid_hits else "查看全部匹配位置"
        if btn_cols[3].button(all_text, key=f"pdf_show_all_{index}", width="stretch"):
            ensure_pdf_evidence()
            st.session_state[show_all_key] = True
            st.session_state[show_one_key] = False
            st.rerun()

        evidence = st.session_state.get(evidence_key, [])
        valid_hits = [hit for hit in evidence if not hit.get("error")]
        errors = [hit.get("error") for hit in evidence if hit.get("error")]
        for error in errors:
            st.warning(error)

        if valid_hits and st.session_state.get(show_one_key):
            hit = valid_hits[0]
            st.markdown(f"**巨潮PDF 第 {hit.get('page')} 页** ｜ [打开原 PDF 到该页]({hit.get('page_url')})")
            st.caption(f"命中文本：{hit.get('snippet', '')}")
            _render_evidence_image(hit.get("image_path"))

        if valid_hits and st.session_state.get(show_all_key):
            st.markdown(f"**全部匹配位置：{len(valid_hits)}处**")
            for hit_idx, hit in enumerate(valid_hits, start=1):
                st.markdown(
                    f"**匹配 {hit_idx}：巨潮PDF 第 {hit.get('page')} 页，"
                    f"{hit.get('hit_count', 0)} 处标记** ｜ "
                    f"[打开原 PDF 到该页]({hit.get('page_url')})"
                )
                st.caption(f"命中文本：{hit.get('snippet', '')}")
                _render_evidence_image(hit.get("image_path"))
    else:
        if em_main.get("source_url"):
            st.link_button("打开东方财富来源页", em_main["source_url"])


def _render_evidence_image(image_path: str | None) -> None:
    if not image_path:
        st.warning("未生成证据截图路径。")
        return

    path = Path(image_path)
    if not path.exists():
        st.warning(f"证据截图文件不存在：{image_path}")
        return

    st.image(str(path), width="stretch")


def render_pixel_progress(slot, percent: int, current_text: str):
    percent = max(0, min(100, int(percent)))
    slot.markdown(f"""
    <style>
        .pixel-progress {{
            background:#101019;
            border:2px solid #26384a;
            box-shadow:0 0 0 2px #08080e, 0 0 24px rgba(0,212,170,.16);
            padding:14px;
            margin:10px 0 16px;
            font-family:'JetBrains Mono', monospace;
        }}
        .pixel-track {{
            height:24px;
            background:
                linear-gradient(#171727,#171727) padding-box,
                repeating-linear-gradient(90deg,#2c4055 0 8px,#101019 8px 10px) border-box;
            border:2px solid #30445a;
            position:relative;
            overflow:hidden;
        }}
        .pixel-fill {{
            width:{percent}%;
            height:100%;
            background:
                repeating-linear-gradient(90deg,#00d4aa 0 10px,#00b4d8 10px 20px,#48f0c0 20px 30px);
            image-rendering:pixelated;
            box-shadow:0 0 18px rgba(0,212,170,.5);
            animation:pixel-run .55s steps(6) infinite;
        }}
        .pixel-grid {{
            position:absolute; inset:0;
            background:repeating-linear-gradient(90deg,rgba(8,8,14,.55) 0 2px,transparent 2px 12px);
            pointer-events:none;
        }}
        .pixel-text {{
            color:#dffdf5;
            font-size:13px;
            margin-top:10px;
            letter-spacing:1px;
            text-shadow:0 0 10px rgba(0,212,170,.35);
        }}
        .pixel-pct {{
            color:#00d4aa;
            font-weight:700;
            margin-right:10px;
        }}
        @keyframes pixel-run {{
            from {{ background-position:0 0; }}
            to {{ background-position:30px 0; }}
        }}
    </style>
    <div class="pixel-progress">
        <div class="pixel-track">
            <div class="pixel-fill"></div>
            <div class="pixel-grid"></div>
        </div>
        <div class="pixel-text"><span class="pixel-pct">{percent}%</span>{current_text}</div>
    </div>
    """, unsafe_allow_html=True)

# ============================================================
# 首页（用 HTML 渲染确保动画正常显示）
# ============================================================
if st.session_state.page == 'welcome':
    cols_html = ""
    for i in range(60):
        left = random.uniform(0, 98)
        dur = random.uniform(4, 12)
        delay = random.uniform(0, 8)
        opacity = random.uniform(0.35, 0.7)
        fs = random.randint(14, 22)
        digits = "<br>".join([str(random.randint(0, 9)) for _ in range(80)])
        glow = random.randint(8, 20)
        cols_html += f'<div class="nc" style="left:{left:.1f}%;animation-duration:{dur:.1f}s;animation-delay:-{delay:.1f}s;opacity:{opacity:.2f};font-size:{fs}px;text-shadow:0 0 {glow}px rgba(0,212,170,0.6);">{digits}</div>'

    render_html(f"""
    <!DOCTYPE html><html><head>
    <link href="https://fonts.googleapis.com/css2?family=Noto+Serif+SC:wght@900&family=Inter:wght@300&family=JetBrains+Mono:wght@300;400&display=swap" rel="stylesheet">
    <style>
        *{{margin:0;padding:0;box-sizing:border-box}}
        body{{background:#0a0a0f;overflow:hidden}}
        .w{{position:relative;width:100%;height:100vh;display:flex;flex-direction:column;justify-content:center;align-items:center}}
        .r{{position:absolute;top:0;left:0;width:100%;height:100%;overflow:hidden;pointer-events:none;z-index:0}}
        .nc{{position:absolute;top:-200%;font-family:'JetBrains Mono',monospace;color:#00d4aa;line-height:1.3;animation:f linear infinite;letter-spacing:2px}}
        @keyframes f{{0%{{transform:translateY(0)}}100%{{transform:translateY(400vh)}}}}
        .t{{position:relative;z-index:2;font-family:'Noto Serif SC',serif;font-size:clamp(80px,14vw,150px);font-weight:900;background:linear-gradient(135deg,#00d4aa,#00b4d8 40%,#00d4aa 70%,#48f0c0);background-size:200% 200%;-webkit-background-clip:text;background-clip:text;-webkit-text-fill-color:transparent;letter-spacing:24px;animation:g 4s ease infinite;filter:drop-shadow(0 0 50px rgba(0,212,170,0.25))}}
        .s{{position:relative;z-index:2;font-family:'Inter',sans-serif;font-size:clamp(22px,3vw,38px);font-weight:400;color:rgba(152,255,231,0.86);letter-spacing:18px;text-transform:uppercase;margin-top:12px;text-shadow:0 0 24px rgba(0,212,170,0.42)}}
        .d{{position:relative;z-index:2;font-family:'Inter',sans-serif;font-size:16px;color:#d8fff6;letter-spacing:6px;margin-top:48px;text-shadow:0 0 18px rgba(0,212,170,0.36)}}
        @keyframes g{{0%,100%{{background-position:0% 50%}}50%{{background-position:100% 50%}}}}
    </style></head><body>
    <div class="w"><div class="r">{cols_html}</div>
    <div class="t">数鉴云</div><div class="s">FinVerify</div>
    <div class="d">金 融 信 息 交 叉 验 证 平 台</div>
    </div>
    </body></html>""", height=620, scrolling=False)

    st.markdown("<div style='text-align:center;padding:20px;'></div>", unsafe_allow_html=True)
    if st.button("🚀 开始验证", width="stretch", key="start_verify"):
        st.session_state.page = 'verify'
        st.rerun()
    st.stop()

# ============================================================
# 侧边栏
# ============================================================
with st.sidebar:
    render_html("""
    <link href="https://fonts.googleapis.com/css2?family=Noto+Serif+SC:wght@700&display=swap" rel="stylesheet">
    <div style="text-align:center;padding:16px 0;">
        <span style="font-family:'Noto Serif SC',serif;font-size:28px;font-weight:700;background:linear-gradient(135deg,#00d4aa,#00b4d8);-webkit-background-clip:text;background-clip:text;-webkit-text-fill-color:transparent;">数鉴云</span>
        <br><span style="font-family:sans-serif;font-size:10px;color:#555570;letter-spacing:5px;">FINVERIFY</span>
    </div>""", height=80)
    if st.button("🏠 返回首页", key="back", width="stretch"):
        st.session_state.page = 'welcome'
        st.rerun()
    st.markdown("---")
    st.markdown(f"**验证流程**\n\n1️⃣ {LLM_PROVIDER_NAME} 提取数据声明\n\n2️⃣ 东方财富 + 巨潮双源比对\n\n3️⃣ 轩辕金融模型专业复核\n\n4️⃣ 生成可信度报告 + 图表")
    st.markdown("---")
    st.markdown(f"**数据来源**\n\n东方财富 · 年报主要指标\n\n东方财富 · 利润表\n\n巨潮资讯网 · 年报PDF公告\n\n{LLM_PROVIDER_NAME} · 通用分析\n\n轩辕模型 · 金融复核")
    if ENABLE_ACCUMULATION_CACHE:
        cache_stats = get_cache_stats()
        st.markdown("---")
        st.markdown(
            f"**积累模式**\n\n已沉淀 `{cache_stats.get('total', 0)}` 条验证结果\n\n"
            f"累计复用 `{cache_stats.get('hits', 0)}` 次"
        )
    st.markdown("---")
    st.caption("数鉴云 FinVerify v2.1\n郑州工商学院 · 创新创业大赛")

# ============================================================
# 验证页面
# ============================================================
render_html("""
<link href="https://fonts.googleapis.com/css2?family=Noto+Serif+SC:wght@700&display=swap" rel="stylesheet">
<div style="font-family:'Noto Serif SC',serif;font-size:26px;font-weight:700;color:#e8e8f0;padding:8px 0;">🔍 金融数据验证</div>
""", height=50)

input_text = st.text_area("待验证金融文本", value=st.session_state.get("input_text", ""), height=180,
    placeholder="粘贴研报、新闻、分析文章中的财务数据...", key="text_input", label_visibility="collapsed")

verify_button = st.button("🔍 开始验证", width="stretch", key="verify")

analysis_data = st.session_state.get("last_analysis")
should_render_saved = bool(analysis_data) and not verify_button

if (verify_button and input_text.strip()) or should_render_saved:
    cache_meta = None
    if should_render_saved:
        input_text = analysis_data.get("input_text", input_text)
        claims = analysis_data.get("claims", [])
        report = analysis_data.get("report")
        logic_checks = analysis_data.get("logic_checks", [])
        trend_checks = analysis_data.get("trend_checks", [])
        misleading_result = analysis_data.get("misleading_result")
        feedback_run_id = analysis_data.get("feedback_run_id")
        cache_meta = analysis_data.get("cache_meta")
    else:
        with st.status("正在分析...", expanded=True) as status:
            progress_slot = st.empty()
            render_pixel_progress(progress_slot, 5, "初始化验证任务，准备读取文本...")
            quick_claims = []
            if ENABLE_ACCUMULATION_CACHE:
                st.write("🗂️ 步骤 0/4：查询积累库...")
                render_pixel_progress(progress_slot, 8, "正在查询已验证文本缓存，优先复用历史结果...")
                cached_analysis = get_cached_analysis_by_text(input_text, VERIFICATION_CACHE_TTL_DAYS)
                if not cached_analysis:
                    quick_claims = parse_claims_fallback(input_text)
                    if quick_claims:
                        render_pixel_progress(progress_slot, 10, "正在用本地规则生成声明签名，匹配相同财务事实...")
                        cached_analysis = get_cached_analysis_by_claims(quick_claims, VERIFICATION_CACHE_TTL_DAYS)
                if cached_analysis:
                    cache_meta = cached_analysis.get("_cache", {})
                    claims = cached_analysis.get("claims", [])
                    report = cached_analysis.get("report")
                    logic_checks = cached_analysis.get("logic_checks", [])
                    trend_checks = cached_analysis.get("trend_checks", [])
                    misleading_result = cached_analysis.get("misleading_result")
                    feedback_run_id = create_run(input_text) if ENABLE_USER_FEEDBACK else None
                    st.session_state["last_analysis"] = {
                        "input_text": input_text,
                        "claims": claims,
                        "report": report,
                        "logic_checks": logic_checks,
                        "trend_checks": trend_checks,
                        "misleading_result": misleading_result,
                        "feedback_run_id": feedback_run_id,
                        "cache_meta": cache_meta,
                    }
                    st.success(
                        f"已命中积累库：{cache_meta.get('hit_type', '缓存命中')}，"
                        f"历史复用次数 {cache_meta.get('hit_count', 1)} 次。"
                    )
                    render_pixel_progress(progress_slot, 100, "命中积累库，已跳过模型调用和官方数据重复查询。")
                    status.update(label="命中积累库，已复用历史结果", state="complete")
                    time.sleep(0.2)
                    st.rerun()
            st.write("📄 步骤 1/4：提取数据声明...")
            render_pixel_progress(progress_slot, 12, f"正在调用 {LLM_PROVIDER_NAME} 提取公司、指标、年份和金额...")
            claims = []
            if ENABLE_AI_EXTRACTION:
                st.write(f"🔄 尝试 {LLM_PROVIDER_NAME} 语义提取...")
                claims = extract_claims(input_text)
                if extractor.get_last_extract_source():
                    st.write(f"✅ 本次提取来源：{extractor.get_last_extract_source()}")
            if not claims:
                st.write("🧩 启用本地规则提取...")
                render_pixel_progress(progress_slot, 24, "语义提取未命中，正在使用本地规则补充识别...")
                claims = quick_claims or parse_claims_fallback(input_text)
                if claims:
                    st.write("✅ 本次提取来源：本地规则")
            if not claims:
                render_pixel_progress(progress_slot, 100, "提取失败：没有识别到可验证的财务数据声明。")
                status.update(label="提取失败", state="error")
                if extractor.get_last_extract_error():
                    st.warning(f"AI 提取失败原因：{extractor.get_last_extract_error()}")
                st.error(
                    "未能提取到财务数据声明。请确认文本包含：公司名称、年份、财务指标和具体数字，"
                    "例如“比亚迪2024年营业收入7771亿元”。"
                )
                st.stop()
            st.write(f"✅ 提取到 {len(claims)} 条声明")
            render_pixel_progress(progress_slot, 32, f"已提取 {len(claims)} 条声明，正在准备官方数据交叉验证...")
            with st.expander("查看提取结果", expanded=False):
                for i, c in enumerate(claims):
                    st.markdown(f"**{i+1}.** {c.get('company','?')} · {c.get('indicator','?')} · {c.get('period','?')} · 声明值: {c.get('claimed_value','?')}")
            st.write("🔎 步骤 2/4：查询东方财富数据...")
            render_pixel_progress(progress_slot, 46, "正在查询东方财富年报主要指标和利润表数据...")
            st.write("📑 步骤 3/4：搜索巨潮年报PDF...")
            render_pixel_progress(progress_slot, 58, "正在搜索巨潮资讯网公告 PDF，并尝试抽取官方披露数据...")
            report = None
            logic_checks = []
            trend_checks = []
            misleading_result = None
            feedback_run_id = None
            try:
                report = verify_all_claims(claims)
            except Exception as e:
                render_pixel_progress(progress_slot, 100, "官方数据验证异常，已停止本次流程。")
                st.warning(f"验证异常：{e}")
            if report:
                st.write("📊 步骤 4/4：生成图表报告...")
                render_pixel_progress(progress_slot, 72, "官方数据比对完成，正在生成可信度评分和图表...")
                if ENABLE_LOGIC_CHECKS:
                    st.write("🧮 增强模板：多指标逻辑校验...")
                    render_pixel_progress(progress_slot, 80, "正在做多指标逻辑校验，例如毛利率、净利率和口径关系...")
                    logic_checks = run_logic_checks(claims, report.get("results", []))
                if ENABLE_TREND_CHECKS:
                    st.write("📈 增强模板：历史趋势异常检测...")
                    render_pixel_progress(progress_slot, 86, "正在拉取历史数据，检查连续年份趋势是否异常...")
                    trend_checks = run_trend_checks(claims)
                if ENABLE_MISLEADING_CHECK:
                    st.write("🕵️ 增强模板：误导性信息识别...")
                    render_pixel_progress(progress_slot, 92, "正在识别选择性披露、断章取义和预测性表述风险...")
                    misleading_result = run_misleading_check(
                        input_text,
                        claims,
                        report.get("results", []),
                        logic_checks,
                        trend_checks,
                    )
                if ENABLE_USER_FEEDBACK:
                    feedback_run_id = create_run(input_text)
                if ENABLE_ACCUMULATION_CACHE:
                    save_analysis_cache(
                        input_text,
                        claims,
                        report,
                        logic_checks,
                        trend_checks,
                        misleading_result,
                        VERIFICATION_CACHE_TTL_DAYS,
                    )
                st.session_state["last_analysis"] = {
                    "input_text": input_text,
                    "claims": claims,
                    "report": report,
                    "logic_checks": logic_checks,
                    "trend_checks": trend_checks,
                    "misleading_result": misleading_result,
                    "feedback_run_id": feedback_run_id,
                }
                time.sleep(0.3)
                render_pixel_progress(progress_slot, 100, "验证完成，正在展示结果和证据定位面板。")
                status.update(label="验证完成！", state="complete")
            else:
                render_pixel_progress(progress_slot, 100, "验证失败：未生成有效报告。")
                status.update(label="验证失败", state="error")
                st.stop()

    st.markdown("---")
    if cache_meta:
        st.info(
            f"🗂️ 本次结果来自积累库：{cache_meta.get('hit_type', '缓存命中')} ｜ "
            f"缓存时间：{cache_meta.get('cached_at', '未知')} ｜ "
            f"复用次数：{cache_meta.get('hit_count', 1)}"
        )

    # 指标卡
    score = report["credibility_score"]
    s_color = "#00d4aa" if (score or 0) >= 70 else ("#ff9f43" if (score or 0) >= 40 else "#ff6b6b")
    score_str = f"{score:.0f}%" if score is not None else "N/A"

    render_html(f"""
    <link href="https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@700&family=Inter:wght@400&display=swap" rel="stylesheet">
    <style>
        .hud-wrap {{
            display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:16px;
            font-family:'Inter',sans-serif; padding:2px;
        }}
        .hud-card {{
            --accent:#00d4aa;
            position:relative; min-height:112px; overflow:hidden;
            background:
                linear-gradient(180deg, rgba(255,255,255,0.035), rgba(255,255,255,0.006)),
                repeating-linear-gradient(90deg, rgba(255,255,255,0.025) 0 1px, transparent 1px 34px),
                #101019;
            border:1px solid color-mix(in srgb, var(--accent) 34%, #222238);
            border-radius:8px; padding:24px; text-align:center;
            box-shadow: inset 0 0 28px color-mix(in srgb, var(--accent) 14%, transparent),
                        0 0 24px rgba(0,0,0,0.22);
        }}
        .hud-card::before, .hud-card::after {{
            content:""; position:absolute; width:28px; height:18px; pointer-events:none;
            border-color:var(--accent); opacity:.82;
        }}
        .hud-card::before {{ left:10px; top:10px; border-left:2px solid; border-top:2px solid; }}
        .hud-card::after {{ right:10px; bottom:10px; border-right:2px solid; border-bottom:2px solid; }}
        .hud-scan {{
            position:absolute; inset:0; pointer-events:none;
            background:linear-gradient(180deg, transparent 0%, color-mix(in srgb, var(--accent) 20%, transparent) 48%, transparent 100%);
            height:38px; transform:translateY(-48px); animation:scan 3.8s linear infinite;
        }}
        .hud-value {{
            position:relative; z-index:1; font-family:'JetBrains Mono',monospace;
            font-size:38px; font-weight:700; color:var(--accent);
            text-shadow:0 0 16px color-mix(in srgb, var(--accent) 72%, transparent);
        }}
        .hud-label {{
            position:relative; z-index:1; font-size:13px; color:#a4a4bd; margin-top:8px; letter-spacing:.5px;
        }}
        .hud-code {{
            position:absolute; right:14px; top:12px; font-family:'JetBrains Mono',monospace;
            font-size:10px; color:color-mix(in srgb, var(--accent) 58%, #6d6d87);
        }}
        @keyframes scan {{ 0%{{transform:translateY(-48px)}} 100%{{transform:translateY(132px)}} }}
        @media (max-width: 760px) {{ .hud-wrap {{ grid-template-columns:repeat(2,minmax(0,1fr)); }} }}
    </style>
    <div class="hud-wrap">
        <div class="hud-card" style="--accent:{s_color};">
            <span class="hud-code">SCORE</span><span class="hud-scan"></span>
            <div class="hud-value">{score_str}</div><div class="hud-label">可信度评分</div>
        </div>
        <div class="hud-card" style="--accent:#00d4aa;">
            <span class="hud-code">MATCH</span><span class="hud-scan"></span>
            <div class="hud-value">{report['matched']}</div><div class="hud-label">✅ 数据一致</div>
        </div>
        <div class="hud-card" style="--accent:#ff9f43;">
            <span class="hud-code">WARN</span><span class="hud-scan"></span>
            <div class="hud-value">{report['mismatched']}</div><div class="hud-label">⚠️ 存在偏差</div>
        </div>
        <div class="hud-card" style="--accent:#6d6d9b;">
            <span class="hud-code">MISS</span><span class="hud-scan"></span>
            <div class="hud-value">{report['not_found']}</div><div class="hud-label">❓ 无法验证</div>
        </div>
    </div>""", height=150)

    # 图表
    st.markdown("---")
    ch1, ch2 = st.columns(2)
    with ch1:
        fig = go.Figure(data=[go.Pie(labels=['数据一致','存在偏差','无法验证'],
            values=[report['matched'],report['mismatched'],report['not_found']],
            hole=0.55, marker=dict(colors=['#00d4aa','#ff9f43','#555570']),
            textfont=dict(size=13,color='#e8e8f0'), textinfo='label+value')])
        fig.update_layout(title=dict(text="验证结果分布",font=dict(size=16,color='#e8e8f0')),
            paper_bgcolor='rgba(0,0,0,0)',plot_bgcolor='rgba(0,0,0,0)',
            font=dict(color='#8888a0'),showlegend=False,height=320,margin=dict(t=50,b=20,l=20,r=20))
        st.plotly_chart(fig, width="stretch")
    with ch2:
        bl, bv, bc = [], [], []
        for r in report["results"]:
            bl.append(f"{r['claim'].get('company','?')} {r['claim'].get('indicator','?')}")
            dev = r.get("deviation_percent")
            if dev is not None:
                bv.append(abs(dev)); bc.append('#00d4aa' if abs(dev)<=5 else '#ff9f43')
            else:
                bv.append(0); bc.append('#555570')
        fig2 = go.Figure(data=[go.Bar(x=bl,y=bv,marker_color=bc,
            text=[f"{d:.1f}%" if d>0 else "N/A" for d in bv],textposition='outside',
            textfont=dict(size=12,color='#e8e8f0'))])
        fig2.add_hline(y=5,line_dash="dash",line_color="#ff9f43",
            annotation_text="5% 容差线",annotation_font_color="#ff9f43")
        fig2.update_layout(title=dict(text="各数据点偏差率",font=dict(size=16,color='#e8e8f0')),
            paper_bgcolor='rgba(0,0,0,0)',plot_bgcolor='rgba(0,0,0,0)',
            font=dict(color='#8888a0'),height=320,margin=dict(t=50,b=80,l=40,r=20),
            xaxis=dict(tickfont=dict(size=10),gridcolor='#1e1e30'),
            yaxis=dict(title="偏差 (%)",gridcolor='#1e1e30'))
        st.plotly_chart(fig2, width="stretch")

    # 逐条详情
    st.markdown("---")
    render_html("""
    <link href="https://fonts.googleapis.com/css2?family=Noto+Serif+SC:wght@700&display=swap" rel="stylesheet">
    <div style="font-family:'Noto Serif SC',serif;font-size:20px;font-weight:700;color:#e8e8f0;">🔍 逐条验证详情</div>
    """, height=40)

    for i, result in enumerate(report["results"]):
        claim = result["claim"]
        sv = result["status"]
        if sv == STATUS_MATCH:
            bc2="#00d4aa"; bbg="rgba(0,212,170,0.15)"; bfc="#00d4aa"; bt="数据一致"; ic="✅"
        elif sv == STATUS_MISMATCH:
            bc2="#ff9f43"; bbg="rgba(255,159,67,0.15)"; bfc="#ff9f43"; bt="存在偏差"; ic="⚠️"
        else:
            bc2="#555570"; bbg="rgba(85,85,112,0.15)"; bfc="#8888a0"; bt="无法验证"; ic="❓"

        co = claim.get("company","未知")
        ind = claim.get("indicator","未知")
        per = claim.get("period","未知")
        cv_text = claim.get("claimed_value","未知")
        ov = result.get("official_value")
        ou = result.get("official_unit","")
        cvs = result.get("cross_validation",[])
        det = result.get("detail","")
        orig = claim.get("original_sentence","")

        # 主要数据源链接（如果有）
        main_source_url = result.get("source_url", "")
        links_html = ""
        if main_source_url:
            links_html = f'''
            <div style="display:flex;gap:8px;margin-bottom:12px;flex-wrap:wrap;">
                <a href="{main_source_url}" target="_blank" style="display:inline-flex;align-items:center;gap:6px;background:rgba(255,136,0,0.15);border:1px solid rgba(255,136,0,0.4);color:#ff8800;padding:8px 16px;border-radius:6px;font-size:13px;font-weight:600;text-decoration:none;transition:all 0.2s;" onmouseover="this.style.background='rgba(255,136,0,0.25)'" onmouseout="this.style.background='rgba(255,136,0,0.15)'">
                    🔗 东方财富网 · 查看详细数据
                </a>
            </div>'''

        h = f"""<link href="https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;700&family=Inter:wght@400;600&display=swap" rel="stylesheet">
        <div style="background:#12121a;border:1px solid #1e1e30;border-left:4px solid {bc2};border-radius:12px;padding:24px;font-family:'Inter',sans-serif;">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:16px;">
            <span style="font-size:16px;font-weight:600;color:#e8e8f0;">{ic} {co} · {ind} · {per}</span>
            <span style="background:{bbg};color:{bfc};padding:4px 14px;border-radius:20px;font-size:12px;font-weight:600;">{bt}</span>
        </div>
        {links_html}
        <div style="display:flex;gap:16px;margin-bottom:12px;">
            <div style="flex:1;background:#08080e;border-radius:8px;padding:14px;">
                <div style="font-size:11px;color:#555570;margin-bottom:6px;">📝 文本声明值</div>
                <div style="font-size:20px;font-weight:700;color:#c8c8d8;font-family:'JetBrains Mono',monospace;">{cv_text}</div>
            </div>"""

        if ov is not None:
            h += f"""<div style="flex:1;background:#08080e;border-radius:8px;padding:14px;">
                <div style="font-size:11px;color:#555570;margin-bottom:6px;">📊 官方数据</div>
                <div style="font-size:20px;font-weight:700;color:#00d4aa;font-family:'JetBrains Mono',monospace;">{ov}{ou}</div>
            </div>"""
        h += "</div>"

        if det:
            h += f'<div style="font-size:13px;color:#8888a0;margin-bottom:12px;">{det}</div>'

        if cvs:
            h += '<div style="font-size:13px;font-weight:600;color:#8888a0;margin:16px 0 8px;">📊 多数据源交叉验证</div>'
            for cv in cvs:
                cn = cv.get("source_name","")
                cval = cv.get("value")
                cu = cv.get("unit","")
                curl = cv.get("source_url","")
                ipdf = cv.get("is_pdf",False)
                cm = cv.get("matched",True)
                if ipdf:
                    pt = cv.get("pdf_title","年度报告")
                    h += f"""<div style="background:rgba(0,120,255,0.12);border:1px solid rgba(0,120,255,0.3);border-radius:8px;padding:16px;margin:8px 0;">
                        <div style="font-size:13px;color:#4da6ff;margin-bottom:8px;font-weight:600;">📑 {cn} · 官方年报原文件</div>
                        <div style="font-size:15px;font-weight:600;color:#e8e8f0;margin-bottom:10px;">{pt}</div>
                        <a href="{curl}" target="_blank" style="display:inline-block;background:rgba(0,120,255,0.2);color:#4da6ff;padding:8px 16px;border-radius:6px;font-size:14px;font-weight:600;text-decoration:none;">📥 点击查看/下载年报PDF</a>
                    </div>"""
                else:
                    mi = "✅" if cm else "❌"
                    vd = f"{cval}{cu}" if cval is not None else "—"
                    # 增强东方财富链接显示
                    if curl and "eastmoney" in curl:
                        lk = f' · <a href="{curl}" target="_blank" style="color:#ff8800;text-decoration:underline;font-size:13px;font-weight:600;">🔗 东方财富</a>'
                    elif curl:
                        lk = f' · <a href="{curl}" target="_blank" style="color:#4da6ff;text-decoration:underline;font-size:13px;">🔗 查看来源</a>'
                    else:
                        lk = ""
                    h += f"""<div style="background:#08080e;border-radius:6px;padding:10px 14px;margin:4px 0;display:flex;justify-content:space-between;align-items:center;">
                        <div><span style="font-size:13px;color:#8888a0;">{mi} {cn}</span>{lk}</div>
                        <span style="font-family:'JetBrains Mono',monospace;font-size:15px;font-weight:600;color:#e8e8f0;">{vd}</span>
                    </div>"""

        if orig:
            # 转义引号防止HTML解析出错
            orig_safe = orig.replace('"', '&quot;').replace("'", "&#39;")
            h += f'<div style="font-size:12px;color:#555570;margin-top:12px;font-style:italic;">原文：「{orig_safe}」</div>'
        h += "</div>"

        # 动态高度
        card_h = 200
        if ov is not None: card_h += 0
        if det: card_h += 30
        if cvs: card_h += 50 + len(cvs) * 65
        if orig: card_h += 30
        card_h = max(card_h, 200)

        render_html(h, height=card_h, scrolling=False)
        render_evidence_panel(result, i)

    # ========== 增强分析模板 ==========
    st.markdown("---")
    st.markdown("### 🧩 增强分析模板")

    if ENABLE_LOGIC_CHECKS:
        with st.expander("🧮 多指标逻辑校验", expanded=True):
            if not logic_checks:
                st.caption("当前文本没有触发可计算的多指标逻辑校验。")
            else:
                for item in logic_checks:
                    status_val = item.get("status", "数据不足")
                    if status_val == "通过":
                        st.success(f"**{item.get('company')} · {item.get('period')} · {item.get('indicator')}**\n\n{item.get('detail')}")
                    elif status_val == "异常":
                        st.warning(f"**{item.get('company')} · {item.get('period')} · {item.get('indicator')}**\n\n{item.get('detail')}")
                    else:
                        st.info(f"**{item.get('company')} · {item.get('period')} · {item.get('indicator')}**\n\n{item.get('detail')}")
                    st.caption(item.get("formula", ""))

    if ENABLE_TREND_CHECKS:
        with st.expander("📈 历史趋势异常检测", expanded=False):
            if not trend_checks:
                st.caption("当前文本没有足够公司和年份信息用于趋势检测。")
            else:
                trend_rows = [
                    item for item in trend_checks
                    if item.get("status") == "异常"
                ] or trend_checks[:8]
                for item in trend_rows:
                    label = f"{item.get('company')} · {item.get('indicator')}"
                    years = item.get("years", [])
                    values = item.get("values", [])
                    series = " / ".join(
                        f"{year}: {value if value is not None else '—'}"
                        for year, value in zip(years, values)
                    )
                    if item.get("status") == "异常":
                        st.warning(f"**{label}**\n\n{item.get('detail')}\n\n`{series}`")
                    elif item.get("status") == "数据不足":
                        st.info(f"**{label}**\n\n{item.get('detail')}\n\n`{series}`")
                    else:
                        st.success(f"**{label}**\n\n{item.get('detail')}\n\n`{series}`")

    if ENABLE_MISLEADING_CHECK:
        with st.expander("🕵️ 误导性信息识别", expanded=True):
            if not misleading_result:
                st.caption("误导性识别未运行。")
            else:
                risk_level = misleading_result.get("risk_level", "未知")
                total_score = misleading_result.get("total_score", 0)
                provider = misleading_result.get("provider", "未知")
                st.metric("误导性风险等级", risk_level, f"{total_score} 分")
                st.caption(f"识别来源：{provider}")
                st.write(misleading_result.get("summary", ""))
                risks = misleading_result.get("risks", [])
                if not risks:
                    st.success("未发现明显误导性线索。")
                for risk in risks:
                    rtype = risk.get("risk_type") or risk.get("type") or "风险"
                    severity = risk.get("severity", "中")
                    evidence = risk.get("evidence", "")
                    explanation = risk.get("explanation") or risk.get("description", "")
                    suggestion = risk.get("suggestion", "")
                    st.info(f"**{rtype}**（{severity}）\n\n{explanation}\n\n> 证据：{evidence}\n\n{suggestion}")

    if ENABLE_USER_FEEDBACK:
        with st.expander("📝 用户数据反馈积累", expanded=False):
            st.caption("反馈会保存到本地 SQLite：feedback.db，用于后续优化提取规则和 Prompt 示例。")
            run_id = feedback_run_id or st.session_state.get("last_analysis", {}).get("feedback_run_id")
            for idx, result in enumerate(report["results"]):
                claim = result.get("claim", {})
                label = f"{claim.get('company', '?')} · {claim.get('indicator', '?')} · {claim.get('period', '?')} · {claim.get('claimed_value', '?')}"
                st.markdown(f"**{idx + 1}. {label}**")
                correction = st.text_input("修正值/说明", key=f"feedback_correction_{idx}", placeholder="可选：填写正确值、漏提指标或口径说明")
                note = st.text_input("备注", key=f"feedback_note_{idx}", placeholder="可选：为什么认为它对/错")
                fb_cols = st.columns(3)
                with fb_cols[0]:
                    if st.button("正确", key=f"feedback_ok_{idx}", width="stretch"):
                        if run_id:
                            save_claim_feedback(run_id, result, "正确", correction, note)
                            st.success("已记录：正确")
                with fb_cols[1]:
                    if st.button("错误", key=f"feedback_bad_{idx}", width="stretch"):
                        if run_id:
                            save_claim_feedback(run_id, result, "错误", correction, note)
                            st.success("已记录：错误")
                with fb_cols[2]:
                    if st.button("需修改", key=f"feedback_fix_{idx}", width="stretch"):
                        if run_id:
                            save_claim_feedback(run_id, result, "需修改", correction, note)
                            st.success("已记录：需修改")
            summary = get_feedback_summary()
            st.caption(f"累计反馈：{summary.get('total', 0)} 条")
            if summary.get("by_label"):
                st.json(summary.get("by_label"))
            if summary.get("recent"):
                with st.expander("最近反馈记录", expanded=False):
                    for row in summary["recent"]:
                        st.write(
                            f"{row.get('created_at')} · {row.get('company')} · {row.get('indicator')} · "
                            f"{row.get('user_label')} · {row.get('correction') or row.get('note') or ''}"
                        )

    # ========== 双模型协作分析 ==========
    try:
        from extractor import (
            generate_model_cross_analysis,
            generate_research_report,
            generate_xuanyuan_financial_review,
            generate_zhipu_analysis,
        )
        from config import (
            ENABLE_MODEL_CROSS_ANALYSIS,
            ENABLE_PROFESSIONAL_ANALYSIS,
            ENABLE_RESEARCH_REPORT,
            ENABLE_XUANYUAN_ANALYSIS,
            ENABLE_ZHIPU_ANALYSIS,
        )

        if ENABLE_PROFESSIONAL_ANALYSIS:
            with st.spinner(f"🧠 正在进行 {LLM_PROVIDER_NAME} + 轩辕模型协作分析..."):
                zhipu_analysis = None
                if ENABLE_ZHIPU_ANALYSIS:
                    zhipu_analysis = generate_zhipu_analysis(
                        text=input_text,
                        claims=claims,
                        verification_results=report.get("results", []),
                    )

                xuanyuan_review = None
                if ENABLE_XUANYUAN_ANALYSIS:
                    xuanyuan_review = generate_xuanyuan_financial_review(
                        text=input_text,
                        claims=claims,
                        verification_results=report.get("results", []),
                    )

                cross_analysis = None
                if ENABLE_MODEL_CROSS_ANALYSIS:
                    cross_analysis = generate_model_cross_analysis(zhipu_analysis, xuanyuan_review)

                research_report = None
                if ENABLE_RESEARCH_REPORT and zhipu_analysis:
                    research_report = generate_research_report(
                        text=input_text,
                        claims=claims,
                        verification_results=report.get("results", []),
                        risk_analysis=zhipu_analysis.get("risk_analysis", {}),
                        interpretation=zhipu_analysis.get("interpretation", ""),
                    )

            st.markdown("---")
            st.markdown("### 🧠 模型协作分析")

            if cross_analysis:
                mode = cross_analysis.get("mode", "未知模式")
                conclusion = cross_analysis.get("conclusion", "")
                st.success(f"**当前模式：{mode}**\n\n{conclusion}")
                zhipu_label = "已启用"
                if not cross_analysis.get("zhipu_available"):
                    if cross_analysis.get("zhipu_status") == "failed":
                        zhipu_label = "已调用/失败"
                    elif cross_analysis.get("zhipu_status") == "unavailable":
                        zhipu_label = "未配置"
                    else:
                        zhipu_label = "未启用"
                xuanyuan_label = "已启用" if cross_analysis.get("xuanyuan_available") else "未启用/不可用"
                st.caption(
                    f"{LLM_PROVIDER_NAME} 分析：{zhipu_label} ｜ 轩辕复核：{xuanyuan_label}"
                )

            if xuanyuan_review:
                st.markdown("#### 🏦 本地轩辕模型 · 金融复核结果")
                status_val = xuanyuan_review.get("status")
                if status_val == "available":
                    st.success("本地轩辕 GGUF 模型已运行，并生成以下金融专业复核。")
                    st.markdown(xuanyuan_review.get("review", ""))
                else:
                    reason = xuanyuan_review.get("reason", "本地模型未加载")
                    st.warning(
                        f"本地轩辕模型没有生成复核结果：{reason}\n\n"
                        f"这不影响东方财富/巨潮官方数据验证，也不影响{LLM_PROVIDER_NAME}单模型分析。"
                    )

            if zhipu_analysis and zhipu_analysis.get("status") == "available":
                risk_analysis = zhipu_analysis.get("risk_analysis", {})
                interpretation = zhipu_analysis.get("interpretation", "")

                st.markdown(f"#### 🌐 {LLM_PROVIDER_NAME} · 通用风险与文本分析")
                risk_level = risk_analysis.get("risk_level", "未知")
                total_score = risk_analysis.get("total_score", 0)
                risks = risk_analysis.get("risks", [])

                col1, col2, col3 = st.columns(3)
                with col1:
                    st.metric("风险等级", risk_level, "")
                with col2:
                    st.metric("风险评分", f"{total_score}", "")
                with col3:
                    st.metric("识别风险数", f"{len(risks)}", "")

                if risks:
                    for risk in risks:
                        rtype = risk.get("type", "未知类型")
                        rdesc = risk.get("description", "")
                        rsev = risk.get("severity", "中等")
                        rev = risk.get("evidence", "")
                        st.info(f"**{rtype}** ({rsev})\n\n{rdesc}\n\n> 原文：{rev}")

                if interpretation:
                    with st.expander(f"📊 查看{LLM_PROVIDER_NAME}专业解读", expanded=False):
                        st.markdown(interpretation)
            elif zhipu_analysis:
                reason = zhipu_analysis.get('reason', '未知原因')
                next_step = (
                    f"{LLM_PROVIDER_NAME} 接口已返回额度/资源包错误。请确认中转 API 余额、资源包适用模型和当前 API Key 所属账号。"
                    if ("额度" in reason or "资源包" in reason or "余额" in reason)
                    else f"官方数据源验证结果仍然有效；如需 {LLM_PROVIDER_NAME} 分析，请先配置可用的 LLM_API_KEY 或 FAC_API_KEY。"
                )
                st.warning(
                    f"{LLM_PROVIDER_NAME} 分析未完成：{reason}\n\n{next_step}"
                )

            if research_report:
                st.markdown("---")
                st.markdown(f"### 📑 {LLM_PROVIDER_NAME} 生成 · 投研报告")
                with st.expander("📄 查看完整投研报告", expanded=False):
                    st.markdown(research_report)

    except ImportError as e:
        st.warning(f"⚠️ 专业分析模块导入失败：{e}")
    except Exception as e:
        st.error(f"❌ 模型协作分析出错：{str(e)}")

    # 免责声明
    render_html("""
    <div style="background:#12121a;border:1px solid #1e1e30;border-radius:8px;padding:16px;font-family:'Inter',sans-serif;">
        <p style="color:#555570;font-size:12px;margin:0;">⚠️ 免责声明：本工具验证结果仅供参考，不构成投资建议。数据来源为东方财富开放数据及巨潮资讯网公开公告，请以官方公告原文为准。</p>
    </div>""", height=65)

elif verify_button and not input_text.strip():
    st.warning("请先输入待验证的金融文本。")

render_html("""
<div style="text-align:center;padding:24px 0;border-top:1px solid #1e1e30;font-family:'Inter',sans-serif;">
    <span style="color:#555570;font-size:12px;">© 2025 数鉴云 FinVerify · 金融信息交叉验证平台 · 郑州工商学院</span>
</div>""", height=60)
