from __future__ import annotations

import json
from typing import Any, AsyncGenerator, Mapping

from agentos_sdk.transport import ApiClient, iter_sse


class DiscoveryKitClient:
    def __init__(self, api_client: ApiClient | None = None) -> None:
        self.api_client = api_client or ApiClient()

    async def get_peers(self, bearer_token: str) -> list[dict[str, Any]]:
        return await self.api_client.request(
            "/discoverykit/peers",
            headers=_auth(bearer_token),
        )

    async def stream_peers(
        self, bearer_token: str
    ) -> AsyncGenerator[dict[str, Any], None]:
        response = await self.api_client.request_stream(
            "/discoverykit/peers/stream",
            headers=_auth(bearer_token),
        )
        async for event in iter_sse(response):
            if event.data:
                yield json.loads(event.data)

    async def get_self(self, bearer_token: str) -> dict[str, Any]:
        return await self.api_client.request(
            "/discoverykit/self",
            headers=_auth(bearer_token),
        )

    async def register(
        self, bearer_token: str, request: Mapping[str, Any] | None = None
    ) -> dict[str, Any]:
        return await self.api_client.request(
            "/discoverykit/register",
            method="POST",
            headers=_auth(bearer_token),
            data=dict(request) if request else {},
        )

    async def unregister(self, bearer_token: str) -> dict[str, Any]:
        return await self.api_client.request(
            "/discoverykit/unregister",
            method="POST",
            headers=_auth(bearer_token),
            data={},
        )

    getPeers = get_peers
    streamPeers = stream_peers
    getSelf = get_self


def _auth(token: str) -> dict[str, str]:
    return {"authorization": f"Bearer {token}"}
