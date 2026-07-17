import json

import httpx
import pytest

from agentos_sdk import AgentOSEventHandler, AgentOSSDK


@pytest.mark.asyncio
async def test_register_bundle_stores_token_and_cron_uses_it():
    state = {"register_count": 0, "auth": None}

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/appkit/register":
            state["register_count"] += 1
            return httpx.Response(200, json={"token": "token-1"})
        if request.url.path == "/cronkit/task/list":
            state["auth"] = request.headers["authorization"]
            return httpx.Response(200, json=[])
        raise AssertionError(f"Unhandled {request.method} {request.url.path}")

    async with AgentOSSDK(
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler))
    ) as sdk:
        await sdk.agentos.register_bundle({"bundleId": "com.demo.app"})
        tasks = await sdk.cronkit.list_tasks(limit=10)

    assert tasks == []
    assert state["auth"] == "Bearer token-1"


@pytest.mark.asyncio
async def test_auth_failure_registers_bundle_again_and_retries_once():
    state = {"register_count": 0, "tokens": []}

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/appkit/register":
            state["register_count"] += 1
            return httpx.Response(200, json={"token": f"token-{state['register_count']}"})
        if request.url.path == "/agentkit/agent":
            state["tokens"].append(request.headers["authorization"])
            if request.headers["authorization"] == "Bearer token-1":
                return httpx.Response(401, json={"error": "invalid app token"})
            return httpx.Response(200, json={"agentId": "agent-1"})
        raise AssertionError(f"Unhandled {request.method} {request.url.path}")

    async with AgentOSSDK(
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler))
    ) as sdk:
        await sdk.agentos.register_bundle({"bundleId": "com.demo.app", "appGroupId": "grp"})
        agent = await sdk.agentkit.get_agent(agent_id="agent-1")

    assert agent["agentId"] == "agent-1"
    assert state["register_count"] == 2
    assert state["tokens"] == ["Bearer token-1", "Bearer token-2"]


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
                            "server": {"repo": "native", "name": "web", "tag": "1.2.0"},
                        },
                        {"ref": "stock", "status": "starting", "name": "stock"},
                        {"ref": "crawler", "status": "notFound", "name": "crawler"},
                    ],
                },
            )
        if request.url.path == "/agentkit/agent":
            if request.headers["authorization"] == "Bearer token-1":
                return httpx.Response(401, json={"error": "invalid app token"})
            return httpx.Response(200, json={"agentId": "agent-1"})
        raise AssertionError(request.url.path)

    async with AgentOSSDK(
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler))
    ) as sdk:
        result = await sdk.agentos.register_bundle(
            {"bundleId": "com.demo.app", "opentoolServers": declarations}
        )
        declarations[0]["name"] = "mutated"
        await sdk.agentkit.get_agent(agent_id="agent-1")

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
    server = {"repo": "native", "name": "web", "tag": "1.2.0"}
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
        if request.url.path == "/version":
            return httpx.Response(200, json={"version": "1.0.0"})
        if request.url.path == "/modelkit/models":
            return httpx.Response(200, json=[{"id": "m1", "name": "M1", "task": "chat"}])
        if request.url.path == "/toolkit/list":
            return httpx.Response(200, json=[])
        raise AssertionError(f"Unhandled {request.method} {request.url.path}")

    async with AgentOSSDK(
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler))
    ) as sdk:
        version = await sdk.agentos.getVersion()
        models = await sdk.modelkit.listModels()
        tools = await sdk.toolkit.listTool()

    assert version["version"] == "1.0.0"
    assert models[0]["id"] == "m1"
    assert tools == []
