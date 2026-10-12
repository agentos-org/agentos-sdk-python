from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from agentos_sdk.protocol import NotifyKitPublishResult
from agentos_sdk.transport import ApiClient


class NotifyKitClient:
    """Client for the AgentOS NotifyKit gateway (``/notifykit/*``).

    NotifyKit is content-only: an App provides ``eventType``, ``title``,
    ``message`` and an optional ``subjectId``. Priority, grouping, deduplication
    and presentation are platform policy decisions and cannot be set here.

    ``bearer_token`` is the AppKit token; use ``AgentOSSDK.notifykit`` to have it
    attached and refreshed automatically.
    """

    def __init__(self, api_client: ApiClient | None = None) -> None:
        self.api_client = api_client or ApiClient()

    async def publish(
        self, bearer_token: str, request: Mapping[str, Any]
    ) -> NotifyKitPublishResult:
        """Submit an App event to the notification center (``POST /notifykit/notifications``).

        The response carries the platform-owned notification record and its
        aggregate ``count``: repeated events with the same ``subjectId`` (or the
        same content within a short window) are collapsed into one item.

        Raises ``ApiError`` with status 401 (missing/invalid token), 400 (invalid
        body, for example an ``eventType`` that is not a lowercase dotted name) or
        429 when the App exceeded its rate limit; for 429 ``error.data`` contains
        ``retryAfterSeconds``.
        """
        return await self.api_client.request(
            "/notifykit/notifications",
            method="POST",
            headers=_auth(bearer_token),
            data=dict(request),
        )


def _auth(token: str) -> dict[str, str]:
    return {"authorization": f"Bearer {token}"}
