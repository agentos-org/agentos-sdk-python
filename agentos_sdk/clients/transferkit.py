from __future__ import annotations

import json
from typing import Any, AsyncGenerator, Mapping

from agentos_sdk.transport import ApiClient, iter_sse


class TransferKitClient:
    def __init__(self, api_client: ApiClient | None = None) -> None:
        self.api_client = api_client or ApiClient()

    async def send(
        self, bearer_token: str, request: Mapping[str, Any]
    ) -> dict[str, Any]:
        return await self.api_client.request(
            "/transferkit/send",
            method="POST",
            headers=_auth(bearer_token),
            data=dict(request),
        )

    async def list_transfers(self, bearer_token: str) -> list[dict[str, Any]]:
        return await self.api_client.request(
            "/transferkit/transfers",
            headers=_auth(bearer_token),
        )

    async def get_status(
        self, bearer_token: str, transfer_id: str
    ) -> dict[str, Any]:
        return await self.api_client.request(
            f"/transferkit/transfers/{transfer_id}/status",
            headers=_auth(bearer_token),
        )

    async def stream_progress(
        self, bearer_token: str, transfer_id: str
    ) -> AsyncGenerator[dict[str, Any], None]:
        response = await self.api_client.request_stream(
            f"/transferkit/transfers/{transfer_id}/stream",
            headers=_auth(bearer_token),
        )
        async for event in iter_sse(response):
            if event.data:
                yield json.loads(event.data)

    async def cancel(
        self, bearer_token: str, transfer_id: str
    ) -> dict[str, Any]:
        return await self.api_client.request(
            f"/transferkit/transfers/{transfer_id}/cancel",
            method="POST",
            headers=_auth(bearer_token),
            data={},
        )

    async def respond(
        self, bearer_token: str, transfer_id: str, request: Mapping[str, Any]
    ) -> dict[str, Any]:
        return await self.api_client.request(
            f"/transferkit/transfers/{transfer_id}/respond",
            method="POST",
            headers=_auth(bearer_token),
            data=dict(request),
        )

    async def receive_stream(
        self, bearer_token: str
    ) -> AsyncGenerator[dict[str, Any], None]:
        response = await self.api_client.request_stream(
            "/transferkit/receive/stream",
            headers=_auth(bearer_token),
        )
        async for event in iter_sse(response):
            if event.data:
                yield json.loads(event.data)

    async def set_policy(
        self, bearer_token: str, request: Mapping[str, Any]
    ) -> dict[str, Any]:
        return await self.api_client.request(
            "/transferkit/receive/policy",
            method="PUT",
            headers=_auth(bearer_token),
            data=dict(request),
        )

    async def get_policy(self, bearer_token: str) -> dict[str, Any]:
        return await self.api_client.request(
            "/transferkit/receive/policy",
            headers=_auth(bearer_token),
        )

    async def add_history(
        self, bearer_token: str, request: Mapping[str, Any]
    ) -> dict[str, Any]:
        return await self.api_client.request(
            "/transferkit/history",
            method="POST",
            headers=_auth(bearer_token),
            data=dict(request),
        )

    async def get_history(
        self,
        bearer_token: str,
        *,
        device_id: str | None = None,
        user_id: str | None = None,
    ) -> list[dict[str, Any]]:
        return await self.api_client.request(
            "/transferkit/history",
            query={"deviceId": device_id, "userId": user_id},
            headers=_auth(bearer_token),
        )

    async def delete_history(
        self,
        bearer_token: str,
        record_id: str,
        *,
        device_id: str | None = None,
        user_id: str | None = None,
    ) -> dict[str, Any]:
        return await self.api_client.request(
            f"/transferkit/history/{record_id}",
            method="DELETE",
            query={"deviceId": device_id, "userId": user_id},
            headers=_auth(bearer_token),
        )

    async def clear_history(
        self,
        bearer_token: str,
        *,
        device_id: str | None = None,
        user_id: str | None = None,
    ) -> dict[str, Any]:
        return await self.api_client.request(
            "/transferkit/history",
            method="DELETE",
            query={"deviceId": device_id, "userId": user_id},
            headers=_auth(bearer_token),
        )

    listTransfers = list_transfers
    getStatus = get_status
    streamProgress = stream_progress
    receiveStream = receive_stream
    setPolicy = set_policy
    getPolicy = get_policy
    addHistory = add_history
    getHistory = get_history
    deleteHistory = delete_history
    clearHistory = clear_history


def _auth(token: str) -> dict[str, str]:
    return {"authorization": f"Bearer {token}"}
