import json

import httpx
import pytest

from agentos_sdk import (
    AgentMessageHandler,
    AgentOSSDK,
    EventType,
    FunctionCallLifecycleError,
    ToolReturn,
)


@pytest.mark.asyncio
async def test_agentkit_surface_matches_session_only_gateway():
    async def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError(f"Unexpected request: {request.method} {request.url.path}")

    async with AgentOSSDK(
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler))
    ) as sdk:
        for name in (
            "get_agent",
            "getAgent",
            "create_agent",
            "createAgent",
            "update_agent",
            "updateAgent",
            "delete_agent",
            "deleteAgent",
        ):
            assert not hasattr(sdk.agentKit, name)
            assert not hasattr(sdk.agentkit, name)


@pytest.mark.asyncio
async def test_init_session_posts_capability_without_agent_id_query():
    captured = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/appkit/register":
            return httpx.Response(200, json={"token": "token-1"})
        if request.url.path == "/agentkit/initSession":
            captured["params"] = dict(request.url.params)
            captured["body"] = json.loads(request.content)
            return httpx.Response(200, json={"sessionId": "session-1"})
        raise AssertionError(f"Unhandled {request.method} {request.url.path}")

    capability = {
        "systemPrompt": "root",
        "subAgentList": [
            {
                "name": "researcher",
                "capability": {"systemPrompt": "research"},
            }
        ],
    }
    async with AgentOSSDK(
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler))
    ) as sdk:
        await sdk.agentos.register_bundle({"bundleId": "com.demo.app"})
        session = await sdk.agentkit.init_session(capability=capability)

    assert session == {"sessionId": "session-1"}
    assert captured["params"] == {}
    assert captured["body"]["subAgentList"] == capability["subAgentList"]


@pytest.mark.asyncio
async def test_agentkit_chat_routes_function_call_to_callback():
    state = {"callback_body": None, "callback_session": None}

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/appkit/register":
            return httpx.Response(200, json={"token": "token-1"})
        if request.url.path == "/agentkit/chat":
            return httpx.Response(
                200,
                content=(
                    "event: functionCall\n"
                    'data: {"sessionId":"child-1","functionCall":'
                    '{"id":"call-1","name":"demo","arguments":{"q":"ping"}}}\n\n'
                ),
                headers={"content-type": "text/event-stream"},
            )
        if request.url.path == "/agentkit/callback":
            state["callback_session"] = request.url.params["sessionId"]
            state["callback_body"] = json.loads(request.content.decode())
            return httpx.Response(200, json={"ok": True})
        raise AssertionError(f"Unhandled {request.method} {request.url.path}")

    class Handler(AgentMessageHandler):
        async def on_function_call(self, session_id, function_call):
            return ToolReturn(function_call["id"], {"ok": True})

        async def on_message(self, session_id, message):
            pass

        async def on_chunk(self, session_id, chunk):
            pass

        async def on_done(self):
            pass

        async def on_error(self, error):
            raise error

    async with AgentOSSDK(
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler))
    ) as sdk:
        await sdk.agentos.register_bundle({"bundleId": "com.demo.app"})
        await sdk.agentkit.chat({"sessionId": "root"}, {"content": []}, Handler())

    assert state["callback_session"] == "child-1"
    assert state["callback_body"] == {"id": "call-1", "result": {"ok": True}}


@pytest.mark.asyncio
async def test_agentkit_chat_routes_stream_function_call_to_stream_callback():
    state = {"bodies": []}

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/appkit/register":
            return httpx.Response(200, json={"token": "token-1"})
        if request.url.path == "/agentkit/chat":
            return httpx.Response(
                200,
                content=(
                    "event: functionCall\n"
                    'data: {"sessionId":"child-1","stream":true,"functionCall":'
                    '{"id":"call-1","name":"demo","arguments":{}}}\n\n'
                ),
                headers={"content-type": "text/event-stream"},
            )
        if request.url.path == "/agentkit/streamCallback":
            state["bodies"].append(json.loads(request.content.decode()))
            return httpx.Response(200, json={"ok": True})
        raise AssertionError(f"Unhandled {request.method} {request.url.path}")

    class Handler(AgentMessageHandler):
        async def on_stream_function_call(self, session_id, function_call, on_tool_return):
            on_tool_return(
                {
                    "event": EventType.DATA,
                    "toolReturn": ToolReturn(function_call["id"], {"n": 1}).to_json(),
                }
            )
            on_tool_return(
                {
                    "event": EventType.DONE,
                    "toolReturn": ToolReturn(function_call["id"], {"done": True}).to_json(),
                }
            )

        async def on_message(self, session_id, message):
            pass

        async def on_chunk(self, session_id, chunk):
            pass

        async def on_done(self):
            pass

        async def on_error(self, error):
            raise error

    async with AgentOSSDK(
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler))
    ) as sdk:
        await sdk.agentos.register_bundle({"bundleId": "com.demo.app"})
        await sdk.agentkit.chat({"sessionId": "root"}, {"content": []}, Handler())

    assert state["bodies"] == [
        {"event": "data", "toolReturn": {"id": "call-1", "result": {"n": 1}}},
        {"event": "done", "toolReturn": {"id": "call-1", "result": {"done": True}}},
    ]


