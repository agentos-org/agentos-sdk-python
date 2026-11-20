import json
from types import MappingProxyType

import httpx
import pytest

from agentos_sdk import AgentOSSDK, ApiError
from agentos_sdk.clients.harnesskit import HarnessKitClient
from agentos_sdk.sdk import HarnessKitModule
from agentos_sdk.transport import ApiClient


_PRIVATE_TOOLS_REGISTRATION = {
    "endpoint": "http://127.0.0.1:8123/",
    "token": "12345678-1234-1234-1234-123456789abc",
    "specification": {
        "opentool": "1.0.0",
        "info": {"title": "App tools", "version": "1.0.0"},
        "functions": [
            {
                "name": "list_assets",
                "description": "List assets",
                "parameters": [],
                "return": {"name": "result", "schema": {"type": "object"}},
            }
        ],
    },
}


def _event(sequence: int, event_type: str = "run.started", run_id: str = "run-1") -> dict:
    return {
        "eventId": f"event-{sequence}",
        "threadId": "thread-1",
        "runId": run_id,
        "sequence": sequence,
        "timestamp": "2026-10-09T00:00:00Z",
        "type": event_type,
        "lifecycle": "started",
        "data": {},
    }


def _frame(event: dict) -> str:
    return f"id: {event['sequence']}\nevent: {event['type']}\ndata: {json.dumps(event)}\n\n"


def _sse_response(body: str = "") -> httpx.Response:
    return httpx.Response(
        200,
        content=": harness-events\n\n" + body,
        headers={"content-type": "text/event-stream"},
    )


class _TrackedStream(httpx.AsyncByteStream):
    """Response body that records whether the connection was released."""

    def __init__(self, chunks: list[bytes]) -> None:
        self._chunks = chunks
        self.closed = False

    async def __aiter__(self):
        for chunk in self._chunks:
            yield chunk

    async def aclose(self) -> None:
        self.closed = True


def _client(handler) -> HarnessKitClient:
    return HarnessKitClient(
        ApiClient(http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    )


def _sdk(handler) -> AgentOSSDK:
    return AgentOSSDK(http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))


class _Recorder:
    """Records requests and answers every HarnessKit route with a small JSON body."""

    def __init__(self, response: httpx.Response | None = None) -> None:
        self.requests: list[httpx.Request] = []
        self._response = response

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self._response or httpx.Response(200, json={"ok": True})

    @property
    def last(self) -> httpx.Request:
        return self.requests[-1]

    @property
    def raw_paths(self) -> list[str]:
        return [request.url.raw_path.decode() for request in self.requests]


class _Gateway:
    """Fake AgentOS gateway covering AppKit registration and HarnessKit routes."""

    def __init__(
        self,
        *,
        reject_command: bool = False,
        expire_first_runtime_token: bool = False,
        expire_first_events_open: bool = False,
        events: list[dict] | None = None,
    ) -> None:
        self.reject_command = reject_command
        self.expire_first_runtime_token = expire_first_runtime_token
        self.expire_first_events_open = expire_first_events_open
        self.events = events if events is not None else [_event(13)]
        self.requests: list[httpx.Request] = []
        self.register_count = 0
        self.runtime_requests = 0
        self.events_requests = 0

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path
        if path == "/appkit/register":
            self.register_count += 1
            return httpx.Response(200, json={"token": f"token-{self.register_count}"})
        if path == "/harnesskit/v1/runtime/harness-engine":
            self.runtime_requests += 1
            if self.expire_first_runtime_token and self.runtime_requests == 1:
                return httpx.Response(401, json={"error": {"message": "invalid app token"}})
            return httpx.Response(
                200,
                json={
                    "status": "ready",
                    "engine": "agentos",
                    "availableEngines": ["agentos"],
                    "switching": False,
                },
            )
        if path == "/harnesskit/v1/threads":
            return httpx.Response(
                200,
                json={
                    "threads": [
                        {
                            "threadId": "thread-1",
                            "updatedAt": "2026-10-09T00:00:00Z",
                            "messages": [],
                        }
                    ]
                },
            )
        if path == "/harnesskit/v1/threads/thread-1/commands":
            if self.reject_command:
                return httpx.Response(
                    400,
                    json={
                        "commandId": "command-1",
                        "status": "rejected",
                        "threadId": "thread-1",
                        "reason": "thread_busy",
                    },
                )
            return httpx.Response(
                202,
                json={"commandId": "command-1", "status": "queued", "threadId": "thread-1"},
            )
        if path == "/harnesskit/v1/threads/thread-1/events":
            self.events_requests += 1
            if self.expire_first_events_open and self.events_requests == 1:
                return httpx.Response(401, json={"error": {"message": "invalid app token"}})
            return _sse_response("".join(_frame(event) for event in self.events))
        raise AssertionError(f"Unhandled {request.method} {path}")

    @property
    def harness_requests(self) -> list[httpx.Request]:
        return [r for r in self.requests if r.url.path.startswith("/harnesskit")]


