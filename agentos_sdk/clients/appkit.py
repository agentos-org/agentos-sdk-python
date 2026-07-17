from __future__ import annotations

from typing import Any, AsyncIterator, Mapping

from agentos_sdk.protocol import AccessToken
from agentos_sdk.transport import ApiClient, SseEvent, iter_sse


class AppKitClient:
    def __init__(self, api_client: ApiClient | None = None) -> None:
        self.api_client = api_client or ApiClient()

    async def register_bundle(self, bundle: Mapping[str, Any]) -> AccessToken:
        return await self.api_client.request("/appkit/register", method="POST", data=dict(bundle))

    async def subscribe(self, bearer_token: str) -> AsyncIterator[SseEvent]:
        response = await self.api_client.request_stream(
            "/appkit/subscribe",
            headers={"authorization": f"Bearer {bearer_token}"},
        )
        async for event in iter_sse(response):
            yield event

    registerBundle = register_bundle
