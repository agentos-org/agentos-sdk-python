from __future__ import annotations

from typing import Any, Mapping


CHAT_FIELD_ALIASES = {
    "toolChoice": "tool_choice",
    "maxTokens": "max_tokens",
    "topP": "top_p",
    "presencePenalty": "presence_penalty",
    "frequencyPenalty": "frequency_penalty",
    "logitBias": "logit_bias",
    "responseFormat": "response_format",
    "streamOptions": "stream_options",
    "topLogprobs": "top_logprobs",
    "reasoningEffort": "reasoning_effort",
    "enableThinking": "enable_thinking",
}


def normalize_llm_config(config: Mapping[str, Any] | None) -> dict[str, Any] | None:
    if not config:
        return None
    return {
        "modelId": config.get("modelId"),
        "baseUrl": config.get("baseUrl"),
        "apiKey": config.get("apiKey"),
        "model": config.get("model"),
        "temperature": config.get("temperature", 0),
        "maxTokens": config.get("maxTokens", 4096),
        "contextWindowSize": config.get("contextWindowSize"),
        "topP": config.get("topP", 1),
        "supportsToolCall": config.get(
            "supportsToolCall", config.get("supportsToolCalling", True)
        ),
        "supportsReasoning": config.get(
            "supportsReasoning", config.get("supportsDeepThinking", True)
        ),
    }


def normalize_simple_capability(capability: Mapping[str, Any]) -> dict[str, Any]:
    result = dict(capability)
    normalized = normalize_llm_config(capability.get("llmConfig"))
    if normalized is None:
        result.pop("llmConfig", None)
    else:
        result["llmConfig"] = normalized
    return result


def normalize_capability(capability: Mapping[str, Any]) -> dict[str, Any]:
    result = normalize_simple_capability(capability)
    result["timeoutSeconds"] = capability.get("timeoutSeconds", 3600)
    result["taskPipelineStrategy"] = capability.get("taskPipelineStrategy", "parallel")
    if "llmConfigList" in capability and capability["llmConfigList"] is not None:
        result["llmConfigList"] = [normalize_llm_config(item) for item in capability["llmConfigList"]]
    return result


def normalize_user_task(user_task: Mapping[str, Any]) -> dict[str, Any]:
    result = dict(user_task)
    normalized = normalize_llm_config(user_task.get("llmConfig"))
    if normalized is None:
        result.pop("llmConfig", None)
    else:
        result["llmConfig"] = normalized
    return result


def cron_create_defaults(request: Mapping[str, Any]) -> dict[str, Any]:
    spec = dict(request.get("spec", {}))
    spec["timeoutSeconds"] = spec.get("timeoutSeconds", 3600)
    return {
        "concurrency": "skipIfRunning",
        "enabled": True,
        **dict(request),
        "spec": spec,
    }