# --- HarnessKitClient: routes, methods, bodies ------------------------------------------


@pytest.mark.asyncio
async def test_client_sends_bearer_token_and_uses_documented_routes():
    recorder = _Recorder()
    client = _client(recorder)

    await client.health("tok")
    await client.get_runtime("tok")
    await client.switch_engine("tok", "codex")
    await client.list_threads("tok")
    await client.get_thread("tok", "thread-1")
    await client.rename_thread("tok", "thread-1", "New title")
    await client.delete_thread("tok", "thread-1")
    await client.get_run_result("tok", "run-1")
    await client.get_operational_snapshot("tok")

    assert [(r.method, r.url.path) for r in recorder.requests] == [
        ("GET", "/harnesskit/healthz"),
        ("GET", "/harnesskit/v1/runtime/harness-engine"),
        ("POST", "/harnesskit/v1/runtime/harness-engine"),
        ("GET", "/harnesskit/v1/threads"),
        ("GET", "/harnesskit/v1/threads/thread-1"),
        ("PATCH", "/harnesskit/v1/threads/thread-1"),
        ("DELETE", "/harnesskit/v1/threads/thread-1"),
        ("GET", "/harnesskit/v1/runs/run-1/result"),
        ("GET", "/harnesskit/v1/ops/snapshot"),
    ]
    assert {r.headers["authorization"] for r in recorder.requests} == {"Bearer tok"}
    assert json.loads(recorder.requests[2].content) == {"engine": "codex"}
    assert json.loads(recorder.requests[5].content) == {"title": "New title"}
    assert recorder.requests[4].content == b""
    assert recorder.requests[6].content == b""


