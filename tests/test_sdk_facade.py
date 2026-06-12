import httpx
import pytest

from agentos_sdk import AgentOSSDK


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
