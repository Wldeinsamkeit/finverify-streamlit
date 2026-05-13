"""
本地大模型适配层。

当前用于把 OpenAI SDK 风格的提取任务切换到本地 GGUF 模型。
模型文件不存在、依赖未安装或加载失败时返回 None，让上层自动回退在线 API。
"""

import json
import os
import re
from functools import lru_cache

from config import LOCAL_MODEL_MAX_TOKENS, LOCAL_MODEL_N_CTX, LOCAL_MODEL_N_GPU, LOCAL_MODEL_PATH


def local_model_available() -> tuple[bool, str]:
    model_path = _resolve_model_path()
    if not os.path.exists(model_path):
        return False, f"模型文件不存在: {model_path}"

    try:
        import llama_cpp  # noqa: F401
    except ImportError:
        return False, "未安装 llama-cpp-python"

    return True, "可用"


def generate_with_local_model(system_prompt: str, user_prompt: str, max_tokens: int | None = None) -> str | None:
    available, reason = local_model_available()
    if not available:
        print(f"[本地模型] 跳过: {reason}")
        return None

    try:
        llm = _load_llm()
        prompt = _build_chat_prompt(system_prompt, user_prompt)
        output = llm(
            prompt,
            max_tokens=max_tokens or LOCAL_MODEL_MAX_TOKENS,
            temperature=0,
            stop=["</s>", "用户：", "User:"],
        )
        return output["choices"][0]["text"].strip()
    except Exception as e:
        print(f"[本地模型] 推理失败: {e}")
        return None


def parse_json_array(text: str) -> list[dict] | None:
    if not text:
        return None

    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.split("\n", 1)[1]
    if cleaned.endswith("```"):
        cleaned = cleaned[:-3]
    cleaned = cleaned.strip()

    try:
        value = json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"\[[\s\S]*\]", cleaned)
        if not match:
            return None
        try:
            value = json.loads(match.group(0))
        except json.JSONDecodeError:
            return None

    return value if isinstance(value, list) else None


@lru_cache(maxsize=1)
def _load_llm():
    from llama_cpp import Llama

    return Llama(
        model_path=_resolve_model_path(),
        n_ctx=LOCAL_MODEL_N_CTX,
        n_gpu_layers=LOCAL_MODEL_N_GPU,
        verbose=False,
    )


def _resolve_model_path() -> str:
    if os.path.isabs(LOCAL_MODEL_PATH):
        return LOCAL_MODEL_PATH
    return os.path.join(os.path.dirname(__file__), LOCAL_MODEL_PATH)


def _build_chat_prompt(system_prompt: str, user_prompt: str) -> str:
    return (
        "系统：\n"
        f"{system_prompt}\n\n"
        "用户：\n"
        f"{user_prompt}\n\n"
        "助手：\n"
    )
