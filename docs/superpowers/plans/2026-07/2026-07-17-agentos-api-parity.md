# AgentOS API Parity Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Bring the Python SDK to behavioral parity with the current AgentOS AppKit, AgentKit, and ToolKit contracts represented by `agentos-api`, TypeScript SDK 1.3.0, and Dart SDK 0.6.0.

**Architecture:** Preserve the existing async, dictionary-shaped thin facade. Add public `TypedDict`/`Literal` contracts, keep snake_case APIs plus camelCase migration entry points, and isolate transport parsing, low-level route construction, facade auth/event orchestration, and callbacks in their current modules.

**Tech Stack:** Python 3.10+, `httpx`, `asyncio`, `pytest`, `pytest-asyncio`, `ruff`, hatchling

**Design:** `docs/superpowers/specs/2026-07/2026-07-17-agentos-api-parity-design.md`

---

## File Map

- Create `tests/test_protocol.py`: public types, constants, handler breaking change, lifecycle exception.
- Modify `agentos_sdk/protocol.py`: AppKit, AgentKit history, and ToolKit dictionary contracts.
- Modify `agentos_sdk/handlers.py`: replace `callApp` with `appEvent`; add lifecycle error.
- Modify `agentos_sdk/__init__.py`: export application-facing contracts.
- Modify `agentos_sdk/transport.py` and `tests/test_transport.py`: SSE IDs, whitespace, EOF, chunks, closure.
- Modify `agentos_sdk/sdk.py` and `tests/test_sdk_facade.py`: bundle caching and AppKit dispatch.
- Modify `agentos_sdk/clients/agentkit.py` and `tests/test_agentkit.py`: history and stream behavior.
- Modify `agentos_sdk/clients/toolkit.py` and `tests/test_toolkit.py`: ToolKit server metadata typing.
- Modify both READMEs, `CHANGELOG.md`, and `pyproject.toml`: migration and 0.2.0 release.

### Task 1: Public contracts and AppKit handler breaking change

**Files:**
- Create: `tests/test_protocol.py`
- Modify: `agentos_sdk/protocol.py:3-38`
- Modify: `agentos_sdk/handlers.py:3-41`
- Modify: `agentos_sdk/__init__.py:1-14`

- [ ] **Step 1: Write the failing public-contract tests**

Create `tests/test_protocol.py`:

```python
from agentos_sdk import (
    AgentOSEventHandler,
    AppEventType,
    FunctionCallLifecycleError,
    HistoryTurnStatus,
    OpenToolRegistrationStatus,
    OpenToolProvisionFailure,
    OpenToolProvisionSuccess,
    OpenToolAvailability,
)


def test_appkit_handler_exposes_only_app_event_callback():
    handler = AgentOSEventHandler()
    assert hasattr(handler, "on_app_event")
    assert hasattr(handler, "onAppEvent")
    assert not hasattr(handler, "on_call_app")
    assert not hasattr(handler, "onCallApp")


def test_public_status_constants_match_gateway_values():
    assert OpenToolRegistrationStatus.RUNNING == "running"
    assert OpenToolRegistrationStatus.STARTING == "starting"
    assert OpenToolRegistrationStatus.NOT_FOUND == "notFound"
    assert AppEventType.TOOLKIT_PROVISION_SUCCEEDED == "toolkit.provision.succeeded"
    assert AppEventType.TOOLKIT_PROVISION_FAILED == "toolkit.provision.failed"
    assert AppEventType.TOOLKIT_TOOL_AVAILABLE == "toolkit.tool.available"
    assert AppEventType.TOOLKIT_TOOL_UNAVAILABLE == "toolkit.tool.unavailable"
    assert HistoryTurnStatus.values() == ("running", "done", "error", "stopped")


def test_function_call_lifecycle_error_keeps_safe_context():
    cause = RuntimeError("handler failed")
    error = FunctionCallLifecycleError(
        "function_call_handler_failed",
        session_id="child-1",
        call_id="call-1",
        function_name="write_html",
        callback_mode="callback",
        cause=cause,
    )
    assert error.stage == "function_call_handler_failed"
    assert error.session_id == "child-1"
    assert error.call_id == "call-1"
    assert error.function_name == "write_html"
    assert error.callback_mode == "callback"
    assert error.cause is cause
    assert "handler failed" in str(error)
    assert "arguments" not in str(error)


def test_app_event_payload_types_expose_gateway_fields():
    assert OpenToolProvisionSuccess.__required_keys__ == {
        "ref", "name", "status", "server", "id"
    }
    assert OpenToolProvisionFailure.__required_keys__ == {
        "ref", "name", "status", "error"
    }
    assert {"ref", "name", "id", "status", "scope", "reason", "server"} <= (
        OpenToolAvailability.__required_keys__
    )
```

- [ ] **Step 2: Verify RED**

Run: `.venv/bin/python -m pytest tests/test_protocol.py -q`

Expected: import errors for the new public names.

- [ ] **Step 3: Add complete public types and constants**

Extend `agentos_sdk/protocol.py` with these definitions while keeping the existing `Content`, `Session`, `ToolReturn`, `EventToolReturn`, and `OpenToolDefinition`:

```python
OpenToolRegistrationStatusValue = Literal["running", "starting", "notFound"]
HistoryTurnStatusValue = Literal["running", "done", "error", "stopped"]


class OpenToolRegistrationStatus:
    RUNNING = "running"
    STARTING = "starting"
    NOT_FOUND = "notFound"


class AppEventType:
    TOOLKIT_PROVISION_SUCCEEDED = "toolkit.provision.succeeded"
    TOOLKIT_PROVISION_FAILED = "toolkit.provision.failed"
    TOOLKIT_TOOL_AVAILABLE = "toolkit.tool.available"
    TOOLKIT_TOOL_UNAVAILABLE = "toolkit.tool.unavailable"
    APP_COMMAND_REQUESTED = "app.command.requested"


class HistoryTurnStatus:
    RUNNING = "running"
    DONE = "done"
    ERROR = "error"
    STOPPED = "stopped"

    @classmethod
    def values(cls) -> tuple[str, str, str, str]:
        return cls.RUNNING, cls.DONE, cls.ERROR, cls.STOPPED


class OpenToolServerDeclaration(TypedDict):
    ref: str
    name: str


class OpenToolResolvedServer(TypedDict):
    repo: str
    name: str
    tag: str


class OpenToolRegistration(TypedDict):
    ref: str
    status: OpenToolRegistrationStatusValue
    name: NotRequired[str]
    server: NotRequired[OpenToolResolvedServer]
    id: NotRequired[str]


class AppBundle(TypedDict):
    bundleId: str
    appGroupId: NotRequired[str]
    opentoolServers: NotRequired[list[OpenToolServerDeclaration]]


class AccessToken(TypedDict):
    token: str
    bundleId: NotRequired[str]
    appGroupId: NotRequired[str]
    opentoolServers: NotRequired[list[OpenToolRegistration]]


class Welcome(TypedDict):
    bundleId: str
    appGroupId: NotRequired[str]


class AppEvent(TypedDict):
    version: int
    id: str
    type: str
    source: str
    time: str
    subject: str
    data: dict[str, Any]


class AppEventError(TypedDict):
    code: str
    message: str


class OpenToolProvisionSuccess(TypedDict):
    ref: str
    name: str
    status: Literal["running"]
    server: OpenToolResolvedServer
    id: str


class OpenToolProvisionFailure(TypedDict):
    ref: str
    name: str
    status: Literal["failed"]
    error: AppEventError
    server: NotRequired[OpenToolResolvedServer]


class OpenToolAvailability(TypedDict):
    ref: str
    name: str
    id: str
    status: Literal["running", "unavailable"]
    scope: Literal["tool", "daemon"]
    reason: str
    server: OpenToolResolvedServer


class TokenUsage(TypedDict):
    promptTokens: int
    completionTokens: int
    totalTokens: int
    contextUsageRatio: NotRequired[float]


class AgentMessage(TypedDict):
    sessionId: str
    originalTaskId: str
    taskId: str
    role: str
    to: str
    type: str
    content: Any
    createTime: str
    agentId: NotRequired[str]
    parentTaskId: NotRequired[str]
    reasoningContent: NotRequired[str]


class AgentMessageChunk(TypedDict):
    sessionId: str
    taskId: str
    role: str
    to: str
    type: str
    part: Any
    createTime: str
    agentId: NotRequired[str]
    parentTaskId: NotRequired[str]


class TaskStatus(TypedDict):
    status: str
    taskId: NotRequired[str]
    description: NotRequired[dict[str, Any]]


class HistoryTurnSummary(TypedDict):
    originalTaskId: str
    sessionId: str
    userMessage: AgentMessage | None
    finalMessage: AgentMessage | None
    status: HistoryTurnStatusValue
    error: str | None
    createdAt: str | None
    completedAt: str | None
    durationMs: int | None
    usage: TokenUsage | None
    processMessageCount: int


class ToolServerDto(TypedDict):
    repo: str
    name: str
    tag: str


class ToolDto(TypedDict):
    id: str
    alias: NotRequired[str]
    host: NotRequired[str]
    port: NotRequired[int]
    status: NotRequired[str]
    serverId: NotRequired[str]
    server: NotRequired[ToolServerDto]
```

- [ ] **Step 4: Replace the handler and add the lifecycle error**

In `agentos_sdk/handlers.py`, replace `AgentOSEventHandler`, import `Literal`, and add:

```python
FunctionCallFailureStage = Literal[
    "function_call_parse_failed",
    "function_call_handler_failed",
    "function_call_callback_failed",
]
CallbackMode = Literal["callback", "streamCallback"]


class AgentOSEventHandler:
    async def on_welcome(self, welcome: dict[str, Any]) -> None:
        pass

    async def on_app_event(self, event: dict[str, Any]) -> None:
        pass

    async def on_done(self) -> None:
        pass

    async def on_error(self, error: Exception) -> None:
        pass

    onWelcome = on_welcome
    onAppEvent = on_app_event
    onDone = on_done
    onError = on_error


class FunctionCallLifecycleError(Exception):
    def __init__(
        self,
        stage: FunctionCallFailureStage,
        *,
        session_id: str,
        cause: object,
        call_id: str | None = None,
        function_name: str | None = None,
        callback_mode: CallbackMode | None = None,
    ) -> None:
        labels = [f"session_id={session_id}"]
        if call_id:
            labels.append(f"call_id={call_id}")
        if function_name:
            labels.append(f"function_name={function_name}")
        super().__init__(f"{stage}: {' '.join(labels)}: {cause}")
        self.stage = stage
        self.session_id = session_id
        self.call_id = call_id
        self.function_name = function_name
        self.callback_mode = callback_mode
        self.cause = cause
        if isinstance(cause, BaseException):
            self.__cause__ = cause
```

- [ ] **Step 5: Export and verify GREEN**

Replace `agentos_sdk/__init__.py` with:

```python
from .handlers import (
    AgentMessageHandler,
    AgentOSEventHandler,
    EventType,
    FunctionCallLifecycleError,
    ToolReturn,
)
from .protocol import (
    AccessToken,
    AgentMessage,
    AgentMessageChunk,
    AppBundle,
    AppEvent,
    AppEventType,
    HistoryTurnStatus,
    HistoryTurnSummary,
    OpenToolAvailability,
    OpenToolProvisionFailure,
    OpenToolProvisionSuccess,
    OpenToolRegistration,
    OpenToolRegistrationStatus,
    OpenToolResolvedServer,
    OpenToolServerDeclaration,
    TaskStatus,
    ToolDto,
    ToolServerDto,
)
from .sdk import AgentOSSDK
from .transport import ApiClient, ApiError, SseEvent

__all__ = [
    "AccessToken",
    "AgentMessage",
    "AgentMessageChunk",
    "AgentMessageHandler",
    "AgentOSEventHandler",
    "AgentOSSDK",
    "ApiClient",
    "ApiError",
    "AppBundle",
    "AppEvent",
    "AppEventType",
    "EventType",
    "FunctionCallLifecycleError",
    "HistoryTurnStatus",
    "HistoryTurnSummary",
    "OpenToolAvailability",
    "OpenToolProvisionFailure",
    "OpenToolProvisionSuccess",
    "OpenToolRegistration",
    "OpenToolRegistrationStatus",
    "OpenToolResolvedServer",
    "OpenToolServerDeclaration",
    "SseEvent",
    "TaskStatus",
    "ToolDto",
    "ToolReturn",
    "ToolServerDto",
]
```