@pytest.mark.asyncio
async def test_client_percent_encodes_thread_and_run_ids():
    recorder = _Recorder()
    client = _client(recorder)

    await client.get_thread("tok", "team a/thread?1")
    await client.get_run_result("tok", "run/1")

    assert recorder.raw_paths == [
        "/harnesskit/v1/threads/team%20a%2Fthread%3F1",
        "/harnesskit/v1/runs/run%2F1/result",
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_id", ["", ".", ".."])
async def test_client_rejects_empty_and_dot_ids_without_sending_requests(bad_id):
    recorder = _Recorder()
    client = _client(recorder)

    calls = [
        client.get_thread("tok", bad_id),
        client.rename_thread("tok", bad_id, "title"),
        client.delete_thread("tok", bad_id),
        client.register_private_tools("tok", bad_id, _PRIVATE_TOOLS_REGISTRATION),
        client.start_run("tok", bad_id, {"requestId": "r"}),
        client.submit_command("tok", bad_id, {"type": "stop_turn", "commandId": "c"}),
        client.get_run_result("tok", bad_id),
        client.open_events("tok", bad_id),
    ]
    for call in calls:
        with pytest.raises(ValueError):
            await call

    assert recorder.requests == []


@pytest.mark.asyncio
async def test_client_registers_private_tools_with_encoded_thread_and_callback_credentials():
    recorder = _Recorder(httpx.Response(200, json={"toolId": "app-private:abc123"}))
    client = _client(recorder)

    result = await client.register_private_tools(
        "app-token", "thread/a", MappingProxyType(_PRIVATE_TOOLS_REGISTRATION)
    )

    assert result == {"toolId": "app-private:abc123"}
    assert recorder.last.method == "PUT"
    assert recorder.last.url.raw_path == b"/harnesskit/v1/threads/thread%2Fa/private-tools"
    assert recorder.last.headers["authorization"] == "Bearer app-token"
    assert json.loads(recorder.last.content) == _PRIVATE_TOOLS_REGISTRATION


@pytest.mark.asyncio
async def test_list_threads_returns_empty_list_when_threads_field_is_absent():
    client = _client(_Recorder(httpx.Response(200, json={})))
    assert await client.list_threads("tok") == []

    client = _client(_Recorder(httpx.Response(200, json=[])))
    assert await client.list_threads("tok") == []

    client = _client(_Recorder(httpx.Response(200, json={"threads": [{"threadId": "t"}]})))
    assert await client.list_threads("tok") == [{"threadId": "t"}]


@pytest.mark.asyncio
async def test_start_run_overrides_thread_id_and_preserves_extension_fields():
    recorder = _Recorder(httpx.Response(202, json={"status": "accepted", "runId": "run-1"}))
    client = _client(recorder)
    request = {
        "requestId": "request-1",
        "goal": "hello",
        "llmConfig": {"model": "model-1"},
        "queueMode": "append",
        "toolPolicy": {"allowedToolIds": ["app-private:abc123"]},
        "threadId": "stale-body-thread",
    }

    accepted = await client.start_run("tok", "thread-1", request)

    assert accepted["runId"] == "run-1"
    assert recorder.last.method == "POST"
    assert recorder.last.url.path == "/harnesskit/v1/threads/thread-1/runs"
    assert json.loads(recorder.last.content) == {
        "requestId": "request-1",
        "goal": "hello",
        # Unset llmConfig fields are not invented by the SDK.
        "llmConfig": {"model": "model-1"},
        "queueMode": "append",
        "toolPolicy": {"allowedToolIds": ["app-private:abc123"]},
        "threadId": "thread-1",
    }
    assert request["threadId"] == "stale-body-thread"  # caller's dict is not mutated


@pytest.mark.asyncio
async def test_submit_command_posts_command_with_path_thread_id():
    recorder = _Recorder(
        httpx.Response(202, json={"commandId": "command-1", "status": "queued", "runId": "run-1"})
    )
    client = _client(recorder)

    receipt = await client.submit_command(
        "tok", "thread-1", {"type": "submit_turn", "commandId": "command-1", "input": "hello"}
    )

    assert receipt == {"commandId": "command-1", "status": "queued", "runId": "run-1"}
    assert recorder.last.url.path == "/harnesskit/v1/threads/thread-1/commands"
    assert json.loads(recorder.last.content) == {
        "type": "submit_turn",
        "commandId": "command-1",
        "input": "hello",
        "threadId": "thread-1",
    }


@pytest.mark.asyncio
async def test_submit_command_returns_rejected_receipt_from_http_400():
    rejected = {"commandId": "command-1", "status": "rejected", "reason": "thread_busy"}
    client = _client(_Recorder(httpx.Response(400, json=rejected)))

    receipt = await client.submit_command(
        "tok", "thread-1", {"type": "submit_turn", "commandId": "command-1"}
    )

    assert receipt == rejected


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(
            400, json={"error": {"code": "invalid_request", "message": "Unknown command type"}}
        ),
        httpx.Response(401, json={"error": {"code": "unauthorized"}}),
        httpx.Response(500, text="boom"),
        httpx.Response(400, json={"commandId": 1, "status": "rejected"}),
        httpx.Response(400, json={"commandId": "command-1"}),
    ],
)
async def test_submit_command_raises_api_error_when_body_is_not_a_receipt(response):
    client = _client(_Recorder(response))

    with pytest.raises(ApiError) as error:
        await client.submit_command("tok", "thread-1", {"type": "x", "commandId": "command-1"})

    assert error.value.status == response.status_code


@pytest.mark.asyncio
async def test_get_operational_snapshot_surfaces_501_for_unsupported_engines():
    body = {"error": {"code": "operational_snapshot_unavailable", "message": "unsupported"}}
    client = _client(_Recorder(httpx.Response(501, json=body)))

    with pytest.raises(ApiError) as error:
        await client.get_operational_snapshot("tok")

    assert error.value.status == 501
    assert error.value.data == body


# --- HarnessKitClient: events -----------------------------------------------------------


@pytest.mark.asyncio
async def test_events_resumes_after_sequence_and_decodes_frames():
    recorder = _Recorder(
        _sse_response(
            _frame(_event(13))
            + "event: ping\ndata:\n\n"  # keep-alive without payload
            + _frame(_event(14, "run.completed"))
        )
    )
    client = _client(recorder)

    events = [
        event
        async for event in client.events("tok", "thread-1", after_sequence=12, run_id="run-1")
    ]

    assert [(e["sequence"], e["type"]) for e in events] == [(13, "run.started"), (14, "run.completed")]
    assert recorder.last.method == "GET"
    assert recorder.last.url.path == "/harnesskit/v1/threads/thread-1/events"
    assert dict(recorder.last.url.params) == {"afterSequence": "12", "runId": "run-1"}
    assert recorder.last.headers["accept"] == "text/event-stream"
    assert recorder.last.headers["authorization"] == "Bearer tok"


