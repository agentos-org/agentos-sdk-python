import json
from datetime import datetime, timezone

import httpx
import pytest

from agentos_sdk.clients.cronkit import CronKitClient
from agentos_sdk.transport import ApiClient


@pytest.mark.asyncio
async def test_create_task_applies_defaults_and_bearer_token():
    captured = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        captured["auth"] = request.headers["authorization"]
        captured["body"] = json.loads(request.content.decode())
        return httpx.Response(200, json={"cronId": "cron-1", "spec": captured["body"]["spec"]})

    client = CronKitClient(
        ApiClient(http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    )

    task = await client.create_task(
        "token-1",
        {"name": "daily", "schedule": "0 0 * * *", "spec": {"systemPrompt": "x", "content": []}},
    )

    assert task["cronId"] == "cron-1"
    assert captured["auth"] == "Bearer token-1"
    assert captured["body"]["enabled"] is True
    assert captured["body"]["concurrency"] == "skipIfRunning"
    assert captured["body"]["spec"]["timeoutSeconds"] == 3600


@pytest.mark.asyncio
async def test_run_queries_and_task_mutations_match_cronkit_routes():
    seen = []

    async def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode()) if request.content else None
        seen.append((request.method, request.url.path, dict(request.url.params), body))
        return httpx.Response(200, json={"ok": True})

    client = CronKitClient(
        ApiClient(http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    )

    await client.list_runs(
        "token-1",
        cron_id="cron-1",
        after=datetime(2026, 1, 1, tzinfo=timezone.utc),
        before=datetime(2026, 1, 2, tzinfo=timezone.utc),
        limit=5,
    )
    await client.list_run_messages("token-1", "run-1", offset=10)
    await client.enable_task("token-1", "cron-1")
    await client.disable_task("token-1", "cron-1")
    await client.run_task_now("token-1", "cron-1", datetime(2026, 1, 1, tzinfo=timezone.utc))

    assert seen[0] == (
        "GET",
        "/cronkit/run/list",
        {
            "cronId": "cron-1",
            "after": "2026-01-01T00:00:00+00:00",
            "before": "2026-01-02T00:00:00+00:00",
            "limit": "5",
        },
        None,
    )
    assert seen[1] == (
        "GET",
        "/cronkit/run/messages",
        {"runId": "run-1", "offset": "10"},
        None,
    )
    assert seen[2][1:] == ("/cronkit/task/setEnabled", {}, {"cronId": "cron-1", "enabled": True})
    assert seen[3][1:] == ("/cronkit/task/setEnabled", {}, {"cronId": "cron-1", "enabled": False})
    assert seen[4][1:] == (
        "/cronkit/task/runNow",
        {},
        {"cronId": "cron-1", "scheduledAt": "2026-01-01T00:00:00+00:00"},
    )