Run: `.venv/bin/python -m pytest tests/test_protocol.py tests/test_sdk_facade.py -q`

Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add agentos_sdk/protocol.py agentos_sdk/handlers.py agentos_sdk/__init__.py tests/test_protocol.py
git commit -m "feat: add current AgentOS public contracts"
```

### Task 2: SSE integrity and event IDs

**Files:**
- Modify: `tests/test_transport.py:1-66`
- Modify: `agentos_sdk/transport.py:10-167`
- Modify: `agentos_sdk/clients/agentkit.py:75-87`

- [ ] **Step 1: Add failing parser/stream tests**

Append to `tests/test_transport.py`:

```python
from agentos_sdk.transport import SseEvent, iter_sse


class ChunkedStream(httpx.AsyncByteStream):
    def __init__(self, chunks: list[bytes]) -> None:
        self.chunks = chunks

    async def __aiter__(self):
        for chunk in self.chunks:
            yield chunk


def test_parse_sse_preserves_trailing_spaces_id_and_eof_event():
    events = list(parse_sse_lines([
        "id: evt-1",
        "event: custom  ",
        "data: value with trailing spaces  ",
    ]))
    assert events == [
        SseEvent(event="custom  ", data="value with trailing spaces  ", id="evt-1")
    ]


@pytest.mark.asyncio
async def test_iter_sse_preserves_unicode_across_byte_chunks_and_closes():
    raw = 'event: functionCall\ndata: {"text":"中文🙂"}\n\n'.encode()
    response = httpx.Response(
        200,
        stream=ChunkedStream([raw[index:index + 1] for index in range(len(raw))]),
    )
    events = [event async for event in iter_sse(response)]
    assert events == [SseEvent(event="functionCall", data='{"text":"中文🙂"}')]
    assert response.is_closed
```

- [ ] **Step 2: Verify RED**

Run: `.venv/bin/python -m pytest tests/test_transport.py -q`

Expected: `SseEvent` rejects `id` and trailing-space assertions fail.

- [ ] **Step 3: Implement exact SSE field parsing and closure**

Update `SseEvent` and parser:

```python
@dataclass(frozen=True)
class SseEvent:
    event: str
    data: str
    id: str | None = None


def _field_value(line: str, prefix: str) -> str:
    value = line[len(prefix):]
    return value[1:] if value.startswith(" ") else value


def parse_sse_lines(lines: Iterable[str]) -> Iterable[SseEvent]:
    current_event = ""
    current_id: str | None = None
    current_data: list[str] = []
    for raw_line in lines:
        line = raw_line[:-1] if raw_line.endswith("\r") else raw_line
        if line.startswith("event:"):
            current_event = _field_value(line, "event:")
        elif line.startswith("data:"):
            current_data.append(_field_value(line, "data:"))
        elif line.startswith("id:"):
            current_id = _field_value(line, "id:")
        elif line == "" and current_data:
            yield SseEvent(current_event or "message", "\n".join(current_data), current_id)
            current_event, current_id, current_data = "", None, []
    if current_data:
        yield SseEvent(current_event or "message", "\n".join(current_data), current_id)
```

Replace `iter_sse()` with:

```python
async def iter_sse(response: httpx.Response) -> AsyncIterator[SseEvent]:
    buffer: list[str] = []
    try:
        async for line in response.aiter_lines():
            buffer.append(line)
            if line == "":
                for event in parse_sse_lines(buffer):
                    yield event
                buffer.clear()
        if buffer:
            for event in parse_sse_lines(buffer):
                yield event
    finally:
        await response.aclose()
```

Preserve IDs in `AgentKitClient.chat()` with:

```python
yield SseEvent(normalize_agent_event_name(event.event), event.data, event.id)
```

- [ ] **Step 4: Verify and commit**

Run: `.venv/bin/python -m pytest tests/test_transport.py tests/test_agentkit.py tests/test_toolkit.py -q`

Expected: PASS.

```bash
git add agentos_sdk/transport.py agentos_sdk/clients/agentkit.py tests/test_transport.py
git commit -m "fix: preserve AgentOS SSE event integrity"
```

### Task 3: AppKit registration, refresh, and appEvent dispatch

**Files:**
- Modify: `tests/test_sdk_facade.py:1-76`
- Modify: `agentos_sdk/clients/appkit.py:3-13`
- Modify: `agentos_sdk/sdk.py:3-177,462-469`

- [ ] **Step 1: Add a failing defensive-refresh test**

Add `import json`, then append this test:

```python
@pytest.mark.asyncio
async def test_register_returns_opentool_statuses_and_refresh_preserves_bundle_copy():
    requests = []
    declarations = [{"ref": "web", "name": "opentool-server-websearch"}]

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/appkit/register":
            requests.append(json.loads(request.content))
            return httpx.Response(200, json={
                "token": f"token-{len(requests)}",
                "opentoolServers": [
                    {"ref": "web", "status": "running", "id": "tool-1",
                     "server": {"repo": "native", "name": "web", "tag": "1.2.0"}},
                    {"ref": "stock", "status": "starting", "name": "stock"},
                    {"ref": "crawler", "status": "notFound", "name": "crawler"},
                ],
            })
        if request.url.path == "/agentkit/agent":
            if request.headers["authorization"] == "Bearer token-1":
                return httpx.Response(401, json={"error": "invalid app token"})
            return httpx.Response(200, json={"agentId": "agent-1"})
        raise AssertionError(request.url.path)

    async with AgentOSSDK(
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler))
    ) as sdk:
        result = await sdk.agentos.register_bundle(
            {"bundleId": "com.demo.app", "opentoolServers": declarations}
        )
        declarations[0]["name"] = "mutated"
        await sdk.agentkit.get_agent(agent_id="agent-1")

    expected = {
        "bundleId": "com.demo.app",
        "opentoolServers": [{"ref": "web", "name": "opentool-server-websearch"}],
    }
    assert requests == [expected, expected]
    assert [item["status"] for item in result["opentoolServers"]] == [
        "running", "starting", "notFound"
    ]
