import json

import httpx
import pytest

from agentos_sdk import AgentOSSDK, ApiError
from agentos_sdk.clients.notifykit import NotifyKitClient
from agentos_sdk.sdk import NotifyKitModule
from agentos_sdk.transport import ApiClient

_EVENT = {
    "eventType": "billing.invoice_ready",
    "title": "Invoice ready",
    "message": "Your October invoice is ready.",
    "subjectId": "invoice-1",
}

_PUBLISHED = {
    "accepted": True,
    "notification": {
        "id": "notification-1",
        "source": "com.example.billing",
        "sourceType": "app",
        "eventType": "billing.invoice_ready",
        "category": "billing",
        "title": "Invoice ready",
        "message": "Your October invoice is ready.",
        "level": "info",
        "createdAt": "2026-10-09T00:00:00Z",
        "updatedAt": "2026-10-09T00:00:00Z",
        "count": 1,
        "subjectId": "invoice-1",
    },
}


def _sdk(handler) -> AgentOSSDK:
    return AgentOSSDK(http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))


@pytest.mark.asyncio
async def test_client_publishes_content_only_events_with_the_bearer_token():
    seen: list[httpx.Request] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=_PUBLISHED)

    client = NotifyKitClient(
        ApiClient(http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    )

    result = await client.publish("tok", _EVENT)

    assert result == _PUBLISHED
    assert len(seen) == 1
    assert seen[0].method == "POST"
    assert seen[0].url.path == "/notifykit/notifications"
    assert seen[0].headers["authorization"] == "Bearer tok"
    assert json.loads(seen[0].content) == _EVENT


@pytest.mark.asyncio
async def test_client_omits_subject_id_when_the_caller_does_not_provide_one():
    bodies: list[dict] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        return httpx.Response(200, json=_PUBLISHED)

    client = NotifyKitClient(
        ApiClient(http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    )
    event = {"eventType": "sync.completed", "title": "Sync done", "message": "All files synced."}

    await client.publish("tok", event)

    assert bodies == [event]


@pytest.mark.asyncio
async def test_client_exposes_rate_limit_details_on_the_api_error():
    limited = {"error": {"code": "rate_limited", "message": "Too many"}, "retryAfterSeconds": 30}

    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json=limited)

    client = NotifyKitClient(
        ApiClient(http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    )

    with pytest.raises(ApiError) as error:
        await client.publish("tok", _EVENT)

    assert error.value.status == 429
    assert error.value.data["retryAfterSeconds"] == 30


@pytest.mark.asyncio
async def test_client_raises_api_error_for_invalid_events():
    invalid = {"error": {"code": "invalid_request", "message": "eventType is invalid"}}

    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json=invalid)

    client = NotifyKitClient(
        ApiClient(http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    )

    with pytest.raises(ApiError) as error:
        await client.publish("tok", {**_EVENT, "eventType": "Bad Type"})

    assert error.value.status == 400
    assert error.value.data == invalid


@pytest.mark.asyncio
async def test_facade_publishes_with_the_registered_app_token():
    seen: list[httpx.Request] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path == "/appkit/register":
            return httpx.Response(200, json={"token": "token-1"})
        return httpx.Response(200, json=_PUBLISHED)

    async with _sdk(handler) as sdk:
        await sdk.agentos.register_bundle({"bundleId": "com.example.billing"})
        result = await sdk.notifykit.publish(request=_EVENT)

    assert result["accepted"] is True
    assert result["notification"]["id"] == "notification-1"
    assert [r.url.path for r in seen] == ["/appkit/register", "/notifykit/notifications"]
    assert seen[1].headers["authorization"] == "Bearer token-1"
    assert json.loads(seen[1].content) == _EVENT


@pytest.mark.asyncio
async def test_facade_refreshes_an_expired_token_and_retries_once():
    publish_requests = 0
    register_count = 0
    tokens: list[str] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal publish_requests, register_count
        if request.url.path == "/appkit/register":
            register_count += 1
            return httpx.Response(200, json={"token": f"token-{register_count}"})
        publish_requests += 1
        tokens.append(request.headers["authorization"])
        if publish_requests == 1:
            return httpx.Response(401, json={"error": {"message": "invalid app token"}})
        return httpx.Response(200, json=_PUBLISHED)

    async with _sdk(handler) as sdk:
        await sdk.agentos.register_bundle({"bundleId": "com.example.billing"})
        result = await sdk.notifykit.publish(request=_EVENT)

    assert result["accepted"] is True
    assert register_count == 2
    assert tokens == ["Bearer token-1", "Bearer token-2"]


@pytest.mark.asyncio
async def test_facade_requires_register_bundle_before_any_request():
    seen: list[httpx.Request] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=_PUBLISHED)

    async with _sdk(handler) as sdk:
        with pytest.raises(RuntimeError, match="Bearer token is not set"):
            await sdk.notifykit.publish(request=_EVENT)

    assert seen == []


@pytest.mark.asyncio
async def test_facade_surfaces_rate_limits_without_retrying():
    publish_requests = 0
    register_count = 0

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal publish_requests, register_count
        if request.url.path == "/appkit/register":
            register_count += 1
            return httpx.Response(200, json={"token": "token-1"})
        publish_requests += 1
        return httpx.Response(429, json={"error": {"code": "rate_limited"}, "retryAfterSeconds": 5})

    async with _sdk(handler) as sdk:
        await sdk.agentos.register_bundle({"bundleId": "com.example.billing"})
        with pytest.raises(ApiError) as error:
            await sdk.notifykit.publish(request=_EVENT)

    assert error.value.status == 429
    assert error.value.data["retryAfterSeconds"] == 5
    assert publish_requests == 1
    assert register_count == 1


def test_sdk_exposes_low_level_client_and_facade_attributes():
    sdk = AgentOSSDK()

    assert isinstance(sdk.notifyKit, NotifyKitClient)
    assert sdk.notifyKit.api_client is sdk.api_client
    assert isinstance(sdk.notifykit, NotifyKitModule)


def test_packages_export_the_notifykit_client_and_types():
    import agentos_sdk
    from agentos_sdk import clients

    assert clients.NotifyKitClient is NotifyKitClient
    assert "NotifyKitClient" in clients.__all__
    for name in [
        "NotifyKitEvent",
        "NotifyKitLevel",
        "NotifyKitNotification",
        "NotifyKitPublishResult",
    ]:
        assert name in agentos_sdk.__all__
        assert hasattr(agentos_sdk, name)
