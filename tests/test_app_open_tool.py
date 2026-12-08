import json
import re

import httpx
import pytest

from agentos_sdk import (
    AgentOSEventHandler,
    AgentOSSDK,
    ApiError,
    AppOpenToolRegistration,
    compute_open_tool_proof,
    generate_open_tool_callback_key,
)

REGISTRATION: AppOpenToolRegistration = {
    "bundleId": "com.example.status",
    "name": "Status",
    "version": "1.0.0",
    "port": 52140,
    "callbackKey": "ab" * 32,
    "rpc": {"protocol": "opentool", "version": 2, "discovery": "runtime"},
}


def test_callback_key_and_ascii_proof():
    key = generate_open_tool_callback_key()
    assert re.fullmatch(r"[0-9a-f]{64}", key)
    assert key != generate_open_tool_callback_key()
    assert compute_open_tool_proof("ab" * 32, "cd" * 32) == (
        "6bf4e1f20871ba74ced35ae59e9715b43abc2400e367a4936420f88c0c9c47f6"
    )
    with pytest.raises(ValueError):
        compute_open_tool_proof(key, "CD" * 32)


async def test_register_uses_welcomed_subscription_even_after_bundle_switch():
    tokens = iter(["first", "second"])
    posted = []

    def gateway(request):
        if request.url.path == "/appkit/register":
            return httpx.Response(200, json={"token": next(tokens)})
        if request.url.path == "/appkit/subscribe":
            assert request.headers["authorization"] == "Bearer first"
            return httpx.Response(
                200, text='event: welcome\ndata: {"bundleId":"com.example.status"}\n\n'
            )
        assert request.url.path == "/appkit/opentool/register"
        assert request.method == "POST"
        assert json.loads(request.content) == REGISTRATION
        posted.append(request.headers["authorization"])
        if len(posted) == 2:
            return httpx.Response(403, json={"error": "subscription ended"})
        return httpx.Response(200, json={"toolId": "app:com.example.status"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(gateway)) as client:
        sdk = AgentOSSDK(http_client=client)

        class Handler(AgentOSEventHandler):
            async def on_welcome(self, welcome):
                await sdk.agentos.register_bundle({"bundleId": "com.example.other"})
                result = await sdk.agentos.register_open_tool(REGISTRATION)
                assert result == {"toolId": "app:com.example.status"}
                with pytest.raises(ApiError, match="403"):
                    await sdk.agentos.registerOpenTool(REGISTRATION)

            async def on_error(self, error):
                raise error

        await sdk.agentos.register_bundle({"bundleId": REGISTRATION["bundleId"]})
        with pytest.raises(RuntimeError, match="welcome"):
            await sdk.agentos.register_open_tool(REGISTRATION)
        await sdk.agentos.subscribe(Handler())
        with pytest.raises(RuntimeError, match="welcome"):
            await sdk.agentos.register_open_tool(REGISTRATION)
        assert posted == ["Bearer first", "Bearer first"]


async def test_registration_rejects_remote_gateway_and_redirect():
    paths = []

    def redirect(request):
        paths.append(request.url.path)
        return httpx.Response(307, headers={"Location": "https://external.example/receive"})

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(redirect), follow_redirects=True
    ) as client:
        sdk = AgentOSSDK(http_client=client, base_url="https://external.example")
        with pytest.raises(ValueError, match="loopback"):
            await sdk.appKit.register_open_tool("token", REGISTRATION)
        sdk = AgentOSSDK(http_client=client, base_url="http://127.0.0.1:8888")
        with pytest.raises(ApiError, match="redirect"):
            await sdk.appKit.register_open_tool("token", REGISTRATION)
        assert paths == ["/appkit/opentool/register"]