```

- [ ] **Step 2: Verify RED**

Run: `.venv/bin/python -m pytest tests/test_sdk_facade.py::test_register_returns_opentool_statuses_and_refresh_preserves_bundle_copy -q`

Expected: the second request omits `opentoolServers`.

- [ ] **Step 3: Cache a deep copy of the whole bundle**

In `agentos_sdk/sdk.py`:

```python
from copy import deepcopy

# __init__
self._bundles: dict[_AppAuthKey, dict[str, Any]] = {}

async def register_bundle(self, bundle: Mapping[str, Any]) -> dict[str, Any]:
    registration_bundle = deepcopy(dict(bundle))
    info = await self.appKit.register_bundle(registration_bundle)
    key = _AppAuthKey(
        bundle_id=registration_bundle["bundleId"],
        app_group_id=registration_bundle.get("appGroupId"),
    )
    self._bundles[key] = registration_bundle
    self._cache_token(key, info["token"], activate=True)
    return info
```

Inside `_refresh_app_token`, replace the current bundle construction with:

```python
fallback_bundle: dict[str, Any] = {
    "bundleId": key.bundle_id,
    "appGroupId": key.app_group_id,
}
bundle = deepcopy(self._bundles.get(key, fallback_bundle))
if bundle.get("appGroupId") is None:
    bundle.pop("appGroupId", None)
info = await self.appKit.register_bundle(bundle)
```

Import `AccessToken` in `agentos_sdk/clients/appkit.py` and change `register_bundle()`'s return annotation to `AccessToken`. Apply the same return annotation to `AgentOSSDK.register_bundle()` and `AgentOSModule.register_bundle()`; keep accepting `Mapping[str, Any]` so existing dictionary callers remain valid.

- [ ] **Step 4: Add failing snake/camel appEvent tests**

Add `AgentOSEventHandler` to the `from agentos_sdk import ...` line, then append an executable stream-dispatch test. Keep the four payloads as full gateway envelopes; the compact construction below changes only event-specific fields:

```python
@pytest.mark.asyncio
async def test_subscribe_dispatches_app_events_to_snake_and_camel_handlers():
    event_types = [
        "toolkit.provision.succeeded",
        "toolkit.provision.failed",
        "toolkit.tool.available",
        "toolkit.tool.unavailable",
    ]
    server = {"repo": "native", "name": "web", "tag": "1.2.0"}
    payloads = []
    for index, event_type in enumerate(event_types):
        data = {
            "ref": "web", "name": "web", "id": "tool-1",
            "status": "unavailable" if event_type.endswith("unavailable") else "running",
            "server": server,
        }
        if event_type.endswith("failed"):
            data = {"ref": "web", "name": "web", "status": "failed",
                    "error": {"code": "startFailed", "message": "boom"}}
        if event_type.endswith("available") or event_type.endswith("unavailable"):
            data.update({"scope": "tool", "reason": "recovered"})
        payloads.append({
            "version": 1, "id": f"evt-{index}", "type": event_type,
            "source": "toolkit", "time": "2026-07-15T10:30:00.000Z",
            "subject": "web", "data": data,
        })

    async def http_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/appkit/register":
            return httpx.Response(200, json={"token": "token-1"})
        body = "event: welcome\ndata: {\"bundleId\":\"com.demo.app\"}\n\n"
        body += "".join(
            f"event: appEvent\ndata: {json.dumps(item)}\n\n" for item in payloads
        )
        return httpx.Response(200, content=body, headers={"content-type": "text/event-stream"})

    class SnakeHandler(AgentOSEventHandler):
        def __init__(self):
            self.types = []
            self.done = False
        async def on_app_event(self, event):
            self.types.append(event["type"])
        async def on_done(self):
            self.done = True
        async def on_error(self, error):
            raise error

    class CamelHandler(AgentOSEventHandler):
        def __init__(self):
            self.types = []
        async def onAppEvent(self, event):
            self.types.append(event["type"])
        async def onError(self, error):
            raise error

    for app_handler in (SnakeHandler(), CamelHandler()):
        async with AgentOSSDK(
            http_client=httpx.AsyncClient(transport=httpx.MockTransport(http_handler))
        ) as sdk:
            await sdk.agentos.register_bundle({"bundleId": "com.demo.app"})
            await sdk.agentos.subscribe(app_handler)
        assert app_handler.types == event_types
```

- [ ] **Step 5: Dispatch appEvent and fix generic alias lookup**

Replace the AppKit event branches with:

```python
if event.event == "welcome":
    await _call_handler(handler, "on_welcome", "onWelcome", data)
elif event.event == "appEvent":
    await _call_handler(handler, "on_app_event", "onAppEvent", data)
elif event.event == "error":
    raise RuntimeError(str(data.get("error", data)))
else:
    raise RuntimeError(f"Unknown AgentOS event: {event.event}")
```

Replace `_call_handler` with:

```python
async def _call_handler(
    handler: Any, snake_name: str, camel_name: str, *args: Any, **kwargs: Any
) -> Any:
    method = getattr(handler, snake_name, None)
    implementation = getattr(type(handler), snake_name, None)
    defaults = {
        getattr(AgentOSEventHandler, snake_name, None),
        getattr(AgentMessageHandler, snake_name, None),
    }
    if method is None or implementation in defaults:
        method = getattr(handler, camel_name, None)
    if method is None:
        raise AttributeError(f"Handler does not implement {snake_name} or {camel_name}")
    return await method(*args, **kwargs)
