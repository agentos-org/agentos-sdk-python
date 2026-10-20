import json

import httpx
import pytest

from agentos_sdk.clients.modelkit import ModelKitClient
from agentos_sdk.transport import ApiClient, ApiError


@pytest.mark.asyncio
async def test_chat_create_serializes_openai_style_fields():
    captured = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(request.content.decode())
        return httpx.Response(200, json={"id": "chatcmpl-1", "choices": []})

    modelkit = ModelKitClient(
        ApiClient(http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    )

    await modelkit.chat.create(
        {"model": "gpt", "messages": [], "maxTokens": 128, "toolChoice": "auto"}
    )

    assert captured["body"]["max_tokens"] == 128
    assert captured["body"]["tool_choice"] == "auto"


@pytest.mark.asyncio
async def test_chat_stream_yields_until_done():
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            content=(
                'data: {"id":"chunk-1","choices":[]}\n\n'
                'data: {"id":"chunk-2","choices":[]}\n\n'
                "data: [DONE]\n\n"
            ),
            headers={"content-type": "text/event-stream"},
        )

    modelkit = ModelKitClient(
        ApiClient(http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    )
    chunks = [chunk async for chunk in modelkit.chat.create_stream({"model": "gpt", "messages": []})]

    assert [chunk["id"] for chunk in chunks] == ["chunk-1", "chunk-2"]


@pytest.mark.asyncio
async def test_asr_multipart_and_tts_binary_requests():
    seen = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/audio/transcriptions"):
            seen["asr_content_type"] = request.headers["content-type"]
            body = request.content.decode(errors="replace")
            seen["asr_body"] = body
            return httpx.Response(200, json={"text": "hello"})
        if request.url.path.endswith("/audio/speech"):
            seen["tts_accept"] = request.headers["accept"]
            seen["tts_body"] = json.loads(request.content.decode())
            return httpx.Response(200, content=b"audio-bytes")
        raise AssertionError(f"Unhandled {request.method} {request.url.path}")

    modelkit = ModelKitClient(
        ApiClient(http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    )

    transcript = await modelkit.asr.transcribe({"model": "asr", "file": b"abc", "fileName": "a.wav"})
    audio = await modelkit.tts.synthesize({"model": "tts", "input": "hi", "voice": "default"})

    assert transcript == {"text": "hello"}
    assert "multipart/form-data" in seen["asr_content_type"]
    assert 'name="model"' in seen["asr_body"]
    assert seen["tts_accept"] == "audio/*"
    assert seen["tts_body"]["input"] == "hi"
    assert audio == b"audio-bytes"


def _modelkit(handler) -> ModelKitClient:
    return ModelKitClient(
        ApiClient(http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    )


@pytest.mark.asyncio
async def test_list_models_keeps_decision_task_and_app_model_flags():
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json=[
                {
                    "id": "sys-1",
                    "name": "systemone",
                    "alias": "systemone",
                    "task": "decision",
                    "input": ["text", "image"],
                    "output": ["decisions"],
                    "capabilities": {"stream": False, "tool_call": False, "reasoning": False},
                },
                {
                    "id": "app-1",
                    "name": "app-chat",
                    "alias": "app-chat",
                    "task": "chat",
                    "isAppModel": True,
                    "appBundleId": "com.demo.app",
                },
                {"id": "chat-1", "name": "plain", "alias": "plain", "task": "chat"},
            ],
        )

    modelkit = _modelkit(handler)
    models = await modelkit.list_models()

    assert models[0]["task"] == "decision"
    assert models[0]["input"] == ["text", "image"]
    assert models[0]["output"] == ["decisions"]
    assert models[0]["capabilities"]["stream"] is False
    assert models[0]["isAppModel"] is False
    assert "appBundleId" not in models[0]
    assert models[1]["isAppModel"] is True
    assert models[1]["appBundleId"] == "com.demo.app"
    assert models[2]["isAppModel"] is False
    assert [m["id"] for m in await modelkit.list_models_by_task("decision")] == ["sys-1"]


@pytest.mark.asyncio
async def test_list_models_reports_source_and_app_name_from_the_gateway():
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json=[
                {"id": "a1", "name": "local-chat", "task": "chat", "source": "local"},
                {
                    "id": "b2",
                    "name": "platform-chat",
                    "task": "chat",
                    "isRemote": True,
                    "source": "platform",
                },
                {
                    "id": "c3",
                    "name": "custom-chat",
                    "task": "chat",
                    "isRemote": True,
                    "isCustom": True,
                    "source": "custom",
                },
                {
                    "id": "chat-1@com.demo.app",
                    "name": "app-chat",
                    "task": "chat",
                    "isRemote": True,
                    "source": "app",
                    "isAppModel": True,
                    "appBundleId": "com.demo.app",
                    "appName": "Demo App",
                },
            ],
        )

    models = await _modelkit(handler).list_models()

    assert [m["source"] for m in models] == ["local", "platform", "custom", "app"]
    assert models[3]["appBundleId"] == "com.demo.app"
    assert models[3]["appName"] == "Demo App"
    for model in models[:3]:
        assert "appName" not in model


@pytest.mark.asyncio
async def test_list_models_derives_source_when_the_gateway_does_not_send_it():
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json=[
                {"id": "a1", "name": "local", "task": "chat"},
                {"id": "b2", "name": "platform", "task": "chat", "isRemote": True},
                {
                    "id": "c3",
                    "name": "custom",
                    "task": "chat",
                    "isRemote": True,
                    "isCustom": True,
                },
                {
                    "id": "d4",
                    "name": "app",
                    "task": "chat",
                    "isRemote": True,
                    "isAppModel": True,
                    "appBundleId": "com.demo.app",
                },
                # 未知或空的 source 同样回退为推导。
                {"id": "e5", "name": "unknown", "task": "chat", "isRemote": True, "source": "system"},
                {"id": "f6", "name": "empty", "task": "chat", "source": ""},
            ],
        )

    models = await _modelkit(handler).list_models()

    assert [m["source"] for m in models] == [
        "local",
        "platform",
        "custom",
        "app",
        "platform",
        "local",
    ]
    # 网关没有给出 appName 时不臆造，调用方可回退到 appBundleId。
    assert "appName" not in models[3]


