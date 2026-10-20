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


MODEL_TASKS = {"chat", "embedding", "asr", "tts", "decision"}
MODALITIES = {"text", "image", "audio", "video", "decisions"}


def _model_task(value: Any) -> str:
    task = str(value if value is not None else "").lower()
    return task if task in MODEL_TASKS else "chat"


def normalize_model_info(item: Mapping[str, Any]) -> dict[str, Any]:
    task = _model_task(item.get("task", item.get("type", "")))
    raw_caps = item.get("capabilities") if isinstance(item.get("capabilities"), dict) else {}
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
        "isRemote": bool(item.get("isRemote", False)),
        "isCustom": bool(item.get("isCustom", False)),
        "isAppModel": bool(item.get("isAppModel", False)),
    }
    if item.get("appBundleId") is not None:
        result["appBundleId"] = str(item["appBundleId"])
    return result


def normalize_app_model(item: Mapping[str, Any]) -> dict[str, Any]:
    raw_caps = item.get("capabilities") if isinstance(item.get("capabilities"), dict) else {}
    model_id = str(item.get("id", ""))
    result: dict[str, Any] = {
        "id": model_id,
        # 旧网关不返回 qualifiedId，此时它按裸 id 路由，所以回退为 id。
        "qualifiedId": str(item.get("qualifiedId") or model_id),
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
    return result


def _modalities(value: Any) -> list[str]:
    if not isinstance(value, list) or not value:
        return ["text"]
    result = [str(item).lower() for item in value if str(item).lower() in MODALITIES]
    return result or ["text"]