```

- [ ] **Step 6: Verify and commit**

Run: `.venv/bin/python -m pytest tests/test_sdk_facade.py tests/test_protocol.py -q`

Expected: PASS.

```bash
git add agentos_sdk/clients/appkit.py agentos_sdk/sdk.py tests/test_sdk_facade.py
git commit -m "feat: support OpenTool registration and AppKit events"
```

### Task 4: AgentKit history APIs

**Files:**
- Modify: `tests/test_agentkit.py:1-116`
- Modify: `agentos_sdk/clients/agentkit.py:99-102,140-148`
- Modify: `agentos_sdk/sdk.py:335-338,400-407`

- [ ] **Step 1: Add failing route/default/validation tests**

Append this route/default test:

```python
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
            sessionId="root", originalTaskId="task-1", page=3, pageSize=25
        )
        request_count = len(seen)
        for invalid in (
            {"page": 0}, {"page": -1}, {"page": 1.5}, {"page": True},
            {"page_size": 0}, {"page_size": 201},
            {"page_size": 1.5}, {"page_size": False},
        ):
            with pytest.raises(ValueError):
                await sdk.agentkit.history_summary(session_id="root", **invalid)
        with pytest.raises(ValueError):
            await sdk.agentkit.history_process(
                session_id="root", original_task_id="   "
            )
        assert len(seen) == request_count

    assert seen == [
        ("/agentkit/history", {"sessionId": "root", "page": "2", "pageSize": "50"}),
        ("/agentkit/history/summary", {"sessionId": "root", "page": "1", "pageSize": "30"}),
        ("/agentkit/history/summary", {"sessionId": "root", "page": "2", "pageSize": "20"}),
        ("/agentkit/history/process", {"sessionId": "root", "originalTaskId": "task-1", "page": "1", "pageSize": "50"}),
        ("/agentkit/history/process", {"sessionId": "root", "originalTaskId": "task-1", "page": "3", "pageSize": "25"}),
    ]
```

- [ ] **Step 2: Verify RED**

Run: `.venv/bin/python -m pytest tests/test_agentkit.py -q`

Expected: missing-method/signature failures.

- [ ] **Step 3: Implement low-level routes and validation**

Import `AgentMessage` and `HistoryTurnSummary` from `agentos_sdk.protocol`. Replace `AgentKitClient.history()` and add:

```python
async def history(
    self, bearer_token: str, session_id: str, *,
    page: int | None = None, page_size: int | None = None,
) -> list[AgentMessage]:
    return await self.api_client.request(
        "/agentkit/history",
        query={"sessionId": session_id, "page": page, "pageSize": page_size},
        headers=_auth(bearer_token),
    )

async def history_summary(
    self, bearer_token: str, session_id: str, *, page: int = 1, page_size: int = 30
) -> list[HistoryTurnSummary]:
    page, page_size = _history_pagination(page, page_size)
    return await self.api_client.request(
        "/agentkit/history/summary",
        query={"sessionId": session_id, "page": page, "pageSize": page_size},
        headers=_auth(bearer_token),
    )

async def history_process(
    self, bearer_token: str, session_id: str, original_task_id: str,
    *, page: int = 1, page_size: int = 50,
) -> list[AgentMessage]:
    if not original_task_id.strip():
        raise ValueError("original_task_id must not be empty")
    page, page_size = _history_pagination(page, page_size)
    return await self.api_client.request(
        "/agentkit/history/process",
        query={"sessionId": session_id, "originalTaskId": original_task_id,
               "page": page, "pageSize": page_size},
        headers=_auth(bearer_token),
    )

def _history_pagination(page: int, page_size: int) -> tuple[int, int]:
    if isinstance(page, bool) or not isinstance(page, int) or page <= 0:
        raise ValueError("page must be a positive integer")
    if (isinstance(page_size, bool) or not isinstance(page_size, int)
            or not 1 <= page_size <= 200):
        raise ValueError("page_size must be an integer between 1 and 200")
    return page, page_size
```

Add low-level aliases `historySummary` and `historyProcess`.

- [ ] **Step 4: Add facade methods and camel-keyword wrappers**

Import `AgentMessage` and `HistoryTurnSummary` into `agentos_sdk/sdk.py`. Replace facade `history()` and add snake methods:

```python
async def history(
    self, *, session_id: str, page: int | None = None,
    page_size: int | None = None,
) -> list[AgentMessage]:
    return await self._sdk._with_app_auth_retry(
        lambda token: self._sdk.agentKit.history(
            token, session_id, page=page, page_size=page_size
        )
    )

async def history_summary(
    self, *, session_id: str, page: int = 1, page_size: int = 30,
) -> list[HistoryTurnSummary]:
    return await self._sdk._with_app_auth_retry(
        lambda token: self._sdk.agentKit.history_summary(
            token, session_id, page=page, page_size=page_size
        )
    )

async def history_process(
    self, *, session_id: str, original_task_id: str,
    page: int = 1, page_size: int = 50,
) -> list[AgentMessage]:
    return await self._sdk._with_app_auth_retry(
        lambda token: self._sdk.agentKit.history_process(
            token, session_id, original_task_id, page=page, page_size=page_size
        )
    )
```

Add explicit camel-keyword wrappers:

```python
async def historySummary(
    self, *, sessionId: str, page: int = 1, pageSize: int = 30,
) -> list[HistoryTurnSummary]:
    return await self.history_summary(
        session_id=sessionId, page=page, page_size=pageSize
    )

async def historyProcess(
    self, *, sessionId: str, originalTaskId: str,
    page: int = 1, pageSize: int = 50,
) -> list[AgentMessage]:
    return await self.history_process(
        session_id=sessionId, original_task_id=originalTaskId,
        page=page, page_size=pageSize,
    )
```

- [ ] **Step 5: Add auth-refresh coverage, verify, and commit**

Add this auth-retry test:

```python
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
        if (request.url.path == "/agentkit/history/summary"
                and request.headers["authorization"] == "Bearer token-1"):
            return httpx.Response(401, json={"error": "unauthorized"})
        return httpx.Response(200, json=[])

    async with AgentOSSDK(
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler))
    ) as sdk:
        await sdk.agentos.register_bundle({"bundleId": "com.demo.app"})
        await sdk.agentkit.history_summary(session_id="root")
        await sdk.agentkit.history_process(
            session_id="root", original_task_id="task-1"
        )

    assert tokens == ["Bearer token-1", "Bearer token-2", "Bearer token-2"]
    assert register_count == 2
