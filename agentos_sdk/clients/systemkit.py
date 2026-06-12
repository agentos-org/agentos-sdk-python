from __future__ import annotations

from typing import Any

from agentos_sdk.transport import ApiClient


class SystemKitClient:
    def __init__(self, api_client: ApiClient | None = None) -> None:
        self.api_client = api_client or ApiClient()

    async def get_version(self) -> dict[str, Any]:
        return await self.api_client.request("/version")

    async def get_root(self) -> dict[str, Any]:
        return await self.api_client.request("/")

    async def get_ready(self) -> dict[str, Any]:
        return await self.api_client.request("/ready")

    getVersion = get_version
    getRoot = get_root
    getReady = get_ready
