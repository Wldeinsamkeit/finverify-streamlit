"""
轩辕模型本地加载模块
使用llama-cpp-python加载GGUF量化版本的轩辕模型
适用于MacBook Air (M1/M2)
"""

import os
from pathlib import Path
from typing import Optional, Dict, Any
import streamlit as st

# 检查是否安装了llama-cpp-python
try:
    from llama_cpp import Llama
    LLAMA_AVAILABLE = True
except ImportError:
    LLAMA_AVAILABLE = False
    Llama = None


class LocalXuanyuanModel:
    """轩辕模型本地加载器"""

    # 模型配置
    MODEL_CONFIGS = {
        "xuanyuan-6b-q4": {
            "name": "轩辕-6B Q4量化版",
            "file": "xuanyuan-6b-q4_k_m.gguf",
            "url": "https://huggingface.co/Duxiaoman-DI/XuanYuan-6B-GGUF/resolve/main/xuanyuan-6b-q4_k_m.gguf",
            "size_gb": 3.8,
            "ram_gb": 6,
            "description": "推荐：6B参数Q4量化，约3.8GB，需要6GB RAM"
        },
        "xuanyuan-6b-q5": {
            "name": "轩辕-6B Q5量化版",
            "file": "xuanyuan-6b-q5_k_m.gguf",
            "url": "https://huggingface.co/Duxiaoman-DI/XuanYuan-6B-GGUF/resolve/main/xuanyuan-6b-q5_k_m.gguf",
            "size_gb": 4.5,
            "ram_gb": 7,
            "description": "更高精度：6B参数Q5量化，约4.5GB，需要7GB RAM"
        },
        "xuanyuan-13b-q4": {
            "name": "轩辕-13B Q4量化版",
            "file": "xuanyuan-13b-q4_k_m.gguf",
            "url": "https://huggingface.co/Duxiaoman-DI/XuanYuan-13B-GGUF/resolve/main/xuanyuan-13b-q4_k_m.gguf",
            "size_gb": 7.8,
            "ram_gb": 10,
            "description": "高性能：13B参数Q4量化，约7.8GB，需要10GB RAM（不推荐8GB内存MacBook）"
        }
    }

    def __init__(self, model_dir: str = None):
        """
        初始化轩辕模型加载器

        Args:
            model_dir: 模型存放目录，默认为 ./models
        """
        if model_dir is None:
            model_dir = os.path.join(os.path.dirname(__file__), "models")

        self.model_dir = Path(model_dir)
        self.model_dir.mkdir(parents=True, exist_ok=True)

        self.model: Optional[Llama] = None
        self.current_model_name: Optional[str] = None

    @staticmethod
    def check_dependencies() -> tuple[bool, str]:
        """检查依赖是否安装"""
        if not LLAMA_AVAILABLE:
            return False, """
            ❌ llama-cpp-python 未安装

            请运行以下命令安装：

            **对于Mac M1/M2/M3 (Apple Silicon):**
            ```bash
            CMAKE_ARGS="-DLLAMA_METAL=on" pip install llama-cpp-python
            ```

            **对于Mac Intel:**
            ```bash
            pip install llama-cpp-python
            ```

            安装后重启应用即可。
            """
        return True, "✅ 依赖检查通过"

    def get_available_models(self) -> Dict[str, Any]:
        """获取可用的模型配置"""
        available = {}
        for key, config in self.MODEL_CONFIGS.items():
            model_path = self.model_dir / config["file"]
            available[key] = {
                **config,
                "downloaded": model_path.exists()
            }
        return available

    def get_model_path(self, model_key: str) -> Path:
        """获取模型文件路径"""
        if model_key not in self.MODEL_CONFIGS:
            raise ValueError(f"未知模型: {model_key}")
        return self.model_dir / self.MODEL_CONFIGS[model_key]["file"]

    def load_model(self, model_key: str = "xuanyuan-6b-q4",
                   n_ctx: int = 4096,
                   n_gpu_layers: int = -1) -> Optional[str]:
        """
        加载轩辕模型

        Args:
            model_key: 模型键名
            n_ctx: 上下文长度
            n_gpu_layers: GPU层数，-1表示全部使用GPU

        Returns:
            错误信息，成功返回None
        """
        if not LLAMA_AVAILABLE:
            return "llama-cpp-python 未安装，请先安装依赖"

        model_path = self.get_model_path(model_key)

        if not model_path.exists():
            return f"模型文件不存在: {model_path.name}\n请先下载模型"

        try:
            # 检查内存
            import psutil
            available_ram_gb = psutil.virtual_memory().available / (1024**3)
            required_ram = self.MODEL_CONFIGS[model_key]["ram_gb"]

            if available_ram_gb < required_ram:
                return f"⚠️ 内存不足！\n可用: {available_ram_gb:.1f}GB\n需要: {required_ram}GB"

            # 卸载旧模型
            if self.model is not None:
                del self.model
                self.model = None

            # 加载新模型
            with st.spinner(f"正在加载 {self.MODEL_CONFIGS[model_key]['name']}..."):
                self.model = Llama(
                    model_path=str(model_path),
                    n_ctx=n_ctx,
                    n_gpu_layers=n_gpu_layers,  # 使用Metal加速
                    verbose=False,
                    n_threads=4  # M1/M2通常4-8个性能核心
                )

            self.current_model_name = model_key
            return None

        except Exception as e:
            return f"加载模型失败: {str(e)}"

    def is_loaded(self) -> bool:
        """检查模型是否已加载"""
        return self.model is not None

    def generate(self, prompt: str,
                 max_tokens: int = 512,
                 temperature: float = 0.7,
                 top_p: float = 0.9) -> str:
        """
        生成文本

        Args:
            prompt: 输入提示
            max_tokens: 最大生成token数
            temperature: 温度参数
            top_p: top_p采样参数

        Returns:
            生成的文本
        """
        if self.model is None:
            return "错误：模型未加载"

        try:
            output = self.model(
                prompt,
                max_tokens=max_tokens,
                temperature=temperature,
                top_p=top_p,
                echo=False
            )
            return output["choices"][0]["text"].strip()
        except Exception as e:
            return f"生成失败: {str(e)}"

    # ===== 金融分析专用方法 =====

    def analyze_risks(self, text: str, claims: list) -> Dict[str, Any]:
        """
        风险识别分析

        Args:
            text: 原始文本
            claims: 提取的数据声明

        Returns:
            风险分析结果
        """
        if self.model is None:
            return {"error": "模型未加载"}

        prompt = f"""你是一个专业的金融风险分析师。请分析以下文本中的风险因素。

原始文本：
{text}

提取的数据声明：
{claims}

请分析以下风险：
1. 逻辑矛盾
2. 夸大宣传
3. 未披露风险
4. 预测性陈述的可靠性
5. 数据来源的可信度

以JSON格式返回分析结果。"""

        result = self.generate(
            prompt,
            max_tokens=1024,
            temperature=0.3
        )

        return {
            "analysis": result,
            "model": self.current_model_name
        }

    def professional_interpretation(self, text: str,
                                    verification_result: Dict) -> str:
        """
        生成专业解读

        Args:
            text: 原始文本
            verification_result: 验证结果

        Returns:
            专业解读文本
        """
        if self.model is None:
            return "错误：模型未加载"

        prompt = f"""你是一个专业的金融分析师。请对以下验证结果进行专业解读。

原始文本：
{text}

验证结果：
{verification_result}

请提供：
1. 数据真实性评估
2. 偏差原因分析（如有）
3. 投资价值分析
4. 专业建议

以简洁专业的语言撰写解读报告。"""

        return self.generate(
            prompt,
            max_tokens=1536,
            temperature=0.5
        )

    def generate_research_report(self, all_results: list) -> str:
        """
        生成投研报告

        Args:
            all_results: 所有验证结果

        Returns:
            投研报告文本
        """
        if self.model is None:
            return "错误：模型未加载"

        prompt = f"""你是一个专业的投资研究员。请基于以下验证结果生成投研报告。

验证结果：
{all_results}

请生成包含以下内容的报告：
1. 投资要点总结
2. 数据可靠性评级
3. 关键风险提示
4. 投资建议

以专业研报格式撰写。"""

        return self.generate(
            prompt,
            max_tokens=2048,
            temperature=0.6
        )