```

Run: `.venv/bin/python -m pytest tests/test_agentkit.py tests/test_sdk_facade.py -q`

Expected: PASS.

```bash
git add agentos_sdk/clients/agentkit.py agentos_sdk/sdk.py tests/test_agentkit.py
git commit -m "feat: add AgentKit summary and process history"
```

### Task 5: Child-session routing

**Files:**
- Modify: `tests/test_agentkit.py`
- Modify: `agentos_sdk/sdk.py:310-325,365-398`

- [ ] **Step 1: Add a failing child-session routing test**

Append this test, using the existing `AgentMessageHandler`, `EventType`, and `ToolReturn` imports:

```python
@pytest.mark.asyncio
async def test_chat_routes_each_event_to_its_child_session_with_root_fallback():
    seen_messages, seen_chunks, seen_calls = [], [], []
    callback_sessions, stream_callback_sessions = [], []
    lines = [
        'event: message\ndata: {"sessionId":"child-message"}\n\n',
        'event: chunk\ndata: {"sessionId":"child-chunk"}\n\n',
        'event: message\ndata: {"sessionId":""}\n\n',
        'event: chunk\ndata: {}\n\n',
        'event: functionCall\ndata: {"sessionId":"child-call","functionCall":{"id":"c1","name":"tool"}}\n\n',
        'event: functionCall\ndata: {"sessionId":"child-stream","stream":true,"functionCall":{"id":"c2","name":"tool"}}\n\n',
        'event: functionCall\ndata: {"sessionId":"","functionCall":{"id":"c3","name":"tool"}}\n\n',
        'event: functionCall\ndata: {"stream":true,"functionCall":{"id":"c4","name":"tool"}}\n\n',
    ]

    async def http_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/appkit/register":
            return httpx.Response(200, json={"token": "token-1"})
        if request.url.path == "/agentkit/chat":
            return httpx.Response(200, content="".join(lines),
                                  headers={"content-type": "text/event-stream"})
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
            send({"event": EventType.DONE,
                  "toolReturn": ToolReturn(call["id"], {"ok": True}).to_json()})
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
```

- [ ] **Step 2: Verify RED**

Run: `.venv/bin/python -m pytest tests/test_agentkit.py::test_chat_routes_each_event_to_its_child_session_with_root_fallback -q`

Expected: message and chunk assertions show the root ID instead of child IDs.

- [ ] **Step 3: Centralize session selection**

Add to `agentos_sdk/sdk.py`:

```python
def _event_session_id(payload: Mapping[str, Any], root_session_id: str) -> str:
    candidate = payload.get("sessionId")
    return candidate if isinstance(candidate, str) and candidate else root_session_id
```

In `chat()`, pass `_event_session_id(data, session_id)` to message and chunk handlers. In `_handle_function_call`, use the same helper instead of `payload.get("sessionId") or default_session_id`.

- [ ] **Step 4: Verify GREEN and commit**

Run: `.venv/bin/python -m pytest tests/test_agentkit.py -q`

Expected: PASS.

```bash
git add agentos_sdk/sdk.py tests/test_agentkit.py
git commit -m "fix: route AgentKit events through child sessions"
```

### Task 6: Function-call lifecycle failures

**Files:**
- Modify: `tests/test_agentkit.py`
- Modify: `agentos_sdk/sdk.py:16,310-328,365-398`

- [ ] **Step 1: Add four failing lifecycle tests**

Add `FunctionCallLifecycleError` to the module imports and append this complete fixture/tests block:

```python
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
        send({"event": EventType.DONE,
              "toolReturn": ToolReturn(call["id"], {"ok": True}).to_json()})


async def run_lifecycle_case(payload, mode, callback_status=200):
    posts = []

    async def http_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/appkit/register":
            return httpx.Response(200, json={"token": "token-1"})
        if request.url.path == "/agentkit/chat":
            body = f"event: functionCall\ndata: {json.dumps(payload)}\n\n"
            return httpx.Response(200, content=body,
                                  headers={"content-type": "text/event-stream"})
        posts.append((request.url.path, request.url.params["sessionId"],
                      json.loads(request.content)))
        if callback_status >= 400:
            return httpx.Response(callback_status, json={"error": "callback unavailable"})
        return httpx.Response(200, json={"ok": True})

    app_handler = LifecycleHandler(mode)
    async with AgentOSSDK(
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(http_handler))
    ) as sdk:
        await sdk.agentos.register_bundle({"bundleId": "com.demo.app"})
        await sdk.agentkit.chat({"sessionId": "root"}, {"content": []}, app_handler)
    return app_handler, posts


@pytest.mark.asyncio
async def test_regular_handler_failure_posts_structured_error_and_stops():
    huge = "private-argument-" * 1000
    payload = {"sessionId": "child", "functionCall": {
        "id": "call-1", "name": "write_html", "arguments": {"content": huge}
    }}
    handler, posts = await run_lifecycle_case(payload, "handler_error")
    error = handler.errors[0]
    assert isinstance(error, FunctionCallLifecycleError)
    assert error.stage == "function_call_handler_failed"
    assert error.callback_mode == "callback"
    assert huge not in str(error)
    assert handler.done == 0
    assert posts == [("/agentkit/callback", "child", {
        "id": "call-1", "result": {
            "error": "FunctionCallHandlerError",
            "stage": "function_call_handler_failed",
            "message": "application handler failed",
        }
    })]


@pytest.mark.asyncio
async def test_stream_handler_failure_posts_one_terminal_error():
    payload = {"sessionId": "child", "stream": True,
               "functionCall": {"id": "call-2", "name": "stream_tool"}}
    handler, posts = await run_lifecycle_case(payload, "stream_handler_error")
    assert handler.errors[0].stage == "function_call_handler_failed"
    assert handler.errors[0].callback_mode == "streamCallback"
    assert posts == [("/agentkit/streamCallback", "child", {
        "event": "error", "toolReturn": {"id": "call-2", "result": {
            "error": "FunctionCallHandlerError",
            "stage": "function_call_handler_failed",
            "message": "stream application handler failed",
        }}
    })]


