import json

import httpx
import pytest

from agentos_sdk.transport import ApiClient, ApiError, SseEvent, iter_sse, parse_sse_lines


class ChunkedStream(httpx.AsyncByteStream):
    def __init__(self, chunks: list[bytes]) -> None:
        self.chunks = chunks

    async def __aiter__(self):
        for chunk in self.chunks:
            yield chunk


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
async def test_requests_keep_a_query_string_already_present_in_the_path():
    seen: list[str] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return httpx.Response(200, json={"ok": True})

    client = ApiClient(
        base_url="http://example.local:8888",
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )

    await client.request("/demo?a=1")
    await client.request("/demo?a=1", query={"empty": "", "none": None})
    response = await client.request_stream("/demo?a=1")
    await response.aclose()
    # An explicit query replaces the path's own query string; merging is the caller's job.
    await client.request("/demo?a=1", query={"b": "2"})

    assert seen == [
        "http://example.local:8888/demo?a=1",
        "http://example.local:8888/demo?a=1",
        "http://example.local:8888/demo?a=1",
        "http://example.local:8888/demo?b=2",
    ]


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


def test_parse_sse_preserves_trailing_spaces_id_and_eof_event():
    events = list(
        parse_sse_lines(
            [
                "id: evt-1",
                "event: custom  ",
                "data: value with trailing spaces  ",
            ]
        )
    )

    assert events == [
        SseEvent(event="custom  ", data="value with trailing spaces  ", id="evt-1")
    ]


@pytest.mark.asyncio
async def test_iter_sse_preserves_unicode_across_byte_chunks_and_closes():
    raw = 'event: functionCall\ndata: {"text":"中文🙂"}\n\n'.encode()
    response = httpx.Response(
        200,
        stream=ChunkedStream([raw[index : index + 1] for index in range(len(raw))]),
    )

    events = [event async for event in iter_sse(response)]

    assert events == [SseEvent(event="functionCall", data='{"text":"中文🙂"}')]
    assert response.is_closed