@pytest.mark.asyncio
async def test_events_defaults_to_sequence_zero_and_omits_run_id():
    recorder = _Recorder(_sse_response())
    client = _client(recorder)

    assert [event async for event in client.events("tok", "thread-1")] == []

    assert dict(recorder.last.url.params) == {"afterSequence": "0"}


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_sequence", [-1, 1.5, "3", True, None])
async def test_events_validates_after_sequence_before_connecting(bad_sequence):
    recorder = _Recorder(_sse_response())
    client = _client(recorder)

    with pytest.raises(ValueError, match="non-negative integer"):
        client.events("tok", "thread-1", after_sequence=bad_sequence)
    with pytest.raises(ValueError, match="non-negative integer"):
        await client.open_events("tok", "thread-1", after_sequence=bad_sequence)

    assert recorder.requests == []


@pytest.mark.asyncio
async def test_events_connects_lazily_on_first_iteration():
    recorder = _Recorder(_sse_response(_frame(_event(1))))
    client = _client(recorder)

    stream = client.events("tok", "thread-1")
    assert recorder.requests == []

    assert [event["sequence"] async for event in stream] == [1]
    assert len(recorder.requests) == 1


@pytest.mark.asyncio
async def test_events_rejects_malformed_frames_with_the_event_name():
    client = _client(_Recorder(_sse_response("event: run.started\ndata: {not json\n\n")))
    with pytest.raises(ValueError, match='Invalid HarnessKit SSE event "run.started"'):
        [event async for event in client.events("tok", "thread-1")]

    client = _client(_Recorder(_sse_response("event: run.started\ndata: [1, 2]\n\n")))
    with pytest.raises(ValueError, match="expected a JSON object"):
        [event async for event in client.events("tok", "thread-1")]


@pytest.mark.asyncio
async def test_events_raises_api_error_when_the_stream_cannot_be_opened():
    client = _client(_Recorder(httpx.Response(401, json={"error": "invalid app token"})))

    with pytest.raises(ApiError) as error:
        [event async for event in client.events("tok", "thread-1")]

    assert error.value.status == 401


@pytest.mark.asyncio
async def test_events_closes_the_connection_after_normal_completion():
    stream = _TrackedStream([_frame(_event(1)).encode()])
    client = _client(_Recorder(httpx.Response(200, stream=stream)))

    assert [event["sequence"] async for event in client.events("tok", "thread-1")] == [1]

    assert stream.closed is True


@pytest.mark.asyncio
async def test_events_closes_the_connection_when_stopped_early():
    stream = _TrackedStream([_frame(_event(1)).encode(), _frame(_event(2)).encode()])
    client = _client(_Recorder(httpx.Response(200, stream=stream)))

    events = client.events("tok", "thread-1")
    first = await anext(events)
    assert first["sequence"] == 1
    assert stream.closed is False

    await events.aclose()

    assert stream.closed is True


@pytest.mark.asyncio
async def test_events_closes_the_connection_when_a_frame_is_malformed():
    stream = _TrackedStream([b"data: nope\n\n"])
    client = _client(_Recorder(httpx.Response(200, stream=stream)))

    with pytest.raises(ValueError):
        [event async for event in client.events("tok", "thread-1")]

    assert stream.closed is True


# --- HarnessKitClient: generic request / request_stream ---------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("/healthz", "/harnesskit/healthz"),
        ("healthz", "/harnesskit/healthz"),
        ("  /healthz  ", "/harnesskit/healthz"),
        ("/harnesskit/healthz", "/harnesskit/healthz"),
        ("harnesskit/v1/threads", "/harnesskit/v1/threads"),
        ("/harnesskit", "/harnesskit/"),
        ("/v1/threads/a%20b", "/harnesskit/v1/threads/a%20b"),
        ("/harnesskitx/v1", "/harnesskit/harnesskitx/v1"),
    ],
)
async def test_request_maps_relative_paths_under_the_gateway_prefix(path, expected):
    recorder = _Recorder()
    client = _client(recorder)

    await client.request("tok", path)

    assert recorder.last.url.raw_path.decode() == expected


