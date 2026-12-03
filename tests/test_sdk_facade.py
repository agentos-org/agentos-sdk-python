import json
from typing import get_type_hints

import httpx
import pytest

from agentos_sdk import AgentOSEventHandler, AgentOSSDK, ApiError, ToolStream


@pytest.mark.asyncio
async def test_register_bundle_stores_token_and_cron_uses_it():
    state = {"register_count": 0, "auth": None}

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/appkit/register":
            state["register_count"] += 1
            assert b'"opentoolServers"' in request.read()
            return httpx.Response(
                200,
                json={
                    "token": "token-1",
                    "opentoolServers": [
                        {
                            "ref": "websearch",
                            "status": "running",
                            "id": "tool-1",
                            "server": {
                                "namespace": "opentool-server",
                                "name": "websearch",
                                "version": "1.0.0",
                            },
                        }
                    ],
                },
            )
        if request.url.path == "/cronkit/task/list":
            state["auth"] = request.headers["authorization"]
            return httpx.Response(200, json=[])
        raise AssertionError(f"Unhandled {request.method} {request.url.path}")

    async with AgentOSSDK(
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler))
    ) as sdk:
        registration = await sdk.agentos.register_bundle(
            {
                "bundleId": "com.demo.app",
                "opentoolServers": [{"ref": "websearch", "name": "websearch"}],
            }
        )
        tasks = await sdk.cronkit.list_tasks(limit=10)

    assert tasks == []
    assert registration["opentoolServers"][0]["server"]["namespace"] == "opentool-server"
    assert state["auth"] == "Bearer token-1"


@pytest.mark.asyncio
async def test_auth_failure_registers_bundle_again_and_retries_once():
    state = {"register_count": 0, "tokens": []}

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/appkit/register":
            state["register_count"] += 1
            return httpx.Response(200, json={"token": f"token-{state['register_count']}"})
        if request.url.path == "/agentkit/initSession":
            state["tokens"].append(request.headers["authorization"])
            if request.headers["authorization"] == "Bearer token-1":
                return httpx.Response(401, json={"error": "invalid app token"})
            return httpx.Response(200, json={"sessionId": "session-1"})
        raise AssertionError(f"Unhandled {request.method} {request.url.path}")

    async with AgentOSSDK(
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler))
    ) as sdk:
        await sdk.agentos.register_bundle({"bundleId": "com.demo.app", "appGroupId": "grp"})
        session = await sdk.agentkit.init_session(capability={"systemPrompt": "hello"})

    assert session["sessionId"] == "session-1"
    assert state["register_count"] == 2
    assert state["tokens"] == ["Bearer token-1", "Bearer token-2"]


@pytest.mark.asyncio
async def test_toolkit_facade_uses_registered_token_for_list_load_and_call():
    captured = []

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/appkit/register":
            return httpx.Response(200, json={"token": "toolkit-token-1"})
        captured.append(request)
        if request.url.path == "/toolkit/list":
            return httpx.Response(200, json=[])
        if request.url.path == "/toolkit/tool-1/load":
            return httpx.Response(200, json={"opentool": "1.0.0", "info": {}})
        if request.url.path == "/toolkit/tool-1/call":
            return httpx.Response(
                200,
                json={"id": "call-1", "result": {"ok": True}, "future": "kept"},
            )
        raise AssertionError(request.url.path)

    async with AgentOSSDK(
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler))
    ) as sdk:
        await sdk.agentos.register_bundle({"bundleId": "com.demo.toolkit"})
        tools = await sdk.toolkit.list_tool(all="1")
        definition = await sdk.toolkit.load_tool("tool-1")
        result = await sdk.toolkit.call(
            "tool-1",
            {"id": "call-1", "name": "status", "arguments": {"depth": 1}},
        )

    assert tools == []
    assert definition is not None
    assert result == {"id": "call-1", "result": {"ok": True}, "future": "kept"}
    assert [request.headers["authorization"] for request in captured] == [
        "Bearer toolkit-token-1",
        "Bearer toolkit-token-1",
        "Bearer toolkit-token-1",
    ]
    assert captured[0].url.params["all"] == "1"
    assert captured[2].method == "POST"
    assert json.loads(captured[2].content) == {
        "id": "call-1",
        "name": "status",
        "arguments": {"depth": 1},
    }