@pytest.mark.asyncio
async def test_decision_create_posts_typed_questions_and_returns_answers():
    seen = []

    async def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            200,
            json={
                "model": "systemone",
                "answers": {
                    "route": {
                        "type": "choice",
                        "choice": "chat",
                        "probabilities": {"chat": 0.9, "search": 0.1},
                        "confidence": 0.9,
                    },
                    "urgency": {"type": "score", "score": 3.5, "probabilities": [0.1, 0.2, 0.7]},
                    "angry": {"type": "noul", "noul": 0.12, "legend": {"true": "yes"}},
                },
                "usage": {"input_tokens": 21, "output_tokens": 4},
            },
        )

    questions = {
        "route": {
            "type": "choice",
            "instructions": "route?",
            "criteria": {"chat": "small talk", "search": "lookup"},
        },
        "urgency": {"type": "score", "instructions": "urgency?", "criteria": ["low", "mid", "high"]},
        "angry": {"type": "noul", "instructions": "angry?"},
    }
    request = {
        "model": "systemone",
        "state": {"text": "hello"},
        "questions": questions,
        "images": ["data:image/png;base64,AAAA"],
    }
    response = await _modelkit(handler).decision.create(request)

    assert len(seen) == 1
    assert seen[0].method == "POST"
    assert seen[0].url.path == "/modelkit/decision"
    assert "authorization" not in seen[0].headers
    assert json.loads(seen[0].content.decode()) == request
    assert response["model"] == "systemone"
    assert response["answers"]["route"]["choice"] == "chat"
    assert response["answers"]["route"]["confidence"] == 0.9
    assert response["answers"]["route"]["probabilities"] == {"chat": 0.9, "search": 0.1}
    assert response["answers"]["urgency"]["score"] == 3.5
    assert response["answers"]["angry"]["noul"] == 0.12
    assert response["answers"]["angry"]["legend"] == {"true": "yes"}
    assert response["usage"] == {"input_tokens": 21, "output_tokens": 4}


@pytest.mark.asyncio
async def test_decision_create_raises_api_error_with_status_and_body():
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": "invalid questions"})

    with pytest.raises(ApiError) as error:
        await _modelkit(handler).decision.create({"state": "s", "questions": {}})

    assert error.value.status == 400
    assert error.value.data == {"error": "invalid questions"}


