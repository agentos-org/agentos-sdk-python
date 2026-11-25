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

    listTransfers = list_transfers
    getStatus = get_status
    streamProgress = stream_progress


def _auth(token: str) -> dict[str, str]:
    return {"authorization": f"Bearer {token}"}