@pytest.mark.asyncio
async def test_history_routes_defaults_camel_keywords_and_validation():
    seen = []

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/appkit/register":
            return httpx.Response(200, json={"token": "token-1"})
        seen.append((request.url.path, dict(request.url.params)))
        return httpx.Response(200, json=[])

    async with AgentOSSDK(
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler))
    ) as sdk:
        await sdk.agentos.register_bundle({"bundleId": "com.demo.app"})
        await sdk.agentkit.history(session_id="root", page=2, page_size=50)
        await sdk.agentkit.history_summary(session_id="root")
        await sdk.agentkit.historySummary(sessionId="root", page=2, pageSize=20)
        await sdk.agentkit.history_process(session_id="root", original_task_id="task-1")
        await sdk.agentkit.historyProcess(
            sessionId="root",
            originalTaskId="task-1",
            page=3,
            pageSize=25,
        )
        request_count = len(seen)
        for invalid in (
            {"page": 0},
            {"page": -1},
            {"page": 1.5},
            {"page": True},
            {"page_size": 0},
            {"page_size": 201},
            {"page_size": 1.5},
            {"page_size": False},
        ):
            with pytest.raises(ValueError):
                await sdk.agentkit.history_summary(session_id="root", **invalid)
        with pytest.raises(ValueError):
            await sdk.agentkit.history_process(session_id="root", original_task_id="   ")
        assert len(seen) == request_count

    assert seen == [
        ("/agentkit/history", {"sessionId": "root", "page": "2", "pageSize": "50"}),
        (
            "/agentkit/history/summary",
            {"sessionId": "root", "page": "1", "pageSize": "30"},
        ),
        (
            "/agentkit/history/summary",
            {"sessionId": "root", "page": "2", "pageSize": "20"},
        ),
        (
            "/agentkit/history/process",
            {
                "sessionId": "root",
                "originalTaskId": "task-1",
                "page": "1",
                "pageSize": "50",
            },
        ),
        (
            "/agentkit/history/process",
            {
                "sessionId": "root",
                "originalTaskId": "task-1",
                "page": "3",
                "pageSize": "25",
            },
        ),
    ]


@pytest.mark.asyncio
async def test_history_apis_retry_with_refreshed_app_token():
    register_count = 0
    tokens = []

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal register_count
        if request.url.path == "/appkit/register":
            register_count += 1
            return httpx.Response(200, json={"token": f"token-{register_count}"})
        tokens.append(request.headers["authorization"])
        if (
            request.url.path == "/agentkit/history/summary"
            and request.headers["authorization"] == "Bearer token-1"
        ):
            return httpx.Response(401, json={"error": "unauthorized"})
        return httpx.Response(200, json=[])

    async with AgentOSSDK(
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler))
    ) as sdk:
        await sdk.agentos.register_bundle({"bundleId": "com.demo.app"})
        await sdk.agentkit.history_summary(session_id="root")
        await sdk.agentkit.history_process(session_id="root", original_task_id="task-1")

    assert tokens == ["Bearer token-1", "Bearer token-2", "Bearer token-2"]
    assert register_count == 2


