import os
from pathlib import Path


def _load_local_env_file() -> dict:
    env_path = Path(__file__).with_name(".env")
    if not env_path.exists():
        return {}
    values = {}
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def _get_streamlit_secret(key: str) -> str:
    try:
        import streamlit as st
        return str(st.secrets.get(key, "") or "")
    except Exception:
        return ""


def _get_config_value(key: str, default: str = "") -> str:
    value = os.getenv(key) or _get_streamlit_secret(key) or _LOCAL_ENV.get(key, "") or default
    placeholders = {"你的智谱APIKey", "你的APIKey", "your_api_key", "YOUR_API_KEY"}
    return "" if value.strip() in placeholders else value


def _get_bool_config(key: str, default: bool) -> bool:
    value = _get_config_value(key, "")
    if value == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _get_provider_config_value(provider_key: str, generic_key: str, default: str, blocked_values: set[str] | None = None) -> str:
    provider_value = _get_config_value(provider_key, "")
    if provider_value:
        return provider_value
    generic_value = _get_config_value(generic_key, "")
    if generic_value and generic_value not in (blocked_values or set()):
        return generic_value
    return default


_LOCAL_ENV = _load_local_env_file()

# ============================================================
# 数验 FinVerify 配置文件
# ============================================================

# ========== 双模型配置 ==========

# 在线 LLM 配置（用于数据提取和专业分析）
# MODEL_PROVIDER 可选：FAC / ZHIPU / OPENAI_COMPAT
MODEL_PROVIDER = _get_config_value("MODEL_PROVIDER", "FAC")
_PROVIDER_KEY = MODEL_PROVIDER.strip().upper()

if _PROVIDER_KEY == "ZHIPU":
    LLM_PROVIDER_NAME = _get_provider_config_value("ZHIPU_PROVIDER_NAME", "LLM_PROVIDER_NAME", "智谱 GLM", {"ChatGPT 5.5"})
    LLM_API_KEY = _get_config_value("ZHIPU_API_KEY", "") or _get_config_value("LLM_API_KEY", "")
    LLM_BASE_URL = _get_provider_config_value("ZHIPU_BASE_URL", "LLM_BASE_URL", "https://open.bigmodel.cn/api/paas/v4", {"https://code.codingplay.top"})
    LLM_MODEL = _get_provider_config_value("ZHIPU_MODEL", "LLM_MODEL", "glm-5.1", {"gpt-5.5"})
    LLM_WIRE_API = _get_provider_config_value("ZHIPU_WIRE_API", "LLM_WIRE_API", "chat", {"responses"})
elif _PROVIDER_KEY == "FAC":
    LLM_PROVIDER_NAME = _get_config_value("LLM_PROVIDER_NAME", "ChatGPT 5.5")
    LLM_API_KEY = _get_config_value("FAC_API_KEY", "") or _get_config_value("LLM_API_KEY", "")
    LLM_BASE_URL = _get_config_value("LLM_BASE_URL", "https://code.codingplay.top")
    LLM_MODEL = _get_config_value("LLM_MODEL", "gpt-5.5")
    LLM_WIRE_API = _get_config_value("LLM_WIRE_API", "responses")
else:
    LLM_PROVIDER_NAME = _get_config_value("LLM_PROVIDER_NAME", MODEL_PROVIDER)
    LLM_API_KEY = _get_config_value("LLM_API_KEY", "")
    LLM_BASE_URL = _get_config_value("LLM_BASE_URL", "")
    LLM_MODEL = _get_config_value("LLM_MODEL", "")
    LLM_WIRE_API = _get_config_value("LLM_WIRE_API", "chat")

LLM_REVIEW_MODEL = _get_config_value("LLM_REVIEW_MODEL", LLM_MODEL)
LLM_REASONING_EFFORT = _get_config_value("LLM_REASONING_EFFORT", "xhigh" if _PROVIDER_KEY == "FAC" else "")
DISABLE_RESPONSE_STORAGE = _get_bool_config("DISABLE_RESPONSE_STORAGE", True)