@pytest.mark.asyncio
async def test_request_keeps_a_query_string_carried_by_the_path():
    recorder = _Recorder()
    client = _client(recorder)

    await client.request("tok", "/v1/threads?limit=2&tag=a&tag=b&flag=")
    await client.request("tok", "/v1/threads?limit=2", query={})
    await client.request("tok", "/v1/threads?limit=2", query={"cursor": None, "page": ""})

    assert [r.url.path for r in recorder.requests] == ["/harnesskit/v1/threads"] * 3
    assert recorder.requests[0].url.query == b"limit=2&tag=a&tag=b&flag="
    assert recorder.requests[1].url.query == b"limit=2"
    assert recorder.requests[2].url.query == b"limit=2"


@pytest.mark.asyncio
async def test_request_merges_path_query_with_explicit_query_preferring_explicit_keys():
    recorder = _Recorder()
    client = _client(recorder)

    await client.request(
        "tok", "/v1/threads?limit=2&tag=a&tag=b&sort=asc#section", query={"limit": 5, "cursor": "x"}
    )

    request = recorder.last
    assert request.url.path == "/harnesskit/v1/threads"
    assert request.url.fragment == ""
    assert request.url.params.multi_items() == [
        ("tag", "a"),
        ("tag", "b"),
        ("sort", "asc"),
        ("limit", "5"),
        ("cursor", "x"),
    ]


@pytest.mark.asyncio
async def test_request_stream_applies_the_same_query_rules():
    recorder = _Recorder(httpx.Response(200, content=b""))
    client = _client(recorder)

    response = await client.request_stream(
        "tok", "/v1/custom/stream?runId=old&keep=1", query={"runId": "new"}
    )
    await response.aclose()

    assert recorder.last.url.params.multi_items() == [("keep", "1"), ("runId", "new")]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "path",
    [
        "",
        "   ",
        "https://evil.example/v1/threads",
        "HTTP://evil.example/",
        "custom+scheme://host/x",
        "/v1/../secret",
        "/v1/./threads",
        "/harnesskit/../secret",
        "/v1/%2e%2e/secret",
        "/v1/%2E%2E/secret",
        "/v1/.%2e/secret",
        "/v1/%zz",
        "/v1/100%",
        "/v1/%FF",
    ],
)
async def test_request_rejects_unsafe_paths_without_sending_anything(path):
    recorder = _Recorder()
    client = _client(recorder)

    with pytest.raises(ValueError):
        await client.request("tok", path)
    with pytest.raises(ValueError):
        await client.request_stream("tok", path)

    assert recorder.requests == []


@pytest.mark.asyncio
async def test_request_rejects_non_string_paths():
    client = _client(_Recorder())

    with pytest.raises(TypeError):
        await client.request("tok", None)  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_request_replaces_caller_authorization_headers():
    recorder = _Recorder()
    client = _client(recorder)

    await client.request(
        "tok", "/v1/threads", headers={"Authorization": "Bearer evil", "X-Trace": "1"}
    )

    assert recorder.last.headers.get_list("authorization") == ["Bearer tok"]
    assert recorder.last.headers["x-trace"] == "1"


@pytest.mark.asyncio
async def test_request_forwards_method_query_and_json_body():
    recorder = _Recorder()
    client = _client(recorder)

    result = await client.request(
        "tok", "/v1/custom", method="PUT", query={"dryRun": True}, data={"a": 1}
    )

    assert result == {"ok": True}
    assert recorder.last.method == "PUT"
    assert recorder.last.url.params["dryRun"] == "True"
    assert json.loads(recorder.last.content) == {"a": 1}


@pytest.mark.asyncio
async def test_request_stream_returns_an_open_response_the_caller_closes():
    stream = _TrackedStream([b"hello"])
    recorder = _Recorder(httpx.Response(200, stream=stream))
    client = _client(recorder)

    response = await client.request_stream(
        "tok", "/v1/custom/stream", headers={"accept": "text/event-stream"}
    )
    assert recorder.last.headers["authorization"] == "Bearer tok"
    assert recorder.last.headers["accept"] == "text/event-stream"
    assert await response.aread() == b"hello"
    await response.aclose()

    assert stream.closed is True


def test_client_camel_case_aliases_point_to_the_same_methods():
    for snake, camel in [
        ("get_runtime", "getRuntime"),
        ("switch_engine", "switchEngine"),
        ("list_threads", "listThreads"),
        ("get_thread", "getThread"),
        ("rename_thread", "renameThread"),
        ("delete_thread", "deleteThread"),
        ("register_private_tools", "registerPrivateTools"),
        ("start_run", "startRun"),
        ("submit_command", "submitCommand"),
        ("open_events", "openEvents"),
        ("get_run_result", "getRunResult"),
        ("get_operational_snapshot", "getOperationalSnapshot"),
        ("request_stream", "requestStream"),
    ]:
        assert getattr(HarnessKitClient, camel) is getattr(HarnessKitClient, snake)


