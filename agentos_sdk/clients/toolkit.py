from __future__ import annotations

import json
from typing import Any, AsyncIterator

from agentos_sdk.protocol import OpenToolDefinition, ToolDto
from agentos_sdk.transport import ApiClient, iter_sse


class ToolKitClient:
    def __init__(self, api_client: ApiClient | None = None) -> None:
        self.api_client = api_client or ApiClient()

    async def list_tool(self, all: str | None = None) -> list[ToolDto]:
        return await self.api_client.request(
            "/toolkit/list",
            query={"all": all} if all else None,
        )

    async def load_tool(self, tool_id: str) -> OpenToolDefinition | None:
        response = await self.api_client.request(f"/toolkit/{tool_id}/load")
        if response is None:
            return None
        return OpenToolDefinition(response)

    async def subscribe_tool_events(
        self,
        daemon_api_key: str,
        snapshot: bool = True,
    ) -> AsyncIterator[dict[str, Any]]:
        response = await self.api_client.request_stream(
            "/toolkit/events",
            query={"snapshot": "1" if snapshot else "0"},
            headers={"x-tool-api-key": daemon_api_key},
        )
        async for event in iter_sse(response):
            if event.event == "ready":
                continue
            yield json.loads(event.data)

    listTool = list_tool
    loadTool = load_tool
    subscribeToolEvents = subscribe_tool_events