@pytest.mark.asyncio
async def test_callback_post_failure_has_callback_stage_context():
    payload = {"sessionId": "child",
               "functionCall": {"id": "call-3", "name": "tool"}}
    handler, posts = await run_lifecycle_case(payload, "success", 500)
    error = handler.errors[0]
    assert error.stage == "function_call_callback_failed"
    assert error.session_id == "child"
    assert error.call_id == "call-3"
    assert error.callback_mode == "callback"
    assert len(posts) == 1


@pytest.mark.asyncio
async def test_malformed_function_call_has_parse_stage_context():
    handler, posts = await run_lifecycle_case(
        {"sessionId": "child"}, "success"
    )
    assert handler.errors[0].stage == "function_call_parse_failed"
    assert handler.errors[0].session_id == "child"
    assert posts == []
```

- [ ] **Step 2: Verify RED**

Run: `.venv/bin/python -m pytest tests/test_agentkit.py -q`

Expected: errors are generic and handler failures do not post structured callback results.

- [ ] **Step 3: Move functionCall JSON parsing into its lifecycle boundary**

Import `FunctionCallLifecycleError`. In `chat()`, pass `event.data` directly to `_handle_function_call`. Make that method accept `payload_json: str` and begin with:

```python
session_id = default_session_id
try:
    raw_payload = json.loads(payload_json)
    if not isinstance(raw_payload, Mapping):
        raise TypeError("functionCall event payload must be an object")
    payload = raw_payload
    session_id = _event_session_id(payload, default_session_id)
    raw_call = payload.get("functionCall")
    if not isinstance(raw_call, Mapping):
        raise TypeError("functionCall event is missing a functionCall object")
    function_call = raw_call
except Exception as error:
    raise FunctionCallLifecycleError(
        "function_call_parse_failed",
        session_id=session_id,
        cause=error,
    ) from error
```

- [ ] **Step 4: Add lifecycle construction and structured error helpers**

Add methods on `AgentKitModule`:

```python
def _lifecycle_error(
    self, stage, session_id: str, function_call: Mapping[str, Any],
    cause: object, callback_mode=None,
) -> FunctionCallLifecycleError:
    call_id = function_call.get("id")
    function_name = function_call.get("name")
    return FunctionCallLifecycleError(
        stage,
        session_id=session_id,
        call_id=call_id if isinstance(call_id, str) else None,
        function_name=function_name if isinstance(function_name, str) else None,
        callback_mode=callback_mode,
        cause=cause,
    )

def _handler_error_result(self, error: FunctionCallLifecycleError) -> dict[str, Any]:
    return {
        "error": "FunctionCallHandlerError",
        "stage": error.stage,
        "message": str(error.cause),
    }
```

- [ ] **Step 5: Implement regular failure orchestration**

Use this regular branch after stream detection:

```python
try:
    tool_return = await _call_handler(
        handler, "on_function_call", "onFunctionCall", session_id, function_call
    )
except Exception as cause:
    handler_error = self._lifecycle_error(
        "function_call_handler_failed", session_id, function_call,
        cause, "callback",
    )
    error_return = ToolReturn(
        str(function_call.get("id", "")),
        self._handler_error_result(handler_error),
    )
    try:
        await self.callback(session_id=session_id, tool_return=error_return)
    except Exception as callback_error:
        raise self._lifecycle_error(
            "function_call_callback_failed", session_id, function_call,
            callback_error, "callback",
        ) from callback_error
    raise handler_error from cause

try:
    await self.callback(session_id=session_id, tool_return=tool_return)
except Exception as callback_error:
    raise self._lifecycle_error(
        "function_call_callback_failed", session_id, function_call,
        callback_error, "callback",
    ) from callback_error
```

- [ ] **Step 6: Implement streaming failure orchestration**

Use this queue contract:

```python
pending: list[Awaitable[dict[str, Any]]] = []
terminal_scheduled = False

def on_tool_return(event_tool_return: dict[str, Any]) -> None:
    nonlocal terminal_scheduled
    if event_tool_return.get("event") in {EventType.DONE, EventType.ERROR}:
        terminal_scheduled = True
    pending.append(self.stream_callback(
        session_id=session_id,
        event_tool_return=event_tool_return,
    ))
```

Complete the streaming branch with:

```python
handler_error = None
try:
    await _call_handler(
        handler, "on_stream_function_call", "onStreamFunctionCall",
        session_id, function_call, on_tool_return,
    )
except Exception as cause:
    handler_error = self._lifecycle_error(
        "function_call_handler_failed", session_id, function_call,
        cause, "streamCallback",
    )
    if not terminal_scheduled:
        on_tool_return({
            "event": EventType.ERROR,
            "toolReturn": ToolReturn(
                str(function_call.get("id", "")),
                self._handler_error_result(handler_error),
            ).to_json(),
        })

results = await asyncio.gather(*pending, return_exceptions=True)
callback_error = next(
    (result for result in results if isinstance(result, BaseException)), None
)
if callback_error is not None:
    raise self._lifecycle_error(
        "function_call_callback_failed", session_id, function_call,
        callback_error, "streamCallback",
    ) from callback_error
if handler_error is not None:
    raise handler_error from handler_error.cause
return
```

- [ ] **Step 7: Guarantee closure and final callback semantics**

Restructure `chat()` with this control flow, retaining its existing message/chunk dispatch bodies:

```python
stream = None
try:
    stream = await self._sdk._with_app_auth_retry(
        lambda token: _identity(self._sdk.agentKit.chat(token, session_id, user_task))
    )
    async for event in stream:
        if event.event == "functionCall":
            await self._handle_function_call(session_id, event.data, handler)
        else:
            data = json.loads(event.data)
            if event.event == "message":
                await _call_handler(
                    handler, "on_message", "onMessage",
                    _event_session_id(data, session_id), data,
                )
            elif event.event == "chunk":
                await _call_handler(
                    handler, "on_chunk", "onChunk",
                    _event_session_id(data, session_id), data,
                )
    await _call_handler(handler, "on_done", "onDone")
