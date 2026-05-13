# Streamlit Cloud 部署说明

## 入口文件

```text
app.py
```

## Secrets

在 Streamlit Cloud 的 `Manage app -> Settings -> Secrets` 中填写：

```toml
MODEL_PROVIDER = "FAC"
LLM_PROVIDER_NAME = "ChatGPT 5.5"
FAC_API_KEY = "替换成你的FAC中转APIKey"
LLM_BASE_URL = "https://code.codingplay.top"
LLM_MODEL = "gpt-5.5"
LLM_REVIEW_MODEL = "gpt-5.5"
LLM_WIRE_API = "responses"
LLM_REASONING_EFFORT = "xhigh"
DISABLE_RESPONSE_STORAGE = true
ENABLE_LLM_ANALYSIS = true
ENABLE_XUANYUAN_ANALYSIS = false
USE_LOCAL_MODEL = false
```

不要把真实 API Key 提交到 GitHub。

## 依赖

Streamlit Cloud 会读取根目录的 `requirements.txt` 自动安装依赖。
