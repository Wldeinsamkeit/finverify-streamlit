"""在线 LLM 调用适配层。"""

import requests

from config import (
    DISABLE_RESPONSE_STORAGE,
    LLM_API_KEY,
    LLM_BASE_URL,
    LLM_MODEL,
    LLM_PROVIDER_NAME,
    LLM_REASONING_EFFORT,
    LLM_REVIEW_MODEL,
    LLM_WIRE_API,
    MODEL_PROVIDER,
)

REQUEST_TIMEOUT = 90


def llm_provider_label() -> str:
    return LLM_PROVIDER_NAME or LLM_MODEL


def llm_available() -> bool:
    return bool(LLM_API_KEY)


def format_llm_error(error: Exception | str) -> str:
    message = str(error)
    provider = llm_provider_label()
    lower_message = message.lower()
    if "code': '1113" in message or "余额不足" in message or "无可用资源包" in message:
        return f"{provider} 账户额度不足或当前模型无可用资源包，请确认中转平台/API 余额与模型权限。"
    if "429" in message:
        return f"{provider} 接口限流或额度异常：{message}"
    if "401" in message or "invalid" in lower_message or "unauthorized" in lower_message:
        return f"{provider} API Key 无效或无权限，请检查 LLM_API_KEY / FAC_API_KEY / ZHIPU_API_KEY。"
    return message


def generate_text(
    user_prompt: str,
    system_prompt: str = "",
    max_tokens: int = 2000,
    use_review_model: bool = False,
) -> str:
    if not LLM_API_KEY:
        raise RuntimeError("未配置 LLM_API_KEY 或 FAC_API_KEY")

    model = LLM_REVIEW_MODEL if use_review_model else LLM_MODEL

    if LLM_WIRE_API.lower() == "responses":
        return _generate_with_responses(model, system_prompt, user_prompt, max_tokens)
    return _generate_with_chat_completions(model, system_prompt, user_prompt, max_tokens)


def _generate_with_responses(
    model: str,
    system_prompt: str,
    user_prompt: str,
    max_tokens: int,
) -> str:
    input_messages = []
    if system_prompt:
        input_messages.append({"role": "system", "content": system_prompt})
    input_messages.append({"role": "user", "content": user_prompt})

    kwargs = {
        "model": model,
        "input": input_messages,
        "max_output_tokens": max_tokens,
    }
    if LLM_REASONING_EFFORT:
        kwargs["reasoning"] = {"effort": LLM_REASONING_EFFORT}
    if DISABLE_RESPONSE_STORAGE:
        kwargs["store"] = False

    response = _post_json("responses", kwargs)
    return _extract_response_text(response)


def _generate_with_chat_completions(
    model: str,
    system_prompt: str,
    user_prompt: str,
    max_tokens: int,
) -> str:
    messages = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    messages.append({"role": "user", "content": user_prompt})
    response = _post_json(
        "chat/completions",
        {
            "model": model,
            "messages": messages,
            "temperature": 0,
            "max_tokens": max_tokens,
            "stream": False,
        },
    )
    return response["choices"][0]["message"]["content"].strip()


def _post_json(path: str, payload: dict) -> dict:
    response = requests.post(
        _endpoint(path),
        headers={
            "Authorization": f"Bearer {LLM_API_KEY}",
            "Content-Type": "application/json",
        },
        json=payload,
        timeout=REQUEST_TIMEOUT,
    )
    if response.status_code >= 400:
        raise RuntimeError(f"HTTP {response.status_code}: {response.text[:1000]}")

    data = response.json()
    if isinstance(data, dict) and data.get("error"):
        raise RuntimeError(str(data["error"]))
    return data


def _endpoint(path: str) -> str:
    base_url = LLM_BASE_URL.rstrip("/")
    if MODEL_PROVIDER.strip().upper() == "FAC" and not base_url.endswith("/v1"):
        base_url = f"{base_url}/v1"
    return f"{base_url}/{path.lstrip('/')}"


def _extract_response_text(response) -> str:
    output_text = getattr(response, "output_text", None)
    if output_text:
        return output_text.strip()

    chunks = []
    for item in getattr(response, "output", []) or []:
        for content in getattr(item, "content", []) or []:
            text = getattr(content, "text", None)
            if text:
                chunks.append(text)
    if chunks:
        return "\n".join(chunks).strip()

    if isinstance(response, dict):
        if response.get("output_text"):
            return str(response["output_text"]).strip()
        for item in response.get("output", []) or []:
            for content in item.get("content", []) or []:
                text = content.get("text")
                if text:
                    chunks.append(text)
    return "\n".join(chunks).strip()