@pytest.mark.asyncio
async def test_toolkit_facade_refreshes_token_after_401_and_retries_once():
    state = {"register_count": 0, "tokens": []}

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/appkit/register":
            state["register_count"] += 1
            return httpx.Response(200, json={"token": f"token-{state['register_count']}"})
        if request.url.path == "/toolkit/list":
            state["tokens"].append(request.headers["authorization"])
            if request.headers["authorization"] == "Bearer token-1":
                return httpx.Response(401, json={"error": "invalid app token"})
            return httpx.Response(200, json=[])
        raise AssertionError(request.url.path)

    async with AgentOSSDK(
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler))
    ) as sdk:
        await sdk.agentos.register_bundle(
            {"bundleId": "com.demo.toolkit", "opentoolServers": [{"ref": "web"}]}
        )
        result = await sdk.toolkit.list_tool()

    assert result == []
    assert state == {
        "register_count": 2,
        "tokens": ["Bearer token-1", "Bearer token-2"],
    }


@pytest.mark.asyncio
async def test_toolkit_stream_facade_refreshes_before_yielding_events():
    state = {"register_count": 0, "tokens": []}

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/appkit/register":
            state["register_count"] += 1
            return httpx.Response(200, json={"token": f"token-{state['register_count']}"})
        if request.url.path == "/toolkit/tool-1/streamCall":
            state["tokens"].append(request.headers["authorization"])
            if request.headers["authorization"] == "Bearer token-1":
                return httpx.Response(403, json={"error": "token expired"})
            return httpx.Response(
                200,
                content=(
                    'event: START\ndata: {"ready":true}\n\n'
                    'event: DATA\ndata: {"value":1}\n\n'
                    'event: DONE\ndata: "complete"\n\n'
                ),
                headers={"content-type": "text/event-stream"},
            )
        raise AssertionError(request.url.path)

    async with AgentOSSDK(
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler))
    ) as sdk:
        await sdk.agentos.register_bundle({"bundleId": "com.demo.toolkit"})
        events = [
            event
            async for event in sdk.toolkit.stream_call(
                "tool-1",
                {"id": "call-1", "name": "status", "arguments": {}},
            )
        ]

    assert events == [
        {"event": "START", "data": {"ready": True}},
        {"event": "DATA", "data": {"value": 1}},
        {"event": "DONE", "data": "complete"},
    ]
    assert state == {
        "register_count": 2,
        "tokens": ["Bearer token-1", "Bearer token-2"],
    }


@pytest.mark.asyncio
async def test_toolkit_facade_streams_have_public_type_and_close_early():
    responses = []

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/appkit/register":
            return httpx.Response(200, json={"token": "token-1"})
        if request.url.path == "/toolkit/tool-1/streamCall":
            response = httpx.Response(
                200,
                content=(
                    'event: START\ndata: {"ready":true}\n\n'
                    'event: DATA\ndata: {"value":1}\n\n'
                ),
                headers={"content-type": "text/event-stream"},
            )
            responses.append(response)
            return response
        raise AssertionError(request.url.path)

    async with AgentOSSDK(
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler))
    ) as sdk:
        await sdk.agentos.register_bundle({"bundleId": "com.demo.toolkit"})
        snake_stream = sdk.toolkit.stream_call(
            "tool-1", {"id": "call-1", "name": "status", "arguments": {}}
        )
        camel_stream = sdk.toolkit.streamCall(
            "tool-1", {"id": "call-2", "name": "status", "arguments": {}}
        )

        assert get_type_hints(type(sdk.toolkit).stream_call)["return"] is ToolStream
        assert get_type_hints(type(sdk.toolkit).streamCall)["return"] is ToolStream
        assert isinstance(snake_stream, ToolStream)
        assert isinstance(camel_stream, ToolStream)

        assert (await anext(snake_stream))["event"] == "START"
        await snake_stream.aclose()
        assert (await anext(camel_stream))["event"] == "START"
        await camel_stream.aclose()

    assert len(responses) == 2
    assert all(response.is_closed for response in responses)


@pytest.mark.asyncio
async def test_toolkit_facade_requires_registration_for_all_authenticated_methods():
    async with AgentOSSDK(
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(lambda request: None))
    ) as sdk:
        with pytest.raises(RuntimeError, match="^Bearer token is not set"):
            await sdk.toolkit.list_tool()
        with pytest.raises(RuntimeError, match="^Bearer token is not set"):
            await sdk.toolkit.load_tool("tool-1")
        with pytest.raises(RuntimeError, match="^Bearer token is not set"):
            await sdk.toolkit.call(
                "tool-1", {"id": "call-1", "name": "status", "arguments": {}}
            )
        stream = sdk.toolkit.stream_call(
            "tool-1", {"id": "call-1", "name": "status", "arguments": {}}
        )
        with pytest.raises(RuntimeError, match="^Bearer token is not set"):
            await anext(stream)


