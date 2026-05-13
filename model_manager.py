"""
本地模型管理页面
Streamlit界面，用于管理本地轩辕模型
"""

import streamlit as st
from local_xuanyuan import LocalXuanyuanModel, render_model_selector, render_memory_info
import config


def render_local_model_page():
    """渲染本地模型管理页面"""

    st.title("🤖 本地轩辕模型管理")
    st.markdown("---")

    # 检查配置
    if not config.USE_LOCAL_MODEL:
        st.warning("""
        ⚠️ 本地模型未启用

        要启用本地模型，请在 `config.py` 中设置：
        ```python
        USE_LOCAL_MODEL = True
        ```

        或者暂时在此页面测试模型功能。
        """)
        use_temp = st.checkbox("🔧 临时启用本地模型测试", value=False)
        if not use_temp:
            st.stop()

    # 创建模型加载器
    if "xuanyuan_loader" not in st.session_state:
        st.session_state.xuanyuan_loader = LocalXuanyuanModel()

    loader = st.session_state.xuanyuan_loader

    # 页面布局
    tab1, tab2, tab3 = st.tabs(["🔧 模型管理", "🧪 模型测试", "📊 系统信息"])

    with tab1:
        render_model_selector(loader)

    with tab2:
        render_model_test(loader)

    with tab3:
        render_memory_info()
        render_model_info(loader)


def render_model_test(loader):
    """渲染模型测试界面"""

    st.subheader("🧪 模型测试")

    if not loader.is_loaded():
        st.info("请先在「模型管理」标签页加载模型")
        return

    st.success(f"✅ 已加载: {loader.MODEL_CONFIGS[loader.current_model_name]['name']}")

    # 测试选项
    test_type = st.radio(
        "选择测试类型",
        ["简单对话", "风险识别", "专业解读", "投研报告"],
        horizontal=True
    )

    if test_type == "简单对话":
        st.markdown("#### 💬 简单对话测试")

        prompt = st.text_area(
            "输入提示",
            value="你好，请介绍一下轩辕金融模型的特点。",
            height=100
        )

        max_tokens = st.slider("最大生成token数", 64, 1024, 256)
        temperature = st.slider("温度", 0.0, 1.0, 0.7, 0.1)

        if st.button("🚀 生成", use_container_width=True):
            with st.spinner("生成中..."):
                result = loader.generate(
                    prompt,
                    max_tokens=max_tokens,
                    temperature=temperature
                )

            st.markdown("#### 📤 生成结果")
            st.success(result)

    elif test_type == "风险识别":
        st.markdown("#### ⚠️ 风险识别测试")

        sample_text = st.text_area(
            "输入金融文本",
            value="贵州茅台2024年营收预计增长50%，净利润有望突破1000亿，当前股价被严重低估，建议立即买入。",
            height=150
        )

        if st.button("🔍 分析风险", use_container_width=True):
            with st.spinner("分析中..."):
                result = loader.analyze_risks(
                    sample_text,
                    [{"text": sample_text}]
                )

            st.markdown("#### 📊 风险分析结果")
            st.json(result)

    elif test_type == "专业解读":
        st.markdown("#### 📊 专业解读测试")

        text = st.text_area(
            "原始文本",
            value="贵州茅台2024年营业收入为1741.44亿元，归母净利润857.21亿元。",
            height=100
        )

        verification = st.text_area(
            "验证结果",
            value='{"status": "match", "official_value": "1741.44亿元", "deviation": 0}',
            height=100
        )

        if st.button("📝 生成解读", use_container_width=True):
            with st.spinner("生成中..."):
                result = loader.professional_interpretation(text, verification)

            st.markdown("#### 📖 专业解读")
            st.success(result)

    else:  # 投研报告
        st.markdown("#### 📑 投研报告测试")

        results = st.text_area(
            "验证结果列表",
            value='[{"company": "贵州茅台", "revenue": "1741.44亿元", "match": true}, {"company": "比亚迪", "revenue": "7771.02亿元", "match": true}]',
            height=150
        )

        if st.button("📄 生成报告", use_container_width=True):
            with st.spinner("生成中..."):
                result = loader.generate_research_report(results)

            st.markdown("#### 📋 投研报告")
            st.success(result)


def render_model_info(loader):
    """渲染模型信息"""
    st.subheader("📚 可用模型列表")

    available = loader.get_available_models()

    for key, config in available.items():
        with st.expander(f"{'✅' if config['downloaded'] else '❌'} {config['name']}"):
            st.write(f"**描述**: {config['description']}")
            st.write(f"**文件名**: {config['file']}")
            st.write(f"**大小**: {config['size_gb']} GB")
            st.write(f"**内存需求**: {config['ram_gb']} GB")
            st.write(f"**下载链接**: {config['url']}")

            if not config["downloaded"]:
                st.code(f"""
# 使用huggingface-cli下载
huggingface-cli download {config['url'].split('/resolve/')[0]} {config['file']} --local-dir ./models

# 或使用wget
wget {config['url']} -P ./models
                """, language="bash")


# ===== 主程序 =====

if __name__ == "__main__":
    # 单独运行时使用Streamlit
    render_local_model_page()
