"""在线 LLM 调用适配层。"""

import requests

from config import (
    FAC_API_KEY,
    FAC_BASE_URL,
    FAC_MODEL,
    FAC_REASONING_EFFORT,
    FAC_REVIEW_MODEL,
    FAC_WIRE_API,
    DISABLE_RESPONSE_STORAGE,
    LLM_API_KEY,
    LLM_BASE_URL,
    LLM_FALLBACK_PROVIDER,
    LLM_MODEL,
    LLM_PROVIDER_NAME,
    LLM_REASONING_EFFORT,
    LLM_REVIEW_MODEL,
    LLM_WIRE_API,
    MODEL_PROVIDER,
    ZHIPU_API_KEY,
    ZHIPU_BASE_URL,
    ZHIPU_MODEL,
    ZHIPU_REVIEW_MODEL,
    ZHIPU_WIRE_API,
)

REQUEST_TIMEOUT = 90
LAST_USED_PROVIDER_LABEL = ""


def llm_provider_label() -> str:
    return LLM_PROVIDER_NAME or LLM_MODEL


def last_used_provider_label() -> str:
    return LAST_USED_PROVIDER_LABEL or llm_provider_label()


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
    global LAST_USED_PROVIDER_LABEL
    LAST_USED_PROVIDER_LABEL = ""
    providers = _provider_chain()
    errors = []
    for provider in providers:
        try:
            text = _generate_text_with_provider(
                provider,
                user_prompt=user_prompt,
                system_prompt=system_prompt,
                max_tokens=max_tokens,
                use_review_model=use_review_model,
            )
            LAST_USED_PROVIDER_LABEL = provider["label"]
            return text
        except Exception as exc:
            errors.append(f"{provider['label']}: {format_llm_error(exc)}")
            print(f"[LLM] {provider['label']} 调用失败，尝试备用模型：{format_llm_error(exc)}")
    raise RuntimeError("；".join(errors) if errors else "未配置可用的 LLM API Key")


def _generate_text_with_provider(
    provider: dict,
    user_prompt: str,
    system_prompt: str,
    max_tokens: int,
    use_review_model: bool,
) -> str:
    if not provider.get("api_key"):
        raise RuntimeError(f"未配置 {provider['label']} API Key")

    model = provider["review_model"] if use_review_model else provider["model"]
    if provider["wire_api"].lower() == "responses":
        return _generate_with_responses(provider, model, system_prompt, user_prompt, max_tokens)
    return _generate_with_chat_completions(provider, model, system_prompt, user_prompt, max_tokens)


def _generate_with_responses(
    provider: dict,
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
    if provider.get("reasoning_effort"):
        kwargs["reasoning"] = {"effort": provider["reasoning_effort"]}
    if DISABLE_RESPONSE_STORAGE:
        kwargs["store"] = False

    response = _post_json(provider, "responses", kwargs)
    return _extract_response_text(response)


def _generate_with_chat_completions(
    provider: dict,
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
        provider,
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


def _endpoint(provider: dict, path: str) -> str:
    base_url = provider["base_url"].rstrip("/")
    if provider["key"] == "FAC" and not base_url.endswith("/v1"):
        base_url = f"{base_url}/v1"
    return f"{base_url}/{path.lstrip('/')}"


def _post_json(provider: dict, path: str, payload: dict) -> dict:
    response = requests.post(
        _endpoint(provider, path),
        headers={
            "Authorization": f"Bearer {provider['api_key']}",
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


def _provider_chain() -> list[dict]:
    chain = []
    for key in (MODEL_PROVIDER, LLM_FALLBACK_PROVIDER):
        provider = _provider_from_key(key)
        if provider and provider["key"] not in [item["key"] for item in chain]:
            chain.append(provider)
    return chain


def _provider_from_key(key: str) -> dict | None:
    normalized = (key or "").strip().upper()
    if normalized == "ZHIPU":
        return {
            "key": "ZHIPU",
            "label": "智谱 GLM",
            "api_key": ZHIPU_API_KEY or LLM_API_KEY,
            "base_url": ZHIPU_BASE_URL,
            "model": ZHIPU_MODEL,
            "review_model": ZHIPU_REVIEW_MODEL,
            "wire_api": ZHIPU_WIRE_API,
            "reasoning_effort": "",
        }
    if normalized == "FAC":
        return {
            "key": "FAC",
            "label": "ChatGPT 5.5",
            "api_key": FAC_API_KEY or LLM_API_KEY,
            "base_url": FAC_BASE_URL,
            "model": FAC_MODEL,
            "review_model": FAC_REVIEW_MODEL,
            "wire_api": FAC_WIRE_API,
            "reasoning_effort": FAC_REASONING_EFFORT,
        }
    if normalized:
        return {
            "key": normalized,
            "label": LLM_PROVIDER_NAME,
            "api_key": LLM_API_KEY,
            "base_url": LLM_BASE_URL,
            "model": LLM_MODEL,
            "review_model": LLM_REVIEW_MODEL,
            "wire_api": LLM_WIRE_API,
            "reasoning_effort": LLM_REASONING_EFFORT,
        }
    return None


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