# ===== Streamlit界面辅助函数 =====

def render_model_selector(model_loader: LocalXuanyuanModel):
    """渲染模型选择器界面"""
    st.subheader("🔧 本地轩辕模型设置")

    # 检查依赖
    deps_ok, deps_msg = model_loader.check_dependencies()
    if not deps_ok:
        st.error(deps_msg)
        st.stop()
        return

    # 获取可用模型
    available_models = model_loader.get_available_models()

    # 显示当前状态
    if model_loader.is_loaded():
        st.success(f"✅ 已加载: {model_loader.MODEL_CONFIGS[model_loader.current_model_name]['name']}")
    else:
        st.info("📥 未加载模型，请选择一个模型进行加载")

    # 模型选择
    col1, col2 = st.columns([2, 1])

    with col1:
        model_options = []
        for key, config in available_models.items():
            status = "✅" if config["downloaded"] else "❌"
            model_options.append(f"{status} {config['name']} ({config['size_gb']}GB)")

        selected_idx = st.selectbox(
            "选择模型",
            range(len(available_models)),
            format_func=lambda i: model_options[i]
        )
        model_key = list(available_models.keys())[selected_idx]

    with col2:
        if st.button("🔄 加载模型", use_container_width=True):
            with st.spinner("加载中..."):
                error = model_loader.load_model(model_key)
                if error:
                    st.error(error)
                else:
                    st.success("模型加载成功！")
                    st.rerun()

    # 模型详情
    config = available_models[model_key]
    with st.expander("📋 模型详情"):
        st.write(f"**描述**: {config['description']}")
        st.write(f"**文件名**: {config['file']}")
        st.write(f"**大小**: {config['size_gb']} GB")
        st.write(f"**内存需求**: {config['ram_gb']} GB")

    # 下载说明
    if not config["downloaded"]:
        st.warning("⚠️ 模型未下载")
        st.code(f"""
# 下载模型（使用huggingface-cli）
huggingface-cli download {config['url'].split('/resolve/')[0]} --local-dir {model_loader.model_dir}

# 或使用wget下载
wget {config['url']} -P {model_loader.model_dir}
        """, language="bash")


