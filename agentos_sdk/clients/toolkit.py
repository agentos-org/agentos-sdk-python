from __future__ import annotations

import json
from typing import Any, AsyncGenerator, AsyncIterator, Mapping

import httpx

from agentos_sdk.protocol import (
    OpenToolDefinition,
    ToolDto,
    ToolLifecycleEventDto,
    ToolStream,
    ToolStreamEvent,
)
from agentos_sdk.transport import ApiClient, SseEvent, iter_sse


class ToolKitClient:
    def __init__(self, api_client: ApiClient | None = None) -> None:
        self.api_client = api_client or ApiClient()

    async def list_tool(
        self,
        all: str | None = None,
        bearer_token: str | None = None,
    ) -> list[ToolDto]:
        return await self.api_client.request(
            "/toolkit/list",
            query={"all": all} if all is not None else None,
            headers=_auth(bearer_token),
        )

    async def load_tool(
        self,
        tool_id: str,
        bearer_token: str | None = None,
    ) -> OpenToolDefinition | None:
        response = await self.api_client.request(
            f"/toolkit/{tool_id}/load",
            headers=_auth(bearer_token),
        )
        if response is None:
            return None
        return OpenToolDefinition(response)

    async def call(
        self,
        tool_id: str,
        function_call: Mapping[str, Any],
        bearer_token: str | None = None,
    ) -> dict[str, Any]:
        return await self.api_client.request(
            f"/toolkit/{tool_id}/call",
            method="POST",
            headers=_auth(bearer_token),
            data=dict(function_call),
        )

    def stream_call(
        self,
        tool_id: str,
        function_call: Mapping[str, Any],
        bearer_token: str | None = None,
    ) -> ToolStream:
        return _ToolStreamIterator(
            self.api_client,
            tool_id,
            function_call,
            bearer_token,
        )

    async def _open_stream_call(
        self,
        tool_id: str,
        function_call: Mapping[str, Any],
        bearer_token: str | None = None,
    ) -> ToolStream:
        stream = _ToolStreamIterator(
            self.api_client,
            tool_id,
            function_call,
            bearer_token,
        )
        return await stream.open()

    async def subscribe_tool_events(
        self,
        daemon_api_key: str,
        snapshot: bool = True,
    ) -> AsyncIterator[ToolLifecycleEventDto]:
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
    streamCall = stream_call
    subscribeToolEvents = subscribe_tool_events


class _ToolStreamIterator(AsyncIterator[ToolStreamEvent]):
    def __init__(
        self,
        api_client: ApiClient,
        tool_id: str,
        function_call: Mapping[str, Any],
        bearer_token: str | None,
    ) -> None:
        self._api_client = api_client
        self._tool_id = tool_id
        self._function_call = dict(function_call)
        self._headers = _auth(bearer_token)
        self._events: AsyncGenerator[SseEvent, None] | None = None
        self._response: httpx.Response | None = None
        self._closed = False

    async def open(self) -> _ToolStreamIterator:
        if self._closed or self._events is not None:
            return self
        response = await self._api_client.request_stream(
            f"/toolkit/{self._tool_id}/streamCall",
            method="POST",
            headers=self._headers,
            data=self._function_call,
        )
        if self._closed:
            await response.aclose()
            return self
        self._response = response
        self._events = iter_sse(response)
        return self

    def __aiter__(self) -> _ToolStreamIterator:
        return self

    async def __anext__(self) -> ToolStreamEvent:
        if self._closed:
            raise StopAsyncIteration
        try:
            await self.open()
            if self._events is None:
                raise StopAsyncIteration
            event = await anext(self._events)
        except StopAsyncIteration:
            self._closed = True
            self._response = None
            raise
        except BaseException:
            await self.aclose()
            raise

        try:
            data = json.loads(event.data)
        except (TypeError, json.JSONDecodeError):
            data = event.data
        result: ToolStreamEvent = {"event": event.event, "data": data}
        if event.id is not None:
            result["id"] = event.id
        return result

    async def aclose(self) -> None:
        self._closed = True
        events = self._events
        response = self._response
        self._events = None
        self._response = None
        if events is not None:
            await events.aclose()
        elif response is not None:
            await response.aclose()


def _auth(bearer_token: str | None) -> dict[str, str] | None:
    if bearer_token is None:
        return None
    return {"authorization": f"Bearer {bearer_token}"}
