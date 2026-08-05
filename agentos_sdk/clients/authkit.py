from __future__ import annotations

from typing import Any, Mapping

from agentos_sdk.transport import ApiClient


class AuthKitClient:
    def __init__(self, api_client: ApiClient | None = None) -> None:
        self.api_client = api_client or ApiClient()

    async def authorize(
        self, bearer_token: str, request: Mapping[str, Any] | None = None
    ) -> dict[str, Any]:
        return await self.api_client.request(
            "/authkit/authorize",
            method="POST",
            headers=_auth(bearer_token),
            data=dict(request) if request else {},
        )

    async def get_status(self, bearer_token: str, request_id: str) -> dict[str, Any]:
        return await self.api_client.request(
            f"/authkit/authorize/{request_id}/status",
            headers=_auth(bearer_token),
        )

    async def exchange_token(
        self, bearer_token: str, request: Mapping[str, Any]
    ) -> dict[str, Any]:
        return await self.api_client.request(
            "/authkit/token",
            method="POST",
            headers=_auth(bearer_token),
            data=dict(request),
        )

    async def get_user_info(self, access_token: str) -> dict[str, Any]:
        return await self.api_client.request(
            "/authkit/userinfo",
            headers=_auth(access_token),
        )

    async def revoke(
        self, bearer_token: str, request: Mapping[str, Any] | None = None
    ) -> dict[str, Any]:
        return await self.api_client.request(
            "/authkit/revoke",
            method="POST",
            headers=_auth(bearer_token),
            data=dict(request) if request else {},
        )

    getStatus = get_status
    exchangeToken = exchange_token
    getUserInfo = get_user_info


def _auth(token: str) -> dict[str, str]:
    return {"authorization": f"Bearer {token}"}
