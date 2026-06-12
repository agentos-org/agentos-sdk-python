import json

import httpx
import pytest

from agentos_sdk.transport import ApiClient, ApiError, parse_sse_lines


@pytest.mark.asyncio
async def test_request_builds_url_filters_query_and_parses_json():
    seen = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["body"] = json.loads(request.content.decode())
        return httpx.Response(200, json={"ok": True})

    client = ApiClient(
        base_url="http://example.local:8888/base",
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )

    result = await client.request(
        "/demo",
        method="POST",
        query={"a": "1", "empty": "", "none": None},
        data={"hello": "world"},
    )

    assert result == {"ok": True}
    assert seen["url"] == "http://example.local:8888/base/demo?a=1"
    assert seen["body"] == {"hello": "world"}


@pytest.mark.asyncio
async def test_request_raises_api_error_with_status_and_data():
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": "invalid app token"})

    client = ApiClient(http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))

    with pytest.raises(ApiError) as exc:
        await client.request("/protected")

    assert exc.value.status == 401
    assert exc.value.data == {"error": "invalid app token"}


def test_parse_sse_lines_handles_named_default_and_multiline_data():
    events = list(
        parse_sse_lines(
            [
                "event: custom",
                'data: {"a":1}',
                "",
                "data: line1",
                "data: line2",
                "",
            ]
        )
    )

    assert events[0].event == "custom"
    assert events[0].data == '{"a":1}'
    assert events[1].event == "message"
    assert events[1].data == "line1\nline2"