@pytest.mark.asyncio
async def test_list_app_models_is_public_and_normalizes_fields():
    seen = []

    async def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            200,
            json=[
                {
                    "id": "app-model-1",
                    "qualifiedId": "app-model-1@com.demo.app",
                    "name": "router",
                    "alias": "router",
                    "description": "routes requests",
                    "task": "decision",
                    "provider": "openai_compatible",
                    "input": ["text"],
                    "output": ["decisions"],
                    "capabilities": {"stream": False, "tool_call": False, "reasoning": False},
                    "baseUrl": "http://127.0.0.1:9000",
                    "hasApiKey": True,
                    "contextWindowSize": 8192,
                    "isDisabled": True,
                    "appBundleId": "com.demo.app",
                    "appName": "Demo",
                },
                {"id": "app-model-2", "name": "chat", "task": "chat", "appBundleId": "com.demo.app"},
            ],
        )

    models = await _modelkit(handler).list_app_models()

    assert len(seen) == 1
    assert seen[0].method == "GET"
    assert seen[0].url.path == "/modelkit/app-models"
    assert "authorization" not in seen[0].headers
    assert models[0] == {
        "id": "app-model-1",
        "qualifiedId": "app-model-1@com.demo.app",
        "name": "router",
        "alias": "router",
        "description": "routes requests",
        "task": "decision",
        "provider": "openai_compatible",
        "input": ["text"],
        "output": ["decisions"],
        "capabilities": {"stream": False, "tool_call": False, "reasoning": False},
        "baseUrl": "http://127.0.0.1:9000",
        "hasApiKey": True,
        "contextWindowSize": 8192,
        "isDisabled": True,
        "appBundleId": "com.demo.app",
        "appName": "Demo",
    }
    # 旧网关不返回 qualifiedId：回退为裸 id（它就是按裸 id 路由的）。
    assert models[1]["qualifiedId"] == "app-model-2"
    assert models[1]["hasApiKey"] is False
    assert models[1]["isDisabled"] is False
    assert models[1]["input"] == ["text"]
    assert "baseUrl" not in models[1]
    assert "contextWindowSize" not in models[1]


@pytest.mark.asyncio
async def test_app_model_write_calls_send_bearer_token_and_encoded_paths():
    seen = []

    async def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.method == "POST" and request.url.path == "/modelkit/app-models":
            return httpx.Response(
                200,
                json={"success": True, "id": "router", "qualifiedId": "router@com.demo.app"},
            )
        return httpx.Response(200, json={"success": True})

    modelkit = _modelkit(handler)

    registered = await modelkit.register_app_model(
        "token-1",
        {
            "id": "router",
            "name": "router",
            "task": "decision",
            "baseUrl": "http://127.0.0.1:9000",
            "apiKey": "secret",
        },
    )
    updated = await modelkit.update_app_model(
        "token-1",
        "team/router 1",
        {"name": "renamed", "task": "decision", "capabilities": {"reasoning": False}},
    )
    await modelkit.toggle_app_model("token-1", "m1")
    await modelkit.unregister_app_model("token-1", "m1")

    assert registered == {"success": True, "id": "router", "qualifiedId": "router@com.demo.app"}
    assert updated == {"success": True}
    assert [(r.method, r.url.raw_path.decode()) for r in seen] == [
        ("POST", "/modelkit/app-models"),
        ("PUT", "/modelkit/app-models/team%2Frouter%201"),
        ("POST", "/modelkit/app-models/m1/toggle"),
        ("DELETE", "/modelkit/app-models/m1"),
    ]
    for request in seen:
        assert request.headers["authorization"] == "Bearer token-1"
    assert json.loads(seen[0].content.decode()) == {
        "id": "router",
        "name": "router",
        "task": "decision",
        "baseUrl": "http://127.0.0.1:9000",
        "apiKey": "secret",
    }
    assert json.loads(seen[1].content.decode()) == {
        "name": "renamed",
        "task": "decision",
        "capabilities": {"reasoning": False},
    }
    assert seen[2].content == b""
    assert seen[3].content == b""


@pytest.mark.asyncio
async def test_register_app_model_keeps_name_conflict_status():
    message = {"error": "name already used by another model of this app"}

    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(409, json=message)

    with pytest.raises(ApiError) as error:
        await _modelkit(handler).register_app_model("token-1", {"id": "x", "name": "x"})

    assert error.value.status == 409
    assert error.value.data == message


@pytest.mark.asyncio
async def test_register_app_model_keeps_invalid_id_status():
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": "id must match [A-Za-z0-9._-]{1,64}"})

    with pytest.raises(ApiError) as error:
        await _modelkit(handler).register_app_model("token-1", {"id": "bad@id", "name": "x"})

    assert error.value.status == 400


def test_app_model_methods_have_camel_case_aliases():
    for snake, camel in [
        ("list_app_models", "listAppModels"),
        ("register_app_model", "registerAppModel"),
        ("update_app_model", "updateAppModel"),
        ("unregister_app_model", "unregisterAppModel"),
        ("toggle_app_model", "toggleAppModel"),
    ]:
        assert getattr(ModelKitClient, camel) is getattr(ModelKitClient, snake)