@pytest.mark.asyncio
async def test_toolkit_error_text_and_repr_do_not_include_bearer_token():
    secret = "secret-toolkit-token"

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/appkit/register":
            return httpx.Response(200, json={"token": secret})
        return httpx.Response(500, json={"error": "tool failed"})

    async with AgentOSSDK(
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler))
    ) as sdk:
        await sdk.agentos.register_bundle({"bundleId": "com.demo.toolkit"})
        with pytest.raises(ApiError) as exc_info:
            await sdk.toolkit.list_tool()

    assert secret not in str(exc_info.value)
    assert secret not in repr(exc_info.value)


@pytest.mark.asyncio
async def test_register_returns_opentool_statuses_and_refresh_preserves_bundle_copy():
    requests = []
    declarations = [{"ref": "web", "name": "opentool-server-websearch"}]

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/appkit/register":
            requests.append(json.loads(request.content))
            return httpx.Response(
                200,
                json={
                    "token": f"token-{len(requests)}",
                    "opentoolServers": [
                        {
                            "ref": "web",
                            "status": "running",
                            "id": "tool-1",
                            "server": {
                                "namespace": "native",
                                "name": "web",
                                "version": "1.2.0",
                            },
                        },
                        {"ref": "stock", "status": "starting", "name": "stock"},
                        {"ref": "crawler", "status": "notFound", "name": "crawler"},
                    ],
                },
            )
        if request.url.path == "/agentkit/initSession":
            if request.headers["authorization"] == "Bearer token-1":
                return httpx.Response(401, json={"error": "invalid app token"})
            return httpx.Response(200, json={"sessionId": "session-1"})
        raise AssertionError(request.url.path)

    async with AgentOSSDK(
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler))
    ) as sdk:
        result = await sdk.agentos.register_bundle(
            {"bundleId": "com.demo.app", "opentoolServers": declarations}
        )
        declarations[0]["name"] = "mutated"
        await sdk.agentkit.init_session(capability={"systemPrompt": "hello"})

    expected = {
        "bundleId": "com.demo.app",
        "opentoolServers": [{"ref": "web", "name": "opentool-server-websearch"}],
    }
    assert requests == [expected, expected]
    assert [item["status"] for item in result["opentoolServers"]] == [
        "running",
        "starting",
        "notFound",
    ]


@pytest.mark.asyncio
async def test_subscribe_dispatches_app_events_to_snake_and_camel_handlers():
    server = {"namespace": "native", "name": "web", "version": "1.2.0"}
    payloads = [
        {
            "version": 1,
            "id": "evt-1",
            "type": "toolkit.provision.succeeded",
            "source": "toolkit",
            "time": "2026-07-15T10:30:00.000Z",
            "subject": "web",
            "data": {
                "ref": "web",
                "name": "web",
                "status": "running",
                "server": server,
                "id": "tool-1",
            },
        },
        {
            "version": 1,
            "id": "evt-2",
            "type": "toolkit.provision.failed",
            "source": "toolkit",
            "time": "2026-07-15T10:30:01.000Z",
            "subject": "stock",
            "data": {
                "ref": "stock",
                "name": "stock",
                "status": "failed",
                "error": {"code": "startFailed", "message": "boom"},
            },
        },
        {
            "version": 1,
            "id": "evt-3",
            "type": "toolkit.tool.available",
            "source": "toolkit",
            "time": "2026-07-15T10:30:02.000Z",
            "subject": "web",
            "data": {
                "ref": "web",
                "name": "web",
                "id": "tool-1",
                "status": "running",
                "scope": "tool",
                "reason": "recovered",
                "server": server,
            },
        },
        {
            "version": 1,
            "id": "evt-4",
            "type": "toolkit.tool.unavailable",
            "source": "toolkit",
            "time": "2026-07-15T10:30:03.000Z",
            "subject": "web",
            "data": {
                "ref": "web",
                "name": "web",
                "id": "tool-1",
                "status": "unavailable",
                "scope": "tool",
                "reason": "healthcheckFailed",
                "server": server,
            },
        },
    ]
    expected_types = [item["type"] for item in payloads]

    async def http_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/appkit/register":
            return httpx.Response(200, json={"token": "token-1"})
        body = 'event: welcome\ndata: {"bundleId":"com.demo.app"}\n\n'
        body += "".join(
            f"event: appEvent\ndata: {json.dumps(item)}\n\n" for item in payloads
        )
        return httpx.Response(
            200,
            content=body,
            headers={"content-type": "text/event-stream"},
        )

    class SnakeHandler(AgentOSEventHandler):
        def __init__(self):
            self.types = []
            self.done = False

        async def on_app_event(self, event):
            self.types.append(event["type"])

        async def on_done(self):
            self.done = True

        async def on_error(self, error):
            raise error

    class CamelHandler(AgentOSEventHandler):
        def __init__(self):
            self.types = []
            self.done = False

        async def onAppEvent(self, event):
            self.types.append(event["type"])

        async def onDone(self):
            self.done = True

        async def onError(self, error):
            raise error

    for app_handler in (SnakeHandler(), CamelHandler()):
        async with AgentOSSDK(
            http_client=httpx.AsyncClient(transport=httpx.MockTransport(http_handler))
        ) as sdk:
            await sdk.agentos.register_bundle({"bundleId": "com.demo.app"})
            await sdk.agentos.subscribe(app_handler)
        assert app_handler.types == expected_types
        assert app_handler.done is True