@pytest.mark.asyncio
async def test_chat_routes_each_event_to_its_child_session_with_root_fallback():
    seen_messages, seen_chunks, seen_calls = [], [], []
    callback_sessions, stream_callback_sessions = [], []
    lines = [
        'event: message\ndata: {"sessionId":"child-message"}\n\n',
        'event: chunk\ndata: {"sessionId":"child-chunk"}\n\n',
        'event: message\ndata: {"sessionId":""}\n\n',
        'event: chunk\ndata: {}\n\n',
        (
            'event: functionCall\ndata: {"sessionId":"child-call",'
            '"functionCall":{"id":"c1","name":"tool"}}\n\n'
        ),
        (
            'event: functionCall\ndata: {"sessionId":"child-stream","stream":true,'
            '"functionCall":{"id":"c2","name":"tool"}}\n\n'
        ),
        (
            'event: functionCall\ndata: {"sessionId":"",'
            '"functionCall":{"id":"c3","name":"tool"}}\n\n'
        ),
        (
            'event: functionCall\ndata: {"stream":true,'
            '"functionCall":{"id":"c4","name":"tool"}}\n\n'
        ),
    ]

    async def http_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/appkit/register":
            return httpx.Response(200, json={"token": "token-1"})
        if request.url.path == "/agentkit/chat":
            return httpx.Response(
                200,
                content="".join(lines),
                headers={"content-type": "text/event-stream"},
            )
        session = request.url.params["sessionId"]
        if request.url.path == "/agentkit/callback":
            callback_sessions.append(session)
        else:
            stream_callback_sessions.append(session)
        return httpx.Response(200, json={"ok": True})

    class Handler(AgentMessageHandler):
        async def on_message(self, session_id, message):
            seen_messages.append(session_id)

        async def on_chunk(self, session_id, chunk):
            seen_chunks.append(session_id)

        async def on_function_call(self, session_id, call):
            seen_calls.append(session_id)
            return ToolReturn(call["id"], {"ok": True})

        async def on_stream_function_call(self, session_id, call, send):
            seen_calls.append(session_id)
            send(
                {
                    "event": EventType.DONE,
                    "toolReturn": ToolReturn(call["id"], {"ok": True}).to_json(),
                }
            )

        async def on_done(self):
            pass

        async def on_error(self, error):
            raise error

    async with AgentOSSDK(
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(http_handler))
    ) as sdk:
        await sdk.agentos.register_bundle({"bundleId": "com.demo.app"})
        await sdk.agentkit.chat({"sessionId": "root"}, {"content": []}, Handler())

    assert seen_messages == ["child-message", "root"]
    assert seen_chunks == ["child-chunk", "root"]
    assert seen_calls == ["child-call", "child-stream", "root", "root"]
    assert callback_sessions == ["child-call", "root"]
    assert stream_callback_sessions == ["child-stream", "root"]


class LifecycleHandler(AgentMessageHandler):
    def __init__(self, mode):
        self.mode = mode
        self.errors = []
        self.done = 0

    async def on_message(self, session_id, message):
        pass

    async def on_chunk(self, session_id, chunk):
        pass

    async def on_done(self):
        self.done += 1

    async def on_error(self, error):
        self.errors.append(error)

    async def on_function_call(self, session_id, call):
        if self.mode == "handler_error":
            raise RuntimeError("application handler failed")
        return ToolReturn(call["id"], {"ok": True})

    async def on_stream_function_call(self, session_id, call, send):
        if self.mode == "stream_handler_error":
            raise RuntimeError("stream application handler failed")
        send(
            {
                "event": EventType.DONE,
                "toolReturn": ToolReturn(call["id"], {"ok": True}).to_json(),
            }
        )


async def run_lifecycle_case(payload, mode, callback_status=200):
    posts = []

    async def http_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/appkit/register":
            return httpx.Response(200, json={"token": "token-1"})
        if request.url.path == "/agentkit/chat":
            body = f"event: functionCall\ndata: {json.dumps(payload)}\n\n"
            return httpx.Response(
                200,
                content=body,
                headers={"content-type": "text/event-stream"},
            )
        posts.append(
            (
                request.url.path,
                request.url.params["sessionId"],
                json.loads(request.content),
            )
        )
        if callback_status >= 400:
            return httpx.Response(
                callback_status,
                json={"error": "callback unavailable"},
            )
        return httpx.Response(200, json={"ok": True})

    app_handler = LifecycleHandler(mode)
    async with AgentOSSDK(
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(http_handler))
    ) as sdk:
        await sdk.agentos.register_bundle({"bundleId": "com.demo.app"})
        await sdk.agentkit.chat(
            {"sessionId": "root"},
            {"content": []},
            app_handler,
        )
    return app_handler, posts


