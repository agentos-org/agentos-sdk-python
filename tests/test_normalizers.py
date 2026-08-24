import pytest

from agentos_sdk.normalizers import (
    cron_create_defaults,
    normalize_agent_event_name,
    normalize_capability,
    normalize_llm_config,
    normalize_model_info,
    normalize_user_task,
    serialize_chat_request,
)


def test_llm_config_defaults_and_legacy_aliases():
    config = normalize_llm_config(
        {"temperature": 0.5, "supportsToolCalling": False, "supportsDeepThinking": False}
    )

    assert config["temperature"] == 0.5
    assert config["maxTokens"] == 4096
    assert config["topP"] == 1
    assert config["supportsToolCall"] is False
    assert config["supportsReasoning"] is False
    assert "supportsToolCalling" not in config
    assert "supportsDeepThinking" not in config


def test_capability_and_user_task_defaults():
    capability = normalize_capability({"systemPrompt": "hello", "llmConfig": {"modelId": "qwen"}})
    task = normalize_user_task({"content": [], "llmConfig": {"temperature": 0.1}})

    assert capability["timeoutSeconds"] == 3600
    assert capability["taskPipelineStrategy"] == "parallel"
    assert capability["llmConfig"]["maxTokens"] == 4096
    assert task["llmConfig"]["supportsToolCall"] is True


def test_capability_preserves_inline_sub_agents():
    sub_agents = [
        {
            "name": "researcher",
            "capability": {
                "systemPrompt": "research",
                "subAgentList": [
                    {"name": "reader", "capability": {"systemPrompt": "read"}}
                ],
            },
        }
    ]

    capability = normalize_capability(
        {"systemPrompt": "root", "subAgentList": sub_agents}
    )

    assert capability["subAgentList"] == sub_agents
    assert "reflectPromptList" not in capability


def test_cron_and_chat_request_serialization():
    cron = cron_create_defaults(
        {
            "name": "daily",
            "schedule": "0 0 * * *",
            "spec": {"systemPrompt": "x", "content": []},
        }
    )
    chat = serialize_chat_request(
        {
            "model": "gpt",
            "messages": [],
            "maxTokens": 128,
            "toolChoice": "auto",
            "reasoningEffort": "medium",
            "enableThinking": True,
        }
    )

    assert cron["concurrency"] == "skipIfRunning"
    assert cron["enabled"] is True
    assert cron["spec"]["timeoutSeconds"] == 3600
    assert chat["max_tokens"] == 128
    assert chat["tool_choice"] == "auto"
    assert chat["reasoning_effort"] == "medium"
    assert chat["enable_thinking"] is True
    assert "maxTokens" not in chat


def test_event_and_model_info_normalization():
    assert normalize_agent_event_name("agentmessage") == "message"
    assert normalize_agent_event_name("agentmessagechunk") == "chunk"
    model = normalize_model_info({"id": "m1", "name": "M1", "alias": "m1", "task": "embedding"})

    assert model["task"] == "embedding"
    assert model["input"] == ["text"]
    assert model["capabilities"]["stream"] is True


@pytest.mark.parametrize(
    ("capabilities", "expected_reasoning"),
    [
        ({"reasoning": True}, True),
        ({"reasoning": False}, False),
        ({}, False),
    ],
)
def test_model_info_preserves_server_reasoning_capability(
    capabilities, expected_reasoning
):
    model = normalize_model_info(
        {
            "id": "m1",
            "name": "reasoning-looking-model-name",
            "task": "chat",
            "capabilities": capabilities,
        }
    )

    assert model["capabilities"]["reasoning"] is expected_reasoning