@pytest.mark.asyncio
async def test_camel_case_aliases_work_on_facade_modules():
    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/appkit/register":
            return httpx.Response(200, json={"token": "token-1"})
        if request.url.path == "/version":
            return httpx.Response(200, json={"version": "1.0.0"})
        if request.url.path == "/modelkit/models":
            return httpx.Response(
                200,
                json=[
                    {
                        "id": "m1",
                        "name": "M1",
                        "task": "chat",
                        "capabilities": {"reasoning": True},
                    }
                ],
            )
        if request.url.path == "/toolkit/list":
            return httpx.Response(200, json=[])
        if request.url.path == "/toolkit/tool-1/load":
            return httpx.Response(
                200, json={"opentool": "1.0.0", "info": {"title": "demo"}}
            )
        if request.url.path == "/toolkit/tool-1/streamCall":
            return httpx.Response(
                200,
                content='event: DONE\ndata: {"ok":true}\n\n',
                headers={"content-type": "text/event-stream"},
            )
        raise AssertionError(f"Unhandled {request.method} {request.url.path}")

    async with AgentOSSDK(
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler))
    ) as sdk:
        await sdk.agentos.registerBundle({"bundleId": "com.demo.app"})
        version = await sdk.agentos.getVersion()
        snake_models = await sdk.modelkit.list_models()
        models = await sdk.modelkit.listModels()
        snake_tools = await sdk.toolkit.list_tool()
        tools = await sdk.toolkit.listTool()
        snake_definition = await sdk.toolkit.load_tool("tool-1")
        definition = await sdk.toolkit.loadTool("tool-1")
        snake_events = [
            event
            async for event in sdk.toolkit.stream_call(
                "tool-1", {"id": "call-1", "name": "status", "arguments": {}}
            )
        ]
        events = [
            event
            async for event in sdk.toolkit.streamCall(
                "tool-1", {"id": "call-2", "name": "status", "arguments": {}}
            )
        ]

    assert version["version"] == "1.0.0"
    assert snake_models[0]["capabilities"]["reasoning"] is True
    assert models[0]["id"] == "m1"
    assert models[0]["capabilities"]["reasoning"] is True
    assert snake_tools == []
    assert tools == []
    assert snake_definition.info["title"] == "demo"
    assert definition.info["title"] == "demo"
    assert snake_events == [{"event": "DONE", "data": {"ok": True}}]
    assert events == [{"event": "DONE", "data": {"ok": True}}]


