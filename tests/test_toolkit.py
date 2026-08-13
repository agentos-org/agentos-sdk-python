import asyncio
import json
from pathlib import Path
from typing import get_type_hints

import httpx
import pytest

from agentos_sdk.clients.toolkit import ToolKitClient
from agentos_sdk.protocol import ToolDto, ToolStream
from agentos_sdk.transport import ApiClient


class ExplodingStream(httpx.AsyncByteStream):
    def __init__(self) -> None:
        self.closed = False

    async def __aiter__(self):
        yield b'event: START\ndata: {"ok":true}\n\n'
        raise RuntimeError("stream failed")

    async def aclose(self) -> None:
        self.closed = True


class BlockingStream(httpx.AsyncByteStream):
    def __init__(self) -> None:
        self.closed = False
        self.release = asyncio.Event()

    async def __aiter__(self):
        yield b'event: START\ndata: {"ok":true}\n\n'
        await self.release.wait()
        yield b'event: DONE\ndata: {"ok":true}\n\n'

    async def aclose(self) -> None:
        self.closed = True
        self.release.set()


@pytest.mark.asyncio
async def test_load_tool_returns_definition_wrapper():
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"opentool": "1.0.0", "info": {"title": "demo"}})

    toolkit = ToolKitClient(
        ApiClient(http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    )

    tool = await toolkit.load_tool("tool-1")

    assert tool.info["title"] == "demo"
    assert tool.to_json()["opentool"] == "1.0.0"


@pytest.mark.asyncio
async def test_tool_events_skip_ready_and_send_daemon_key():
    captured = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        captured["key"] = request.headers["x-tool-api-key"]
        captured["snapshot"] = request.url.params["snapshot"]
        return httpx.Response(
            200,
            content=(
                "event: ready\ndata: {}\n\n"
                'event: updated\ndata: {"type":"updated","reason":"refresh",'
                '"occurredAt":"2026-08-13T06:00:00.000Z",'
                '"tool":{"id":"tool-1"}}\n\n'
            ),
            headers={"content-type": "text/event-stream"},
        )

    toolkit = ToolKitClient(
        ApiClient(http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    )
    events = [event async for event in toolkit.subscribe_tool_events("daemon-key")]

    assert captured["key"] == "daemon-key"
    assert captured["snapshot"] == "1"
    assert events == [
        {
            "type": "updated",
            "reason": "refresh",
            "occurredAt": "2026-08-13T06:00:00.000Z",
            "tool": {"id": "tool-1"},
        }
    ]


@pytest.mark.asyncio
async def test_list_tool_preserves_server_metadata_and_has_public_type():
    payload = [
        {
            "id": "tool-1",
            "alias": "web",
            "host": "127.0.0.1",
            "port": 9001,
            "status": "running",
            "serverId": "server-1",
            "server": {
                "namespace": "native",
                "name": "websearch",
                "version": "1.2.0",
            },
            "materializedArtifactDigest": "sha256:demo",
            "contentState": "current",
            "futureField": True,
        }
    ]

    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=payload)

    toolkit = ToolKitClient(
        ApiClient(http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    )
    result = await toolkit.list_tool()

    assert result == payload
    assert get_type_hints(ToolKitClient.list_tool)["return"] == list[ToolDto]


@pytest.mark.asyncio
async def test_list_and_load_accept_optional_bearer_token_and_list_query():
    requests = []

    async def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == "/toolkit/list":
            return httpx.Response(200, json=[])
        return httpx.Response(200, json={"opentool": "1.0.0", "info": {}})

    toolkit = ToolKitClient(
        ApiClient(http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    )

    await toolkit.list_tool(all="1", bearer_token="token-1")
    await toolkit.load_tool("tool-1", bearer_token="token-1")

    assert requests[0].url.path == "/toolkit/list"
    assert requests[0].url.params["all"] == "1"
    assert requests[0].headers["authorization"] == "Bearer token-1"
    assert requests[1].url.path == "/toolkit/tool-1/load"
    assert requests[1].headers["authorization"] == "Bearer token-1"


@pytest.mark.asyncio
async def test_call_posts_function_call_and_preserves_unknown_return_fields():
    captured = {}
    function_call = {
        "id": "call-1",
        "name": "status",
        "arguments": {"depth": 1},
    }
    payload = {
        "id": "call-1",
        "result": {"ok": True},
        "futureField": {"trace": "trace-1"},
    }

    async def handler(request: httpx.Request) -> httpx.Response:
        captured["method"] = request.method
        captured["path"] = request.url.path
        captured["body"] = request.content
        captured["authorization"] = request.headers["authorization"]
        return httpx.Response(200, json=payload)

    toolkit = ToolKitClient(
        ApiClient(http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    )
    result = await toolkit.call("tool-1", function_call, bearer_token="token-1")

    assert captured == {
        "method": "POST",
        "path": "/toolkit/tool-1/call",
        "body": b'{"id":"call-1","name":"status","arguments":{"depth":1}}',
        "authorization": "Bearer token-1",
    }
    assert result == payload


@pytest.mark.asyncio
async def test_stream_call_parses_named_events_json_text_and_sse_id():
    captured = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        captured["method"] = request.method
        captured["path"] = request.url.path
        captured["body"] = request.content
        captured["authorization"] = request.headers["authorization"]
        return httpx.Response(
            200,
            content=(
                'event: START\ndata: {"started":true}\n\n'
                'id: evt-2\nevent: DATA\ndata: {"json":"payload"}\n\n'
                "event: DONE\ndata: complete\n\n"
                'event: ERROR\ndata: {"message":"boom"}\n\n'
            ),
            headers={"content-type": "text/event-stream"},
        )

    toolkit = ToolKitClient(
        ApiClient(http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    )
    stream = toolkit.streamCall(
        "tool-1",
        {"id": "call-1", "name": "status", "arguments": {}},
        bearer_token="token-1",
    )
    events = [event async for event in stream]

    assert captured["method"] == "POST"
    assert captured["path"] == "/toolkit/tool-1/streamCall"
    assert captured["authorization"] == "Bearer token-1"
    assert json.loads(captured["body"]) == {
        "id": "call-1",
        "name": "status",
        "arguments": {},
    }
    assert events == [
        {"event": "START", "data": {"started": True}},
        {"event": "DATA", "data": {"json": "payload"}, "id": "evt-2"},
        {"event": "DONE", "data": "complete"},
        {"event": "ERROR", "data": {"message": "boom"}},
    ]
    assert get_type_hints(ToolKitClient.stream_call)["return"] is ToolStream
    assert get_type_hints(ToolKitClient.streamCall)["return"] is ToolStream
    assert isinstance(stream, ToolStream)


@pytest.mark.asyncio
async def test_stream_call_closes_response_when_iterator_is_closed_early():
    captured = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        response = httpx.Response(
            200,
            content=(
                'event: START\ndata: {"started":true}\n\n'
                'event: DATA\ndata: {"value":1}\n\n'
            ),
            headers={"content-type": "text/event-stream"},
        )
        captured["response"] = response
        return response

    toolkit = ToolKitClient(
        ApiClient(http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    )
    stream = toolkit.stream_call(
        "tool-1", {"id": "call-1", "name": "status", "arguments": {}}
    )

    assert (await anext(stream))["event"] == "START"
    await stream.aclose()

    assert captured["response"].is_closed


@pytest.mark.asyncio
async def test_stream_call_closes_response_when_stream_raises():
    source = ExplodingStream()

    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            stream=source,
            headers={"content-type": "text/event-stream"},
        )

    toolkit = ToolKitClient(
        ApiClient(http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    )
    stream = toolkit.stream_call(
        "tool-1", {"id": "call-1", "name": "status", "arguments": {}}
    )

    assert (await anext(stream))["event"] == "START"
    with pytest.raises(RuntimeError, match="stream failed"):
        await anext(stream)

    assert source.closed is True


@pytest.mark.parametrize("readme_name", ["README.md", "README-zh_CN.md"])
def test_toolkit_readme_uses_registered_websearch_tool_and_real_call_shape(readme_name):
    readme = (Path(__file__).parents[1] / readme_name).read_text()

    assert 'registration = await sdk.agentos.register_bundle(' in readme
    assert '"opentoolServers": [' in readme
    assert '"name": "opentool-server-websearch"' in readme
    assert '(tool.get("server") or {}).get("name")' in readme
    assert 'tool_id = websearch_tool["id"]' in readme
    assert 'definition = await sdk.toolkit.load_tool(tool_id)' in readme
    assert '"name": "websearch"' in readme
    assert '"query": "AgentOS"' in readme
    assert '"max_results": 5' in readme
    assert 'sdk.toolkit.load_tool("tool-id")' not in readme
    assert '`stream_call()`' in readme
    assert '`streamCall`' in readme


@pytest.mark.asyncio
async def test_stream_call_closes_response_when_iteration_is_cancelled():
    source = BlockingStream()

    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            stream=source,
            headers={"content-type": "text/event-stream"},
        )

    toolkit = ToolKitClient(
        ApiClient(http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    )
    stream = toolkit.stream_call(
        "tool-1", {"id": "call-1", "name": "status", "arguments": {}}
    )

    assert (await anext(stream))["event"] == "START"
    pending_event = asyncio.create_task(anext(stream))
    await asyncio.sleep(0)
    pending_event.cancel()
    with pytest.raises(asyncio.CancelledError):
        await pending_event

    assert source.closed is True