def serialize_chat_request(request: Mapping[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in request.items():
        result[CHAT_FIELD_ALIASES.get(key, key)] = value
    return result


def normalize_agent_event_name(event_type: str) -> str:
    if event_type == "agentmessage":
        return "message"
    if event_type == "agentmessagechunk":
        return "chunk"
    return event_type


MODEL_TASKS = {"chat", "embedding", "asr", "tts", "decision", "image", "video", "music"}
MODALITIES = {"text", "image", "audio", "video", "decisions"}
MODEL_SOURCES = {"local", "platform", "custom", "app"}
# Wire values of ``billingType`` (the same as the AgentOS server's model list); parsing is case-insensitive.
MODEL_BILLING_TYPES = {"free", "in plan", "pay as you go", "benefit card"}


def _model_task(value: Any) -> str:
    task = str(value if value is not None else "").lower()
    return task if task in MODEL_TASKS else "chat"


def _model_source(
    value: Any, *, is_remote: bool, is_custom: bool, is_app_model: bool
) -> str:
    """Return the model's mutually exclusive origin.

    The gateway's ``source`` wins. When it is missing or unknown (older
    gateways), derive it from the legacy flags with the gateway's rules: an app
    model is always ``app``; otherwise a non-remote model is ``local``, a remote
    custom model is ``custom`` and any other remote model is ``platform``.
    """
    if value is not None:
        parsed = str(value).strip().lower()
        if parsed in MODEL_SOURCES:
            return parsed
    if is_app_model:
        return "app"
    if not is_remote:
        return "local"
    return "custom" if is_custom else "platform"


def normalize_model_info(item: Mapping[str, Any]) -> dict[str, Any]:
    task = _model_task(item.get("task", item.get("type", "")))
    raw_caps = item.get("capabilities") if isinstance(item.get("capabilities"), dict) else {}
    is_remote = bool(item.get("isRemote", False))
    is_custom = bool(item.get("isCustom", False))
    is_app_model = bool(item.get("isAppModel", False))
    result: dict[str, Any] = {
        "id": str(item.get("id", "")),
        "name": str(item.get("name", "")),
        "alias": str(item.get("alias", "")),
        "description": item.get("description"),
        "task": task,
        "contextWindowSize": item.get("contextWindowSize"),
        "input": _modalities(item.get("input")),
        "output": _modalities(item.get("output")),
        "capabilities": {
            "vision": bool(raw_caps.get("vision")),
            "tool_call": bool(raw_caps.get("tool_call")),
            "stream": bool(raw_caps.get("stream", True)),
            "reasoning": bool(raw_caps.get("reasoning", False)),
        },
        "isRemote": is_remote,
        "isCustom": is_custom,
        "source": _model_source(
            item.get("source"),
            is_remote=is_remote,
            is_custom=is_custom,
            is_app_model=is_app_model,
        ),
        "isAppModel": is_app_model,
    }
    if item.get("maxOutputTokens") is not None:
        result["maxOutputTokens"] = item["maxOutputTokens"]
    if item.get("appBundleId") is not None:
        result["appBundleId"] = str(item["appBundleId"])
    # 网关没有给出（或为空白）的 appName 不臆造，调用方可回退到 appBundleId。
    app_name = str(item["appName"]).strip() if item.get("appName") is not None else ""
    if app_name:
        result["appName"] = app_name
    # The billing fields are the server's own: only system models carry them, and missing, blank and
    # unknown values are dropped. Benefit card models keep source "platform"; ``cardName`` names the card.
    billing_type = str(item.get("billingType") or "").strip().lower()
    if billing_type in MODEL_BILLING_TYPES:
        result["billingType"] = billing_type
    for key in ("cardName", "planNameZh", "planNameEn"):
        value = str(item[key]).strip() if item.get(key) is not None else ""
        if value:
            result[key] = value
    if item.get("provider"):
        result["provider"] = str(item["provider"])
    model_endpoints = _model_endpoints(item)
    if model_endpoints is not None:
        result["modelEndpoints"] = model_endpoints
    return result


def normalize_app_model(item: Mapping[str, Any]) -> dict[str, Any]:
    raw_caps = item.get("capabilities") if isinstance(item.get("capabilities"), dict) else {}
    result: dict[str, Any] = {
        "id": str(item.get("id", "")),
        "name": str(item.get("name", "")),
        "alias": str(item.get("alias", "")),
        "description": str(item.get("description") or ""),
        "task": _model_task(item.get("task")),
        "provider": str(item.get("provider") or ""),
        "input": _modalities(item.get("input")),
        "output": _modalities(item.get("output")),
        "capabilities": {
            "stream": bool(raw_caps.get("stream", True)),
            "tool_call": bool(raw_caps.get("tool_call", False)),
            "reasoning": bool(raw_caps.get("reasoning", False)),
        },
        "hasApiKey": bool(item.get("hasApiKey", False)),
        "isDisabled": bool(item.get("isDisabled", False)),
        "appBundleId": str(item.get("appBundleId") or ""),
        "appName": str(item.get("appName") or ""),
    }
    if item.get("baseUrl") is not None:
        result["baseUrl"] = str(item["baseUrl"])
    if item.get("contextWindowSize") is not None:
        result["contextWindowSize"] = item["contextWindowSize"]
    if item.get("maxOutputTokens") is not None:
        result["maxOutputTokens"] = item["maxOutputTokens"]
    model_endpoints = _model_endpoints(item)
    if model_endpoints is not None:
        result["modelEndpoints"] = model_endpoints
    return result


def _model_endpoints(item: Mapping[str, Any]) -> list[str] | None:
    paths = item.get("modelEndpoints")
    if isinstance(paths, list):
        return list(dict.fromkeys(path.strip() for path in paths if isinstance(path, str) and path.strip()))
    legacy = item.get("endpointProtocol")
    return [legacy.strip()] if isinstance(legacy, str) and legacy.strip() else None


def _modalities(value: Any) -> list[str]:
    if not isinstance(value, list) or not value:
        return ["text"]
    result = [str(item).lower() for item in value if str(item).lower() in MODALITIES]
    return result or ["text"]