@pytest.mark.asyncio
async def test_regular_handler_failure_posts_structured_error_and_stops():
    huge = "private-argument-" * 1000
    payload = {
        "sessionId": "child",
        "functionCall": {
            "id": "call-1",
            "name": "write_html",
            "arguments": {"content": huge},
        },
    }
    handler, posts = await run_lifecycle_case(payload, "handler_error")

    error = handler.errors[0]
    assert isinstance(error, FunctionCallLifecycleError)
    assert error.stage == "function_call_handler_failed"
    assert error.callback_mode == "callback"
    assert huge not in str(error)
    assert handler.done == 0
    assert posts == [
        (
            "/agentkit/callback",
            "child",
            {
                "id": "call-1",
                "result": {
                    "error": "FunctionCallHandlerError",
                    "stage": "function_call_handler_failed",
                    "message": "application handler failed",
                },
            },
        )
    ]


@pytest.mark.asyncio
async def test_stream_handler_failure_posts_one_terminal_error():
    payload = {
        "sessionId": "child",
        "stream": True,
        "functionCall": {"id": "call-2", "name": "stream_tool"},
    }
    handler, posts = await run_lifecycle_case(payload, "stream_handler_error")

    assert handler.errors[0].stage == "function_call_handler_failed"
    assert handler.errors[0].callback_mode == "streamCallback"
    assert posts == [
        (
            "/agentkit/streamCallback",
            "child",
            {
                "event": "error",
                "toolReturn": {
                    "id": "call-2",
                    "result": {
                        "error": "FunctionCallHandlerError",
                        "stage": "function_call_handler_failed",
                        "message": "stream application handler failed",
                    },
                },
            },
        )
    ]


@pytest.mark.asyncio
async def test_callback_post_failure_has_callback_stage_context():
    payload = {
        "sessionId": "child",
        "functionCall": {"id": "call-3", "name": "tool"},
    }
    handler, posts = await run_lifecycle_case(payload, "success", 500)

    error = handler.errors[0]
    assert isinstance(error, FunctionCallLifecycleError)
    assert error.stage == "function_call_callback_failed"
    assert error.session_id == "child"
    assert error.call_id == "call-3"
    assert error.callback_mode == "callback"
    assert len(posts) == 1


@pytest.mark.asyncio
async def test_malformed_function_call_has_parse_stage_context():
    handler, posts = await run_lifecycle_case({"sessionId": "child"}, "success")

    error = handler.errors[0]
    assert isinstance(error, FunctionCallLifecycleError)
    assert error.stage == "function_call_parse_failed"
    assert error.session_id == "child"
    assert posts == []


@pytest.mark.asyncio
async def test_large_function_call_survives_irregular_sse_chunks():
    content = ("<section>中文🙂\n</section>" * 20000)[:300000]
    payload = {
        "sessionId": "child",
        "functionCall": {
            "id": "large-1",
            "name": "write_html",
            "arguments": {"content": content},
        },
    }
    raw = f"event: functionCall\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n".encode()
    lifecycle = []
    callback_bodies = []

    class IrregularStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            offset = 0
            sizes = (1, 2, 7, 31, 4096)
            index = 0
            while offset < len(raw):
                size = sizes[index % len(sizes)]
                yield raw[offset : offset + size]
                offset += size
                index += 1

    async def http_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/appkit/register":
            return httpx.Response(200, json={"token": "token-1"})
        if request.url.path == "/agentkit/chat":
            return httpx.Response(
                200,
                stream=IrregularStream(),
                headers={"content-type": "text/event-stream"},
            )
        lifecycle.append("callback")
        callback_bodies.append(json.loads(request.content))
        return httpx.Response(200, json={"ok": True})

    class Handler(AgentMessageHandler):
        async def on_function_call(self, session_id, call):
            lifecycle.append("handler")
            assert session_id == "child"
            assert call["arguments"]["content"] == content
            return ToolReturn(call["id"], {"ok": True})

        async def on_message(self, session_id, message):
            pass

        async def on_chunk(self, session_id, chunk):
            pass

        async def on_done(self):
            lifecycle.append("done")

        async def on_error(self, error):
            raise error

    async with AgentOSSDK(
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(http_handler))
    ) as sdk:
        await sdk.agentos.register_bundle({"bundleId": "com.demo.app"})
        await sdk.agentkit.chat({"sessionId": "root"}, {"content": []}, Handler())

    assert lifecycle == ["handler", "callback", "done"]
    assert callback_bodies == [{"id": "large-1", "result": {"ok": True}}]
