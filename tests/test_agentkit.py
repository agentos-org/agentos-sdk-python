import json

import httpx
import pytest

from agentos_sdk import AgentMessageHandler, AgentOSSDK, EventType, ToolReturn


@pytest.mark.asyncio
async def test_agentkit_chat_routes_function_call_to_callback():
    state = {"callback_body": None, "callback_session": None}

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/appkit/register":
            return httpx.Response(200, json={"token": "token-1"})
        if request.url.path == "/agentkit/chat":
            return httpx.Response(
                200,
                content=(
                    "event: functionCall\n"
                    'data: {"sessionId":"child-1","functionCall":'
                    '{"id":"call-1","name":"demo","arguments":{"q":"ping"}}}\n\n'
                ),
                headers={"content-type": "text/event-stream"},
            )
        if request.url.path == "/agentkit/callback":
            state["callback_session"] = request.url.params["sessionId"]
            state["callback_body"] = json.loads(request.content.decode())
            return httpx.Response(200, json={"ok": True})
        raise AssertionError(f"Unhandled {request.method} {request.url.path}")

    class Handler(AgentMessageHandler):
        async def on_function_call(self, session_id, function_call):
            return ToolReturn(function_call["id"], {"ok": True})

        async def on_message(self, session_id, message):
            pass

        async def on_chunk(self, session_id, chunk):
            pass

        async def on_done(self):
            pass

        async def on_error(self, error):
            raise error

    async with AgentOSSDK(
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler))
    ) as sdk:
        await sdk.agentos.register_bundle({"bundleId": "com.demo.app"})
        await sdk.agentkit.chat({"sessionId": "root"}, {"content": []}, Handler())

    assert state["callback_session"] == "child-1"
    assert state["callback_body"] == {"id": "call-1", "result": {"ok": True}}


@pytest.mark.asyncio
async def test_agentkit_chat_routes_stream_function_call_to_stream_callback():
    state = {"bodies": []}

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/appkit/register":
            return httpx.Response(200, json={"token": "token-1"})
        if request.url.path == "/agentkit/chat":
            return httpx.Response(
                200,
                content=(
                    "event: functionCall\n"
                    'data: {"sessionId":"child-1","stream":true,"functionCall":'
                    '{"id":"call-1","name":"demo","arguments":{}}}\n\n'
                ),
                headers={"content-type": "text/event-stream"},
            )
        if request.url.path == "/agentkit/streamCallback":
            state["bodies"].append(json.loads(request.content.decode()))
            return httpx.Response(200, json={"ok": True})
        raise AssertionError(f"Unhandled {request.method} {request.url.path}")

    class Handler(AgentMessageHandler):
        async def on_stream_function_call(self, session_id, function_call, on_tool_return):
            on_tool_return(
                {
                    "event": EventType.DATA,
                    "toolReturn": ToolReturn(function_call["id"], {"n": 1}).to_json(),
                }
            )
            on_tool_return(
                {
                    "event": EventType.DONE,
                    "toolReturn": ToolReturn(function_call["id"], {"done": True}).to_json(),
                }
            )

        async def on_message(self, session_id, message):
            pass

        async def on_chunk(self, session_id, chunk):
            pass

        async def on_done(self):
            pass

        async def on_error(self, error):
            raise error

    async with AgentOSSDK(
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler))
    ) as sdk:
        await sdk.agentos.register_bundle({"bundleId": "com.demo.app"})
        await sdk.agentkit.chat({"sessionId": "root"}, {"content": []}, Handler())

    assert state["bodies"] == [
        {"event": "data", "toolReturn": {"id": "call-1", "result": {"n": 1}}},
        {"event": "done", "toolReturn": {"id": "call-1", "result": {"done": True}}},
    ]