# --- AgentOSSDK.harnesskit facade -------------------------------------------------------


@pytest.mark.asyncio
async def test_facade_uses_the_appkit_token_for_runtime_and_thread_requests():
    gateway = _Gateway()

    async with _sdk(gateway) as sdk:
        await sdk.agentos.register_bundle({"bundleId": "com.example.harness"})
        runtime = await sdk.harnesskit.get_runtime()
        threads = await sdk.harnesskit.list_threads()

    assert runtime["engine"] == "agentos"
    assert [thread["threadId"] for thread in threads] == ["thread-1"]
    assert [r.url.path for r in gateway.requests] == [
        "/appkit/register",
        "/harnesskit/v1/runtime/harness-engine",
        "/harnesskit/v1/threads",
    ]
    assert gateway.requests[1].headers["authorization"] == "Bearer token-1"
    assert gateway.requests[2].headers["authorization"] == "Bearer token-1"


@pytest.mark.asyncio
async def test_facade_requires_register_bundle_before_any_request():
    gateway = _Gateway()

    async with _sdk(gateway) as sdk:
        with pytest.raises(RuntimeError, match="Bearer token is not set"):
            await sdk.harnesskit.health()
        with pytest.raises(RuntimeError, match="Bearer token is not set"):
            await anext(sdk.harnesskit.events(thread_id="thread-1"))

    assert gateway.requests == []


@pytest.mark.asyncio
async def test_facade_refreshes_an_expired_token_and_retries_once():
    gateway = _Gateway(expire_first_runtime_token=True)

    async with _sdk(gateway) as sdk:
        await sdk.agentos.register_bundle({"bundleId": "com.example.harness"})
        runtime = await sdk.harnesskit.get_runtime()

    assert runtime["engine"] == "agentos"
    assert gateway.register_count == 2
    assert [
        r.headers["authorization"]
        for r in gateway.requests
        if r.url.path.endswith("/harness-engine")
    ] == ["Bearer token-1", "Bearer token-2"]


@pytest.mark.asyncio
async def test_facade_surfaces_forbidden_runtime_controls_without_refreshing_token():
    forbidden = {
        "error": {
            "code": "harness_host_access_forbidden",
            "message": "Only the built-in Harness App can access host runtime controls",
        }
    }
    register_count = 0

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal register_count
        if request.url.path == "/appkit/register":
            register_count += 1
            return httpx.Response(200, json={"token": f"token-{register_count}"})
        return httpx.Response(403, json=forbidden)

    async with _sdk(handler) as sdk:
        await sdk.agentos.register_bundle({"bundleId": "com.example.external"})
        with pytest.raises(ApiError) as error:
            await sdk.harnesskit.get_operational_snapshot()

    assert error.value.status == 403
    assert error.value.data == forbidden
    assert register_count == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("expired_status", [401, 403])