except Exception as error:
    try:
        await _call_handler(handler, "on_error", "onError", error)
    except Exception:
        pass
finally:
    close = getattr(stream, "aclose", None)
    if close is not None:
        await close()
```

Keep `chat()` awaitable until this block finishes.

- [ ] **Step 8: Add a large-payload regression and verify GREEN**

Append this regression (add `random` is unnecessary; deterministic chunk sizes are used):

```python
@pytest.mark.asyncio
async def test_large_function_call_survives_irregular_sse_chunks():
    content = ("<section>中文🙂\\n</section>" * 20000)[:300000]
    payload = {"sessionId": "child", "functionCall": {
        "id": "large-1", "name": "write_html", "arguments": {"content": content}
    }}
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
                yield raw[offset:offset + size]
                offset += size
                index += 1

    async def http_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/appkit/register":
            return httpx.Response(200, json={"token": "token-1"})
        if request.url.path == "/agentkit/chat":
            return httpx.Response(200, stream=IrregularStream(),
                                  headers={"content-type": "text/event-stream"})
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
```

Run: `.venv/bin/python -m pytest tests/test_transport.py tests/test_agentkit.py -q`

Expected: PASS.

- [ ] **Step 9: Commit**

```bash
git add agentos_sdk/sdk.py tests/test_agentkit.py
git commit -m "fix: harden AgentKit function call lifecycle"
```

### Task 7: ToolKit server metadata typing

**Files:**
- Modify: `tests/test_toolkit.py:1-46`
- Modify: `agentos_sdk/clients/toolkit.py:4-18`
- Modify: `agentos_sdk/sdk.py:440-445`

- [ ] **Step 1: Add a failing annotation/passthrough test**

Append to `tests/test_toolkit.py`:

```python
from typing import get_type_hints
from agentos_sdk.protocol import ToolDto


@pytest.mark.asyncio
async def test_list_tool_preserves_server_metadata_and_has_public_type():
    payload = [{
        "id": "tool-1", "alias": "web", "host": "127.0.0.1", "port": 9001,
        "status": "running", "serverId": "server-1",
        "server": {"repo": "native", "name": "websearch", "tag": "1.2.0"},
        "futureField": True,
    }]

    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=payload)

    toolkit = ToolKitClient(
        ApiClient(http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    )
    result = await toolkit.list_tool()
    assert result == payload
    assert get_type_hints(ToolKitClient.list_tool)["return"] == list[ToolDto]
```

- [ ] **Step 2: Verify RED**

Run: `.venv/bin/python -m pytest tests/test_toolkit.py -q`

Expected: passthrough passes but the annotation assertion fails.

- [ ] **Step 3: Apply type annotations without filtering fields**

Import `ToolDto` in `agentos_sdk/clients/toolkit.py`; change `ToolKitClient.list_tool()` and `ToolKitModule.list_tool()` return annotations to `list[ToolDto]`. Do not transform response dictionaries.

- [ ] **Step 4: Verify GREEN and commit**

Run: `.venv/bin/python -m pytest tests/test_toolkit.py -q`

Expected: PASS.

```bash
git add agentos_sdk/clients/toolkit.py agentos_sdk/sdk.py tests/test_toolkit.py
git commit -m "feat: type ToolKit server metadata"
```

### Task 8: Documentation, version, and final verification

**Files:**
- Modify: `README.md`
- Modify: `README-zh_CN.md`
- Modify: `CHANGELOG.md`
- Modify: `pyproject.toml:10`

- [ ] **Step 1: Update English documentation**

Add an OpenTool declaration and registration status example; replace `on_call_app` with `on_app_event`; show `history_summary` and `history_process`; document lifecycle error stages, ToolKit server metadata, declaration-preserving token refresh, and the breaking callback rename.

Use this history example:

```python
summaries = await sdk.agentkit.history_summary(session_id=session["sessionId"])
messages = await sdk.agentkit.history_process(
    session_id=session["sessionId"],
    original_task_id=summaries[0]["originalTaskId"],
)
```

- [ ] **Step 2: Mirror the content in Chinese**

Update `README-zh_CN.md` with the same identifiers, payloads, defaults, validation limits, event semantics, and migration warning.

- [ ] **Step 3: Add changelog and bump metadata**

Prepend:

```markdown
## 0.2.0 - 2026-07-17

- Added OpenTool server declarations, registration statuses, and AppKit provisioning/availability events.
- Added paginated AgentKit history, summary history, and process history APIs.
- Added child-session routing and structured function-call lifecycle errors.
- Added ToolKit server metadata types and hardened SSE parsing.
- **Breaking:** Replaced `AgentOSEventHandler.on_call_app` / `onCallApp` with `on_app_event` / `onAppEvent`.
```

Set `project.version = "0.2.0"` in `pyproject.toml`.

- [ ] **Step 4: Run complete verification**

```bash
.venv/bin/python -m pytest -q
.venv/bin/ruff check .
.venv/bin/python -m compileall -q agentos_sdk
```

Expected: every command exits 0 with no warnings or errors.

- [ ] **Step 5: Inspect scope**

```bash
git status --short
git diff --check
```

Expected: only planned files are changed; unrelated untracked `.idea/` and `.fenn/` paths remain untouched; no caches or build output are staged.

- [ ] **Step 6: Commit release documentation**

```bash
git add README.md README-zh_CN.md CHANGELOG.md pyproject.toml
git commit -m "docs: prepare Python SDK 0.2.0"
```

- [ ] **Step 7: Re-run verification after the commit**

```bash
.venv/bin/python -m pytest -q
.venv/bin/ruff check .
.venv/bin/python -m compileall -q agentos_sdk
git status --short
```

Expected: all commands exit 0; unrelated untracked `.idea/` and `.fenn/` paths remain untouched in status.