@pytest.mark.asyncio
async def test_modelkit_app_model_facade_refreshes_token_after_401_and_retries_once():
    state = {"register_count": 0, "attempts": []}

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/appkit/register":
            state["register_count"] += 1
            return httpx.Response(200, json={"token": f"token-v{state['register_count']}"})
        if request.url.path == "/modelkit/app-models" and request.method == "POST":
            state["attempts"].append(request.headers["authorization"])
            if request.headers["authorization"] == "Bearer token-v1":
                return httpx.Response(401, json={"error": "unauthorized"})
            return httpx.Response(200, json={"success": True, "id": "6f78dcce6717"})
        if request.url.path.startswith("/modelkit/app-models/"):
            assert request.headers["authorization"] == "Bearer token-v2"
            return httpx.Response(200, json={"success": True})
        raise AssertionError(f"Unhandled {request.method} {request.url.path}")

    async with AgentOSSDK(
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler))
    ) as sdk:
        await sdk.agentos.register_bundle({"bundleId": "com.demo.app"})
        registered = await sdk.modelkit.register_app_model(
            request={"name": "router", "baseUrl": "http://localhost:9000", "modelEndpoints": ["/v1/chat/completions"]}
        )
        updated = await sdk.modelkit.update_app_model(
            model_id="6f78dcce6717", request={"name": "r2"}
        )
        toggled = await sdk.modelkit.toggle_app_model(model_id="6f78dcce6717")
        removed = await sdk.modelkit.unregister_app_model(model_id="6f78dcce6717")

    assert registered == {"success": True, "id": "6f78dcce6717"}
    assert updated == toggled == removed == {"success": True}
    assert state["register_count"] == 2
    assert state["attempts"] == ["Bearer token-v1", "Bearer token-v2"]


@pytest.mark.asyncio
async def test_modelkit_app_model_writes_require_register_bundle_first():
    seen = []

    async def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"success": True})

    async with AgentOSSDK(
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler))
    ) as sdk:
        with pytest.raises(RuntimeError, match="Bearer token is not set"):
            await sdk.modelkit.toggle_app_model(model_id="6f78dcce6717")

    assert seen == []


@pytest.mark.asyncio
async def test_modelkit_list_app_models_and_decision_need_no_registration():
    async def handler(request: httpx.Request) -> httpx.Response:
        assert "authorization" not in request.headers
        if request.url.path == "/modelkit/app-models":
            return httpx.Response(200, json=[])
        if request.url.path == "/modelkit/decision":
            return httpx.Response(200, json={"answers": {}})
        raise AssertionError(f"Unhandled {request.method} {request.url.path}")

    async with AgentOSSDK(
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler))
    ) as sdk:
        assert await sdk.modelkit.listAppModels() == []
        response = await sdk.modelkit.decision.create(
            {"state": "s", "questions": {"q": {"type": "noul", "instructions": "ok?"}}}
        )

    assert response == {"answers": {}}


def test_modelkit_module_app_model_camel_case_aliases():
    from agentos_sdk.sdk import ModelKitModule

    for snake, camel in [
        ("list_app_models", "listAppModels"),
        ("register_app_model", "registerAppModel"),
        ("update_app_model", "updateAppModel"),
        ("unregister_app_model", "unregisterAppModel"),
        ("toggle_app_model", "toggleAppModel"),
    ]:
        assert getattr(ModelKitModule, camel) is getattr(ModelKitModule, snake)


def test_nearby_modules_expose_device_level_operations_only():
    from agentos_sdk.sdk import DiscoveryKitModule, TransferKitModule

    def public(cls):
        return {name for name in dir(cls) if not name.startswith("_")}

    assert public(DiscoveryKitModule) == {
        "get_peers",
        "getPeers",
        "stream_peers",
        "streamPeers",
        "get_self",
        "getSelf",
    }
    assert public(TransferKitModule) == {
        "send",
        "list_transfers",
        "listTransfers",
        "get_status",
        "getStatus",
        "stream_progress",
        "streamProgress",
        "cancel",
    }


@pytest.mark.asyncio
async def test_transferkit_send_posts_device_level_request():
    state = {"body": None}

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/appkit/register":
            return httpx.Response(200, json={"token": "token-1"})
        if request.url.path == "/transferkit/send":
            state["body"] = json.loads(request.read())
            assert request.headers["authorization"] == "Bearer token-1"
            return httpx.Response(200, json={"transferId": "tf-1", "state": "preparing"})
        raise AssertionError(f"Unhandled {request.method} {request.url.path}")

    request = {
        "targetDeviceId": "peer-1",
        "files": [{"fileName": "a.txt", "size": 1, "filePath": "/tmp/a.txt"}],
    }
    async with AgentOSSDK(
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler))
    ) as sdk:
        await sdk.agentos.register_bundle({"bundleId": "com.demo.app"})
        session = await sdk.transferkit.send(request=request)

    assert session["transferId"] == "tf-1"
    assert state["body"] == request