async def test_facade_refreshes_private_tool_registration_without_changing_callback_token(
    expired_status,
):
    requests: list[httpx.Request] = []
    register_count = 0

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal register_count
        if request.url.path == "/appkit/register":
            register_count += 1
            return httpx.Response(200, json={"token": f"app-token-{register_count}"})
        requests.append(request)
        if len(requests) == 1:
            return httpx.Response(expired_status, json={"error": "token expired"})
        return httpx.Response(200, json={"toolId": "app-private:abc123"})

    async with _sdk(handler) as sdk:
        await sdk.agentos.register_bundle({"bundleId": "com.example.external"})
        result = await sdk.harnesskit.register_private_tools(
            thread_id="thread/a", registration=_PRIVATE_TOOLS_REGISTRATION
        )

    assert result == {"toolId": "app-private:abc123"}
    assert register_count == 2
    assert [request.headers["authorization"] for request in requests] == [
        "Bearer app-token-1",
        "Bearer app-token-2",
    ]
    assert all(request.method == "PUT" for request in requests)
    assert all(
        request.url.raw_path == b"/harnesskit/v1/threads/thread%2Fa/private-tools"
        for request in requests
    )
    assert [json.loads(request.content) for request in requests] == [
        _PRIVATE_TOOLS_REGISTRATION,
        _PRIVATE_TOOLS_REGISTRATION,
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("use_generic_request", [False, True])
async def test_private_tool_access_denial_preserves_the_active_app_token(use_generic_request):
    forbidden = {"error": {"code": "harness_host_access_forbidden", "message": "access denied"}}
    requests: list[httpx.Request] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == "/appkit/register":
            return httpx.Response(200, json={"token": "app-token"})
        if request.url.path == "/harnesskit/healthz":
            return httpx.Response(200, json={"status": "ok"})
        return httpx.Response(403, json=forbidden)

    async with _sdk(handler) as sdk:
        await sdk.agentos.register_bundle({"bundleId": "com.example.external"})
        with pytest.raises(ApiError) as error:
            if use_generic_request:
                await sdk.harnesskit.request(
                    "/v1/threads/thread/private-tools",
                    method="PUT",
                    data=_PRIVATE_TOOLS_REGISTRATION,
                )
            else:
                await sdk.harnesskit.register_private_tools(
                    thread_id="thread", registration=_PRIVATE_TOOLS_REGISTRATION
                )
        assert error.value.status == 403
        assert error.value.data == forbidden
        await sdk.harnesskit.health()

    assert [request.url.path for request in requests] == [
        "/appkit/register",
        "/harnesskit/v1/threads/thread/private-tools",
        "/harnesskit/healthz",
    ]
    assert requests[-1].headers["authorization"] == "Bearer app-token"


@pytest.mark.asyncio
async def test_facade_returns_rejected_command_receipts_without_refreshing_the_token():
    gateway = _Gateway(reject_command=True)

    async with _sdk(gateway) as sdk:
        await sdk.agentos.register_bundle({"bundleId": "com.example.harness"})
        receipt = await sdk.harnesskit.submit_command(
            thread_id="thread-1",
            command={"type": "submit_turn", "commandId": "command-1", "input": "hello"},
        )

    assert receipt["commandId"] == "command-1"
    assert receipt["status"] == "rejected"
    assert receipt["reason"] == "thread_busy"
    assert gateway.register_count == 1
    assert json.loads(gateway.harness_requests[-1].content) == {
        "type": "submit_turn",
        "commandId": "command-1",
        "threadId": "thread-1",
        "input": "hello",
    }


@pytest.mark.asyncio
async def test_facade_events_resume_from_after_sequence_and_filter_by_run_id():
    gateway = _Gateway()

    async with _sdk(gateway) as sdk:
        await sdk.agentos.register_bundle({"bundleId": "com.example.harness"})
        events = [
            event
            async for event in sdk.harnesskit.events(
                thread_id="thread-1", after_sequence=12, run_id="run-1"
            )
        ]

    assert len(events) == 1
    assert events[0]["sequence"] == 13
    assert events[0]["type"] == "run.started"
    request = gateway.harness_requests[-1]
    assert dict(request.url.params) == {"afterSequence": "12", "runId": "run-1"}
    assert request.headers["authorization"] == "Bearer token-1"
    assert request.headers["accept"] == "text/event-stream"


@pytest.mark.asyncio
async def test_facade_events_refresh_the_token_when_opening_the_stream_fails():
    gateway = _Gateway(expire_first_events_open=True)

    async with _sdk(gateway) as sdk:
        await sdk.agentos.register_bundle({"bundleId": "com.example.harness"})
        events = [event async for event in sdk.harnesskit.events(thread_id="thread-1")]

    assert [event["sequence"] for event in events] == [13]
    assert gateway.register_count == 2
    assert [r.headers["authorization"] for r in gateway.harness_requests] == [
        "Bearer token-1",
        "Bearer token-2",
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_sequence", [-1, 2.5, True])
async def test_facade_events_validate_after_sequence_before_any_request(bad_sequence):
    gateway = _Gateway()

    async with _sdk(gateway) as sdk:
        await sdk.agentos.register_bundle({"bundleId": "com.example.harness"})
        with pytest.raises(ValueError, match="non-negative integer"):
            sdk.harnesskit.events(thread_id="thread-1", after_sequence=bad_sequence)

    assert gateway.harness_requests == []


@pytest.mark.asyncio
async def test_facade_events_release_the_connection_when_stopped_early():
    stream = _TrackedStream([_frame(_event(1)).encode(), _frame(_event(2)).encode()])

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/appkit/register":
            return httpx.Response(200, json={"token": "token-1"})
        return httpx.Response(200, stream=stream)

    async with _sdk(handler) as sdk:
        await sdk.agentos.register_bundle({"bundleId": "com.example.harness"})
        events = sdk.harnesskit.events(thread_id="thread-1")
        assert (await anext(events))["sequence"] == 1
        assert stream.closed is False
        await events.aclose()

    assert stream.closed is True


@pytest.mark.asyncio
async def test_facade_wraps_every_endpoint_with_the_registered_token():
    recorder_state: list[httpx.Request] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/appkit/register":
            return httpx.Response(200, json={"token": "token-1"})
        recorder_state.append(request)
        return httpx.Response(200, json={"ok": True})

    async with _sdk(handler) as sdk:
        await sdk.agentos.register_bundle({"bundleId": "com.example.harness"})
        harness = sdk.harnesskit
        await harness.health()
        await harness.get_runtime()
        await harness.switch_engine(engine="deepseek")
        await harness.list_threads()
        await harness.get_thread(thread_id="thread-1")
        await harness.rename_thread(thread_id="thread-1", title="Renamed")
        await harness.delete_thread(thread_id="thread-1")
        await harness.start_run(
            thread_id="thread-1",
            request={"requestId": "request-1", "goal": "go", "llmConfig": {"model": "m"}},
        )
        await harness.get_run_result(run_id="run-1")
        await harness.get_operational_snapshot()
        await harness.request("/v1/custom", method="POST", data={"x": 1})
        response = await harness.request_stream("/v1/custom/stream")
        await response.aclose()

    assert [(r.method, r.url.path) for r in recorder_state] == [
        ("GET", "/harnesskit/healthz"),
        ("GET", "/harnesskit/v1/runtime/harness-engine"),
        ("POST", "/harnesskit/v1/runtime/harness-engine"),
        ("GET", "/harnesskit/v1/threads"),
        ("GET", "/harnesskit/v1/threads/thread-1"),
        ("PATCH", "/harnesskit/v1/threads/thread-1"),
        ("DELETE", "/harnesskit/v1/threads/thread-1"),
        ("POST", "/harnesskit/v1/threads/thread-1/runs"),
        ("GET", "/harnesskit/v1/runs/run-1/result"),
        ("GET", "/harnesskit/v1/ops/snapshot"),
        ("POST", "/harnesskit/v1/custom"),
        ("GET", "/harnesskit/v1/custom/stream"),
    ]
    assert {r.headers["authorization"] for r in recorder_state} == {"Bearer token-1"}
    assert json.loads(recorder_state[2].content) == {"engine": "deepseek"}
    assert json.loads(recorder_state[5].content) == {"title": "Renamed"}
    assert json.loads(recorder_state[7].content)["threadId"] == "thread-1"


def test_facade_camel_case_aliases_point_to_the_same_methods():
    for snake, camel in [
        ("get_runtime", "getRuntime"),
        ("switch_engine", "switchEngine"),
        ("list_threads", "listThreads"),
        ("get_thread", "getThread"),
        ("rename_thread", "renameThread"),
        ("delete_thread", "deleteThread"),
        ("register_private_tools", "registerPrivateTools"),
        ("start_run", "startRun"),
        ("submit_command", "submitCommand"),
        ("get_run_result", "getRunResult"),
        ("get_operational_snapshot", "getOperationalSnapshot"),
        ("request_stream", "requestStream"),
    ]:
        assert getattr(HarnessKitModule, camel) is getattr(HarnessKitModule, snake)


def test_sdk_exposes_low_level_client_and_facade_attributes():
    sdk = AgentOSSDK()

    assert isinstance(sdk.harnessKit, HarnessKitClient)
    assert sdk.harnessKit.api_client is sdk.api_client
    assert isinstance(sdk.harnesskit, HarnessKitModule)


def test_packages_export_the_harnesskit_client_and_types():
    import agentos_sdk
    from agentos_sdk import clients

    assert clients.HarnessKitClient is HarnessKitClient
    assert "HarnessKitClient" in clients.__all__
    for name in [
        "HarnessKitCommand",
        "HarnessKitCommandReceipt",
        "HarnessKitEngineId",
        "HarnessKitEngineSwitchResult",
        "HarnessKitEvent",
        "HarnessKitHealth",
        "HarnessKitLlmConfig",
        "HarnessKitOperationalSnapshot",
        "HarnessKitRunAccepted",
        "HarnessKitRunError",
        "HarnessKitRunRequest",
        "HarnessKitRunResult",
        "HarnessKitRunUsage",
        "HarnessKitRuntimeInfo",
        "HarnessKitThreadDeleteResult",
        "HarnessKitThreadMessage",
        "HarnessKitThreadRenameResult",
        "HarnessKitThreadSnapshot",
    ]:
        assert name in agentos_sdk.__all__
        assert hasattr(agentos_sdk, name)
