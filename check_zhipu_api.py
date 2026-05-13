"""智谱 API 最小验证脚本。

使用方法：
1. 在 .env 中配置 MODEL_PROVIDER=ZHIPU 和 ZHIPU_API_KEY。
2. 运行：python3 check_zhipu_api.py
"""

from llm_client import generate_text, llm_provider_label
from config import LLM_API_KEY, LLM_BASE_URL, LLM_MODEL, LLM_WIRE_API, MODEL_PROVIDER


def main():
    print(f"provider={MODEL_PROVIDER}")
    print(f"label={llm_provider_label()}")
    print(f"base_url={LLM_BASE_URL}")
    print(f"model={LLM_MODEL}")
    print(f"wire_api={LLM_WIRE_API}")
    print(f"api_key_configured={bool(LLM_API_KEY)}")
    if not LLM_API_KEY:
        raise SystemExit("未配置 ZHIPU_API_KEY。请先在 .env 或 Streamlit Secrets 中填写。")
    text = generate_text("只回复 OK", max_tokens=32)
    print(f"response={text}")


if __name__ == "__main__":
    main()
