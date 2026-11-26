import pytest

from agentos_sdk.normalizers import (
    cron_create_defaults,
    normalize_agent_event_name,
    normalize_app_model,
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


def test_model_info_keeps_decision_task_and_decisions_modality():
    model = normalize_model_info(
        {
            "id": "sys-1",
            "name": "systemone",
            "task": "decision",
            "input": ["text", "image"],
            "output": ["decisions"],
        }
    )

    assert model["task"] == "decision"
    assert model["input"] == ["text", "image"]
    assert model["output"] == ["decisions"]


def test_model_info_reports_app_model_ownership_only_when_present():
    plain = normalize_model_info({"id": "m1", "task": "chat"})
    owned = normalize_model_info(
        {"id": "m2", "task": "chat", "isAppModel": True, "appBundleId": "com.demo.app"}
    )

    assert plain["isAppModel"] is False
    assert "appBundleId" not in plain
    assert owned["isAppModel"] is True
    assert owned["appBundleId"] == "com.demo.app"


@pytest.mark.parametrize(
    ("flags", "expected"),
    [
        ({}, "local"),
        ({"isRemote": True}, "platform"),
        ({"isRemote": True, "isCustom": True}, "custom"),
        # 没有 isRemote 时，即便 isCustom 为 True 也以运行位置为准。
        ({"isCustom": True}, "local"),
        # 应用模型优先级最高。
        ({"isRemote": True, "isAppModel": True}, "app"),
        ({"isRemote": True, "isCustom": True, "isAppModel": True}, "app"),
    ],
)
def test_model_info_derives_source_when_gateway_does_not_send_it(flags, expected):
    model = normalize_model_info({"id": "m1", "task": "chat", **flags})

    assert model["source"] == expected


@pytest.mark.parametrize("source", ["local", "platform", "custom", "app"])
def test_model_info_keeps_the_gateway_source(source):
    # 网关给出的 source 优先于布尔字段推导的结果。
    model = normalize_model_info(
        {"id": "m1", "task": "chat", "isRemote": False, "source": source}
    )

    assert model["source"] == source


def test_model_info_source_is_case_insensitive_and_falls_back_when_unknown():
    assert normalize_model_info({"id": "m1", "source": " APP "})["source"] == "app"
    # 未知或空的 source 同样回退为推导。
    unknown = normalize_model_info({"id": "m2", "isRemote": True, "source": "system"})
    empty = normalize_model_info({"id": "m3", "source": ""})
    null = normalize_model_info({"id": "m4", "isRemote": True, "source": None})

    assert unknown["source"] == "platform"
    assert empty["source"] == "local"
    assert null["source"] == "platform"


def test_model_info_reports_app_name_only_when_non_blank():
    named = normalize_model_info(
        {"id": "m1", "isAppModel": True, "appBundleId": "com.demo.app", "appName": " Demo App "}
    )
    blank = normalize_model_info({"id": "m2", "isAppModel": True, "appName": "   "})
    missing = normalize_model_info({"id": "m3", "isAppModel": True})
    null = normalize_model_info({"id": "m4", "isAppModel": True, "appName": None})

    assert named["appName"] == "Demo App"
    for model in (blank, missing, null):
        assert "appName" not in model


def test_model_info_reports_billing_fields_of_the_server_model_list():
    plain = normalize_model_info(
        {"id": "m", "name": "m", "isRemote": True, "source": "platform"}
    )
    plan = normalize_model_info(
        {
            "id": "plan-binding",
            "name": "m",
            "isRemote": True,
            "source": "platform",
            "billingType": "In Plan",
            "planNameZh": " 专业版 ",
            "planNameEn": "Pro",
            "cardName": "  ",
        }
    )
    card = normalize_model_info(
        {
            "id": "card-binding",
            "name": "m",
            "isRemote": True,
            "source": "platform",
            "billingType": "benefit card",
            "cardName": " Spring card ",
        }
    )
    nameless_card = normalize_model_info(
        {
            "id": "nameless-card-binding",
            "isRemote": True,
            "source": "platform",
            "billingType": "benefit card",
            "cardName": "   ",
        }
    )

    # A card model keeps its platform source and plain name.
    assert plain["source"] == plan["source"] == card["source"] == "platform"
    assert card["name"] == plan["name"]
    for key in ("billingType", "cardName", "planNameZh", "planNameEn"):
        assert key not in plain

    assert plan["billingType"] == "in plan"
    assert plan["planNameZh"] == "专业版"
    assert plan["planNameEn"] == "Pro"
    # A blank card name is dropped.
    assert "cardName" not in plan

    assert card["billingType"] == "benefit card"
    assert card["cardName"] == "Spring card"
    assert "planNameZh" not in card
    assert "planNameEn" not in card

    assert nameless_card["billingType"] == "benefit card"
    assert "cardName" not in nameless_card


def test_model_info_drops_the_retired_billing_values_and_flat_card_fields():
    for retired in ("plan", "payAsYouGo", "subscription", ""):
        model = normalize_model_info(
            {
                "id": "m",
                "isRemote": True,
                "source": "platform",
                "billingType": retired,
                "isBenefitCard": True,
                "benefitCardId": "card-1",
                "benefitCardName": "Spring card",
            }
        )
        for key in ("billingType", "isBenefitCard", "benefitCardId", "benefitCardName"):
            assert key not in model, (retired, key)


def test_app_model_normalization_keeps_gateway_generated_id():
    model = normalize_app_model(
        {"id": "6f78dcce6717", "name": "router", "appBundleId": "com.demo.app"}
    )

    assert model["id"] == "6f78dcce6717"


def test_app_model_normalization_applies_defaults_and_drops_unknown_values():
    model = normalize_app_model(
        {
            "id": "a1",
            "name": "weird",
            "task": "unknown-task",
            "input": ["text", "hologram"],
            "output": [],
            "capabilities": {"tool_call": True},
            "appBundleId": "com.demo.app",
        }
    )

    assert model["task"] == "chat"
    assert model["id"] == "a1"
    assert model["input"] == ["text"]
    assert model["output"] == ["text"]
    assert model["capabilities"] == {"stream": True, "tool_call": True, "reasoning": False}
    assert model["hasApiKey"] is False
    assert model["isDisabled"] is False
    assert model["description"] == ""
    assert model["appName"] == ""
    assert "apiKey" not in model
