from __future__ import annotations

from typing import Any, AsyncIterator, Mapping
from urllib.parse import urlsplit

from agentos_sdk.protocol import AccessToken, AppOpenToolRegistration, AppOpenToolRegistrationResult
from agentos_sdk.transport import ApiClient, SseEvent, iter_sse


class AppKitClient:
    def __init__(self, api_client: ApiClient | None = None) -> None:
        self.api_client = api_client or ApiClient()

    async def register_bundle(self, bundle: Mapping[str, Any]) -> AccessToken:
        return await self.api_client.request("/appkit/register", method="POST", data=dict(bundle))

    async def register_open_tool(
        self, bearer_token: str, registration: AppOpenToolRegistration
    ) -> AppOpenToolRegistrationResult:
        """Register a local listener with the token used to open its SSE subscription."""
        path = "/appkit/opentool/register"
        gateway = urlsplit(self.api_client.build_url(path))
        if gateway.scheme not in {"http", "https"} or gateway.hostname not in {
            "127.0.0.1",
            "localhost",
            "::1",
        }:
            raise ValueError("App OpenTool registration requires a loopback gateway")
        return await self.api_client.request(
            path,
            method="POST",
            headers={"authorization": f"Bearer {bearer_token}"},
            data=registration,
            allow_redirects=False,
        )

    async def subscribe(self, bearer_token: str) -> AsyncIterator[SseEvent]:
        response = await self.api_client.request_stream(
            "/appkit/subscribe",
            headers={"authorization": f"Bearer {bearer_token}"},
        )
        async for event in iter_sse(response):
            yield event

    registerBundle = register_bundle
    registerOpenTool = register_open_tool