def render_memory_info():
    """渲染内存信息"""
    import psutil

    st.subheader("💾 系统内存信息")

    mem = psutil.virtual_memory()
    available_gb = mem.available / (1024**3)
    total_gb = mem.total / (1024**3)
    used_percent = mem.percent

    # 进度条
    st.progress(used_percent / 100)

    col1, col2, col3 = st.columns(3)
    col1.metric("总内存", f"{total_gb:.1f} GB")
    col2.metric("可用内存", f"{available_gb:.1f} GB")
    col3.metric("使用率", f"{used_percent:.1f}%")

    # 推荐
    if available_gb >= 10:
        st.success("✅ 内存充足，可以运行13B模型")
    elif available_gb >= 6:
        st.info("ℹ️ 内存适中，推荐6B Q4模型")
    else:
        st.error("❌ 内存不足，建议关闭其他应用后重试")


# ===== 测试代码 =====

if __name__ == "__main__":
    print("轩辕本地模型加载器测试")
    print("=" * 50)

    # 检查依赖
    ok, msg = LocalXuanyuanModel.check_dependencies()
    print(msg)

    if ok:
        # 创建加载器
        loader = LocalXuanyuanModel()

        # 显示可用模型
        models = loader.get_available_models()
        print("\n可用模型:")
        for key, config in models.items():
            print(f"  {key}: {config['name']} - {'已下载' if config['downloaded'] else '未下载'}")
