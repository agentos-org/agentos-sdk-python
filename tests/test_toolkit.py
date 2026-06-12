import httpx
import pytest

from agentos_sdk.clients.toolkit import ToolKitClient
from agentos_sdk.transport import ApiClient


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
                'event: updated\ndata: {"type":"updated","tool":{"id":"tool-1"}}\n\n'
            ),
            headers={"content-type": "text/event-stream"},
        )

    toolkit = ToolKitClient(
        ApiClient(http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    )
    events = [event async for event in toolkit.subscribe_tool_events("daemon-key")]

    assert captured["key"] == "daemon-key"
    assert captured["snapshot"] == "1"
    assert events == [{"type": "updated", "tool": {"id": "tool-1"}}]