# 主备模型配置：例如 MODEL_PROVIDER=ZHIPU，LLM_FALLBACK_PROVIDER=FAC
LLM_FALLBACK_PROVIDER = _get_config_value("LLM_FALLBACK_PROVIDER", "")
FAC_API_KEY = _get_config_value("FAC_API_KEY", "")
FAC_BASE_URL = _get_config_value("FAC_BASE_URL", "https://code.codingplay.top")
FAC_MODEL = _get_config_value("FAC_MODEL", "gpt-5.5")
FAC_REVIEW_MODEL = _get_config_value("FAC_REVIEW_MODEL", FAC_MODEL)
FAC_WIRE_API = _get_config_value("FAC_WIRE_API", "responses")
FAC_REASONING_EFFORT = _get_config_value("FAC_REASONING_EFFORT", "xhigh")
ZHIPU_API_KEY = _get_config_value("ZHIPU_API_KEY", "")
ZHIPU_BASE_URL = _get_config_value("ZHIPU_BASE_URL", "https://open.bigmodel.cn/api/paas/v4")
ZHIPU_MODEL = _get_config_value("ZHIPU_MODEL", "glm-5.1")
ZHIPU_REVIEW_MODEL = _get_config_value("ZHIPU_REVIEW_MODEL", ZHIPU_MODEL)
ZHIPU_WIRE_API = _get_config_value("ZHIPU_WIRE_API", "chat")

# ========== 功能开关 ==========

# 是否启用在线模型语义提取。True = 提取效果更好，会产生 API 调用成本。
ENABLE_AI_EXTRACTION = True

# 是否启用双模型专业分析
ENABLE_PROFESSIONAL_ANALYSIS = True  # True = 基础验证后追加模型分析, False = 仅基础验证

# 专业分析功能开关
ENABLE_RISK_ANALYSIS = True  # 风险识别
ENABLE_PROFESSIONAL_INTERPRETATION = True  # 专业解读
ENABLE_RESEARCH_REPORT = _get_bool_config("ENABLE_RESEARCH_REPORT", False)  # 投研报告
ENABLE_LLM_ANALYSIS = _get_bool_config("ENABLE_LLM_ANALYSIS", True)  # 在线 LLM 通用分析
ENABLE_ZHIPU_ANALYSIS = ENABLE_LLM_ANALYSIS  # 兼容旧变量名
ENABLE_XUANYUAN_ANALYSIS = False  # 轩辕金融专家复核（本地模型可用时启用）
ENABLE_MODEL_CROSS_ANALYSIS = True  # 生成在线 LLM + 轩辕交叉结论

# 增强分析模板开关
ENABLE_LOGIC_CHECKS = True  # 多指标逻辑校验
ENABLE_TREND_CHECKS = True  # 历史趋势异常检测
ENABLE_MISLEADING_CHECK = True  # 误导性信息识别
ENABLE_USER_FEEDBACK = True  # 用户反馈积累
ENABLE_ACCUMULATION_CACHE = _get_bool_config("ENABLE_ACCUMULATION_CACHE", True)  # 已验证结果积累复用
VERIFICATION_CACHE_TTL_DAYS = int(_get_config_value("VERIFICATION_CACHE_TTL_DAYS", "30") or "30")

# ========== 轩辕本地模型配置 ==========

# 是否使用本地轩辕模型（需要先安装llama-cpp-python和下载模型）
USE_LOCAL_MODEL = False  # 改为True启用本地模型

# 本地模型配置
LOCAL_MODEL_KEY = "xuanyuan-6b-q4"  # 模型键名: xuanyuan-6b-q4 (推荐) / xuanyuan-6b-q5
LOCAL_MODEL_PATH = "models/xuanyuan/XuanYuan-6B-Chat.Q4_K_M.gguf"
LOCAL_MODEL_N_CTX = 4096  # 上下文长度
LOCAL_MODEL_N_GPU = -1  # GPU层数 (-1=全部使用GPU, 0=仅CPU)
LOCAL_MODEL_MAX_TOKENS = 512  # 最大生成token数
XUANYUAN_ANALYSIS_MAX_TOKENS = 900  # 轩辕金融复核最大生成token数

# 轩辕在线API配置（暂不可用 - 轩辕模型无官方在线API）
XUANYUAN_API_KEY = ""
XUANYUAN_SECRET_KEY = ""

# ========== 验证配置 ==========

# 偏差阈值（百分比）
# 声明值与真实值偏差在此范围内视为"一致"
TOLERANCE_PERCENT = 5.0

# 巨潮资讯网 API（公开接口）
CNINFO_BASE_URL = "http://www.cninfo.com.cn/new/disclosure"

# 是否优先使用本地缓存
# False = 优先从东方财富 API 实时获取，失败回退本地缓存
# True  = 仅使用本地缓存（离线模式）
USE_LOCAL_CACHE = False




# 在线数据源配置
ONLINE_TIMEOUT = 10  # API 超时时间（秒）
