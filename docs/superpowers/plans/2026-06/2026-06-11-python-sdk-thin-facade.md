# AgentOS Python SDK Thin Facade Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build an async Python SDK that provides TS SDK equivalent AgentOS public capability coverage through thin endpoint clients and a small compatibility facade.

**Architecture:** Use `httpx.AsyncClient` for HTTP and streaming transport, TypedDict protocol definitions for editor-visible contracts, thin per-kit endpoint clients, and `AgentOSSDK` modules for token handling and high-level callback dispatch. Keep server business logic out of the SDK; only preserve compatibility behaviors already present in the TS SDK.

**Tech Stack:** Python 3.10+, `httpx`, `pytest`, `pytest-asyncio`, `ruff`, `mypy` optional for type checking.

---

## File Structure

- Create: `pyproject.toml` for package metadata, dependencies, and test tooling.
- Create: `agentos_sdk/__init__.py` for public exports.
- Create: `agentos_sdk/transport.py` for `ApiClient`, `ApiError`, `SseEvent`, and SSE parsing.
- Create: `agentos_sdk/protocol.py` for TypedDicts, Literals, constants, and small compatibility wrappers.
- Create: `agentos_sdk/normalizers.py` for compatibility request/response transformations.
- Create: `agentos_sdk/handlers.py` for `AgentOSEventHandler`, `AgentMessageHandler`, and `ToolReturn`.
- Create: `agentos_sdk/clients/systemkit.py` for root system endpoints.
- Create: `agentos_sdk/clients/appkit.py` for bundle registration and AppKit subscribe SSE.
- Create: `agentos_sdk/clients/agentkit.py` for AgentKit endpoints and chat SSE.
- Create: `agentos_sdk/clients/cronkit.py` for CronKit task and run endpoints.
- Create: `agentos_sdk/clients/modelkit.py` for ModelKit list/chat/embedding/asr/tts clients.
- Create: `agentos_sdk/clients/toolkit.py` for ToolKit list/load/events endpoints.
- Create: `agentos_sdk/clients/__init__.py` for client exports.
- Create: `agentos_sdk/sdk.py` for the unified `AgentOSSDK` facade and module classes.
- Create: `tests/test_transport.py` for transport and SSE parser tests.
- Create: `tests/test_normalizers.py` for compatibility transformation tests.
- Create: `tests/test_sdk_facade.py` for end-to-end facade flow and token retry tests.
- Create: `tests/test_agentkit.py` for AgentKit chat callback behavior.
- Create: `tests/test_modelkit.py` for ModelKit chat stream, ASR, TTS, and model normalization.
- Create: `tests/test_cronkit.py` for CronKit endpoint/default behavior.
- Create: `tests/test_toolkit.py` for ToolKit load and event streaming behavior.
- Modify: `README.md` with install and usage examples.

## Task 1: Package Scaffold

**Files:**
- Create: `pyproject.toml`
- Create: `agentos_sdk/__init__.py`
- Create: `agentos_sdk/clients/__init__.py`
- Test: none

- [ ] **Step 1: Create package metadata**

Write `pyproject.toml`:

```toml
[build-system]
requires = ["hatchling>=1.25"]
build-backend = "hatchling.build"

[project]
name = "agentos-sdk"
version = "0.1.0"
description = "Async Python SDK for AgentOS APIs."
readme = "README.md"
requires-python = ">=3.10"
license = { text = "MIT" }
dependencies = [
  "httpx>=0.27,<1",
]

[project.optional-dependencies]
dev = [
  "pytest>=8,<9",
  "pytest-asyncio>=0.23,<1",
  "ruff>=0.5,<1",
]

[tool.pytest.ini_options]
asyncio_mode = "auto"
testpaths = ["tests"]

[tool.ruff]
line-length = 100
target-version = "py310"
```

- [ ] **Step 2: Create package marker**

Write `agentos_sdk/__init__.py`:

```python
__all__: list[str] = []
```

- [ ] **Step 3: Create client package marker**

Write `agentos_sdk/clients/__init__.py`:

```python
__all__: list[str] = []
```

- [ ] **Step 4: Run import smoke test**

Run:

```bash
python -m compileall agentos_sdk
```

Expected: command exits `0`.

- [ ] **Step 5: Commit**

```bash
git add pyproject.toml agentos_sdk
git commit -m "chore: scaffold python sdk package"
```

## Task 2: Transport and SSE Parser

**Files:**
- Create: `agentos_sdk/transport.py`
- Create: `tests/test_transport.py`

- [ ] **Step 1: Write failing transport tests**

Write `tests/test_transport.py`:

```python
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
```

- [ ] **Step 2: Run tests to verify failure**

Run:

```bash
pytest tests/test_transport.py -q
```

Expected: FAIL because `agentos_sdk.transport` does not exist.

- [ ] **Step 3: Implement transport**

Write `agentos_sdk/transport.py`:

```python
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, AsyncIterator, Iterable, Mapping
from urllib.parse import urljoin

import httpx


@dataclass(frozen=True)
class SseEvent:
    event: str
    data: str


class ApiError(Exception):
    def __init__(self, message: str, status: int, data: Any) -> None:
        super().__init__(message)
        self.status = status
        self.data = data


class ApiClient:
    def __init__(
        self,
        base_url: str | None = None,
        connect_timeout: float = 5.0,
        receive_timeout: float = 10.0,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.base_url = base_url or "http://localhost:8888"
        self.connect_timeout = connect_timeout
        self.receive_timeout = receive_timeout
        timeout = httpx.Timeout(receive_timeout, connect=connect_timeout)
        self._client = http_client or httpx.AsyncClient(timeout=timeout)
        self._owns_client = http_client is None

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def request(
        self,
        path: str,
        *,
        method: str | None = None,
        query: Mapping[str, Any] | None = None,
        data: Any = None,
        headers: Mapping[str, str] | None = None,
    ) -> Any:
        response = await self._client.request(
            method or ("GET" if data is None else "POST"),
            self.build_url(path),
            params=_clean_query(query),
            json=data if data is not None else None,
            headers=dict(headers or {}),
        )
        return await self._parse_response(response)

    async def request_stream(
        self,
        path: str,
        *,
        method: str | None = None,
        query: Mapping[str, Any] | None = None,
        data: Any = None,
        headers: Mapping[str, str] | None = None,
    ) -> httpx.Response:
        request = self._client.build_request(
            method or ("GET" if data is None else "POST"),
            self.build_url(path),
            params=_clean_query(query),
            json=data if data is not None else None,
            headers=dict(headers or {}),
        )
        response = await self._client.send(request, stream=True)
        if response.is_error:
            body = await _read_body(response)
            await response.aclose()
            raise ApiError(f"Request failed with status {response.status_code}", response.status_code, body)
        return response

    async def request_bytes(
        self,
        path: str,
        *,
        method: str = "GET",
        data: Any = None,
        headers: Mapping[str, str] | None = None,
    ) -> bytes:
        response = await self._client.request(
            method,
            self.build_url(path),
            json=data if data is not None else None,
            headers=dict(headers or {}),
        )
        if response.is_error:
            raise ApiError(
                f"Request failed with status {response.status_code}",
                response.status_code,
                _decode_body(response),
            )
        return response.content

    async def request_multipart(
        self,
        path: str,
        *,
        data: Mapping[str, Any],
        files: Mapping[str, Any],
    ) -> Any:
        response = await self._client.post(self.build_url(path), data=data, files=files)
        if response.is_error:
            raise ApiError(
                f"Request failed with status {response.status_code}",
                response.status_code,
                _decode_body(response),
            )
        return _decode_body(response)

    def build_url(self, path: str) -> str:
        normalized_base = self.base_url if self.base_url.endswith("/") else f"{self.base_url}/"
        normalized_path = path[1:] if path.startswith("/") else path
        return urljoin(normalized_base, normalized_path)

    async def _parse_response(self, response: httpx.Response) -> Any:
        body = _decode_body(response)
        if response.is_error:
            raise ApiError(f"Request failed with status {response.status_code}", response.status_code, body)
        return body


async def iter_sse(response: httpx.Response) -> AsyncIterator[SseEvent]:
    buffer: list[str] = []
    async for line in response.aiter_lines():
        buffer.append(line)
        if line == "":
            for event in parse_sse_lines(buffer):
                yield event
            buffer.clear()
    if buffer:
        for event in parse_sse_lines(buffer):
            yield event
    await response.aclose()


def parse_sse_lines(lines: Iterable[str]) -> Iterable[SseEvent]:
    current_event = ""
    current_data: list[str] = []
    for raw_line in lines:
        line = raw_line[:-1] if raw_line.endswith("\r") else raw_line
        if line.startswith("event:"):
            current_event = line[6:].strip()
        elif line.startswith("data:"):
            current_data.append(line[5:].strip())
        elif line == "" and current_data:
            yield SseEvent(event=current_event or "message", data="\n".join(current_data))
            current_event = ""
            current_data = []
    if current_data:
        yield SseEvent(event=current_event or "message", data="\n".join(current_data))


async def _read_body(response: httpx.Response) -> Any:
    content = await response.aread()
    if not content:
        return None
    text = content.decode(errors="replace")
    try:
        return response.json()
    except ValueError:
        return text


def _decode_body(response: httpx.Response) -> Any:
    if not response.content:
        return None
    try:
        return response.json()
    except ValueError:
        return response.text


def _clean_query(query: Mapping[str, Any] | None) -> dict[str, str]:
    if not query:
        return {}
    return {
        key: value.isoformat() if hasattr(value, "isoformat") else str(value)
        for key, value in query.items()
        if value is not None and value != ""
    }
```

- [ ] **Step 4: Run tests**

Run:

```bash
pytest tests/test_transport.py -q
```

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add agentos_sdk/transport.py tests/test_transport.py
git commit -m "feat: add async transport and sse parser"
```

## Task 3: Protocol Types and Normalizers

**Files:**
- Create: `agentos_sdk/protocol.py`
- Create: `agentos_sdk/normalizers.py`
- Create: `tests/test_normalizers.py`

- [ ] **Step 1: Write failing normalizer tests**

Write `tests/test_normalizers.py`:

```python
from agentos_sdk.normalizers import (
    cron_create_defaults,
    normalize_agent_event_name,
    normalize_capability,
    normalize_llm_config,
    normalize_model_info,
    normalize_user_task,
    serialize_chat_request,
)


def test_llm_config_defaults_and_legacy_aliases():
    config = normalize_llm_config(
        {"temperature": 0.5, "supportsToolCalling": False, "supportsDeepThinking": False}
    )

    assert config["temperature"] == 0.5
    assert config["maxTokens"] == 4096
    assert config["topP"] == 1
    assert config["supportsToolCall"] is False
    assert config["supportsReasoning"] is False
    assert "supportsToolCalling" not in config
    assert "supportsDeepThinking" not in config


def test_capability_and_user_task_defaults():
    capability = normalize_capability({"systemPrompt": "hello", "llmConfig": {"modelId": "qwen"}})
    task = normalize_user_task({"content": [], "llmConfig": {"temperature": 0.1}})

    assert capability["timeoutSeconds"] == 3600
    assert capability["taskPipelineStrategy"] == "parallel"
    assert capability["llmConfig"]["maxTokens"] == 4096
    assert task["llmConfig"]["supportsToolCall"] is True


def test_cron_and_chat_request_serialization():
    cron = cron_create_defaults(
        {
            "name": "daily",
            "schedule": "0 0 * * *",
            "spec": {"systemPrompt": "x", "content": []},
        }
    )
    chat = serialize_chat_request(
        {
            "model": "gpt",
            "messages": [],
            "maxTokens": 128,
            "toolChoice": "auto",
            "reasoningEffort": "medium",
            "enableThinking": True,
        }
    )

    assert cron["concurrency"] == "skipIfRunning"
    assert cron["enabled"] is True
    assert cron["spec"]["timeoutSeconds"] == 3600
    assert chat["max_tokens"] == 128
    assert chat["tool_choice"] == "auto"
    assert chat["reasoning_effort"] == "medium"
    assert chat["enable_thinking"] is True
    assert "maxTokens" not in chat


def test_event_and_model_info_normalization():
    assert normalize_agent_event_name("agentmessage") == "message"
    assert normalize_agent_event_name("agentmessagechunk") == "chunk"
    model = normalize_model_info({"id": "m1", "name": "M1", "alias": "m1", "task": "embedding"})

    assert model["task"] == "embedding"
    assert model["input"] == ["text"]
    assert model["capabilities"]["stream"] is True
```

- [ ] **Step 2: Run tests to verify failure**

Run:

```bash
pytest tests/test_normalizers.py -q
```

Expected: FAIL because `agentos_sdk.normalizers` does not exist.

- [ ] **Step 3: Implement protocol types**

Write `agentos_sdk/protocol.py`:

```python
from __future__ import annotations

from typing import Any, Literal, NotRequired, TypedDict

JsonMap = dict[str, Any]
ContentType = Literal["text", "imageUrl"]
ModelTask = Literal["chat", "embedding", "asr", "tts"]
Modality = Literal["text", "image", "audio", "video"]


class Content(TypedDict):
    type: str
    message: str


class AppBundle(TypedDict):
    bundleId: str
    appGroupId: NotRequired[str]


class AccessToken(TypedDict):
    token: str
    bundleId: NotRequired[str]
    appGroupId: NotRequired[str]


class Session(TypedDict):
    sessionId: str


class ToolReturn(TypedDict):
    id: str
    result: Any


class EventToolReturn(TypedDict):
    event: str
    toolReturn: ToolReturn


class OpenToolDefinition:
    def __init__(self, raw: JsonMap) -> None:
        self.raw = raw
        info = raw.get("info")
        self.info = info if isinstance(info, dict) else {}

    def to_json(self) -> JsonMap:
        return dict(self.raw)

    def toJson(self) -> JsonMap:
        return self.to_json()
```

- [ ] **Step 4: Implement normalizers**

Write `agentos_sdk/normalizers.py`:

```python
from __future__ import annotations

from typing import Any, Mapping


CHAT_FIELD_ALIASES = {
    "toolChoice": "tool_choice",
    "maxTokens": "max_tokens",
    "topP": "top_p",
    "presencePenalty": "presence_penalty",
    "frequencyPenalty": "frequency_penalty",
    "logitBias": "logit_bias",
    "responseFormat": "response_format",
    "streamOptions": "stream_options",
    "topLogprobs": "top_logprobs",
    "reasoningEffort": "reasoning_effort",
    "enableThinking": "enable_thinking",
}


def normalize_llm_config(config: Mapping[str, Any] | None) -> dict[str, Any] | None:
    if not config:
        return None
    return {
        "modelId": config.get("modelId"),
        "baseUrl": config.get("baseUrl"),
        "apiKey": config.get("apiKey"),
        "model": config.get("model"),
        "temperature": config.get("temperature", 0),
        "maxTokens": config.get("maxTokens", 4096),
        "contextWindowSize": config.get("contextWindowSize"),
        "topP": config.get("topP", 1),
        "supportsToolCall": config.get(
            "supportsToolCall", config.get("supportsToolCalling", True)
        ),
        "supportsReasoning": config.get(
            "supportsReasoning", config.get("supportsDeepThinking", True)
        ),
    }


def normalize_simple_capability(capability: Mapping[str, Any]) -> dict[str, Any]:
    result = dict(capability)
    result["llmConfig"] = normalize_llm_config(capability.get("llmConfig"))
    if result["llmConfig"] is None:
        result.pop("llmConfig")
    return result


def normalize_capability(capability: Mapping[str, Any]) -> dict[str, Any]:
    result = normalize_simple_capability(capability)
    result["timeoutSeconds"] = capability.get("timeoutSeconds", 3600)
    result["taskPipelineStrategy"] = capability.get("taskPipelineStrategy", "parallel")
    if "reflectPromptList" in capability and capability["reflectPromptList"] is not None:
        result["reflectPromptList"] = [
            {**item, "llmConfig": normalize_llm_config(item.get("llmConfig"))}
            for item in capability["reflectPromptList"]
        ]
    if "llmConfigList" in capability and capability["llmConfigList"] is not None:
        result["llmConfigList"] = [
            normalize_llm_config(item) for item in capability["llmConfigList"]
        ]
    return result


def normalize_user_task(user_task: Mapping[str, Any]) -> dict[str, Any]:
    result = dict(user_task)
    result["llmConfig"] = normalize_llm_config(user_task.get("llmConfig"))
    if result["llmConfig"] is None:
        result.pop("llmConfig")
    return result


def cron_create_defaults(request: Mapping[str, Any]) -> dict[str, Any]:
    spec = dict(request.get("spec", {}))
    spec["timeoutSeconds"] = spec.get("timeoutSeconds", 3600)
    return {
        "concurrency": "skipIfRunning",
        "enabled": True,
        **dict(request),
        "spec": spec,
    }


def serialize_chat_request(request: Mapping[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in request.items():
        result[CHAT_FIELD_ALIASES.get(key, key)] = value
    return result


def normalize_agent_event_name(event_type: str) -> str:
    if event_type == "agentmessage":
        return "message"
    if event_type == "agentmessagechunk":
        return "chunk"
    return event_type


def normalize_model_info(item: Mapping[str, Any]) -> dict[str, Any]:
    task = str(item.get("task", item.get("type", ""))).lower()
    if task not in {"chat", "embedding", "asr", "tts"}:
        task = "chat"
    raw_caps = item.get("capabilities") if isinstance(item.get("capabilities"), dict) else {}
    return {
        "id": str(item.get("id", "")),
        "name": str(item.get("name", "")),
        "alias": str(item.get("alias", "")),
        "description": item.get("description"),
        "task": task,
        "contextWindowSize": item.get("contextWindowSize"),
        "input": _modalities(item.get("input")),
        "output": _modalities(item.get("output")),
        "capabilities": {
            "vision": bool(raw_caps.get("vision")),
            "tool_call": bool(raw_caps.get("tool_call")),
            "stream": bool(raw_caps.get("stream", True)),
        },
        "isRemote": bool(item.get("isRemote", False)),
        "isCustom": bool(item.get("isCustom", False)),
    }


def _modalities(value: Any) -> list[str]:
    if not isinstance(value, list) or not value:
        return ["text"]
    result = [str(item).lower() for item in value if str(item).lower() in {"text", "image", "audio", "video"}]
    return result or ["text"]
```

- [ ] **Step 5: Run tests**

Run:

```bash
pytest tests/test_normalizers.py -q
```

Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add agentos_sdk/protocol.py agentos_sdk/normalizers.py tests/test_normalizers.py
git commit -m "feat: add protocol types and compatibility normalizers"
```

## Task 4: Thin Endpoint Clients

**Files:**
- Create: `agentos_sdk/clients/systemkit.py`
- Create: `agentos_sdk/clients/appkit.py`
- Create: `agentos_sdk/clients/agentkit.py`
- Create: `agentos_sdk/clients/cronkit.py`
- Create: `agentos_sdk/clients/modelkit.py`
- Create: `agentos_sdk/clients/toolkit.py`
- Create: `tests/test_cronkit.py`
- Create: `tests/test_modelkit.py`
- Create: `tests/test_toolkit.py`

- [ ] **Step 1: Write failing CronKit client tests**

Write `tests/test_cronkit.py`:

```python
import json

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

    client = CronKitClient(ApiClient(http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler))))

    task = await client.create_task(
        "token-1",
        {"name": "daily", "schedule": "0 0 * * *", "spec": {"systemPrompt": "x", "content": []}},
    )

    assert task["cronId"] == "cron-1"
    assert captured["auth"] == "Bearer token-1"
    assert captured["body"]["enabled"] is True
    assert captured["body"]["concurrency"] == "skipIfRunning"
    assert captured["body"]["spec"]["timeoutSeconds"] == 3600
```

- [ ] **Step 2: Write failing ModelKit client tests**

Write `tests/test_modelkit.py`:

```python
import json

import httpx
import pytest

from agentos_sdk.clients.modelkit import ModelKitClient
from agentos_sdk.transport import ApiClient


@pytest.mark.asyncio
async def test_chat_create_serializes_openai_style_fields():
    captured = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(request.content.decode())
        return httpx.Response(200, json={"id": "chatcmpl-1", "choices": []})

    modelkit = ModelKitClient(ApiClient(http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler))))

    await modelkit.chat.create({"model": "gpt", "messages": [], "maxTokens": 128, "toolChoice": "auto"})

    assert captured["body"]["max_tokens"] == 128
    assert captured["body"]["tool_choice"] == "auto"


@pytest.mark.asyncio
async def test_chat_stream_yields_until_done():
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            content=(
                'data: {"id":"chunk-1","choices":[]}\n\n'
                'data: {"id":"chunk-2","choices":[]}\n\n'
                "data: [DONE]\n\n"
            ),
            headers={"content-type": "text/event-stream"},
        )

    modelkit = ModelKitClient(ApiClient(http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler))))
    chunks = [chunk async for chunk in modelkit.chat.create_stream({"model": "gpt", "messages": []})]

    assert [chunk["id"] for chunk in chunks] == ["chunk-1", "chunk-2"]
```

- [ ] **Step 3: Write failing ToolKit client tests**

Write `tests/test_toolkit.py`:

```python
import httpx
import pytest

from agentos_sdk.clients.toolkit import ToolKitClient
from agentos_sdk.transport import ApiClient


@pytest.mark.asyncio
async def test_load_tool_returns_definition_wrapper():
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"opentool": "1.0.0", "info": {"title": "demo"}})

    toolkit = ToolKitClient(ApiClient(http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler))))

    tool = await toolkit.load_tool("tool-1")

    assert tool.info["title"] == "demo"
    assert tool.to_json()["opentool"] == "1.0.0"


@pytest.mark.asyncio
async def test_tool_events_skip_ready_and_send_daemon_key():
    captured = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        captured["key"] = request.headers["x-tool-api-key"]
        return httpx.Response(
            200,
            content='event: ready\ndata: {}\n\nevent: updated\ndata: {"type":"updated","tool":{"id":"tool-1"}}\n\n',
            headers={"content-type": "text/event-stream"},
        )

    toolkit = ToolKitClient(ApiClient(http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler))))
    events = [event async for event in toolkit.subscribe_tool_events("daemon-key")]

    assert captured["key"] == "daemon-key"
    assert events == [{"type": "updated", "tool": {"id": "tool-1"}}]
```

- [ ] **Step 4: Run tests to verify failure**

Run:

```bash
pytest tests/test_cronkit.py tests/test_modelkit.py tests/test_toolkit.py -q
```

Expected: FAIL because endpoint clients do not exist.

- [ ] **Step 5: Implement SystemKit and AppKit clients**

Write `agentos_sdk/clients/systemkit.py`:

```python
from __future__ import annotations

from typing import Any

from agentos_sdk.transport import ApiClient


class SystemKitClient:
    def __init__(self, api_client: ApiClient | None = None) -> None:
        self.api_client = api_client or ApiClient()

    async def get_version(self) -> dict[str, Any]:
        return await self.api_client.request("/version")

    async def get_root(self) -> dict[str, Any]:
        return await self.api_client.request("/")

    async def get_ready(self) -> dict[str, Any]:
        return await self.api_client.request("/ready")
```

Write `agentos_sdk/clients/appkit.py`:

```python
from __future__ import annotations

from typing import Any, AsyncIterator, Mapping

from agentos_sdk.transport import ApiClient, SseEvent, iter_sse


class AppKitClient:
    def __init__(self, api_client: ApiClient | None = None) -> None:
        self.api_client = api_client or ApiClient()

    async def register_bundle(self, bundle: Mapping[str, Any]) -> dict[str, Any]:
        return await self.api_client.request("/appkit/register", method="POST", data=dict(bundle))

    async def subscribe(self, bearer_token: str) -> AsyncIterator[SseEvent]:
        response = await self.api_client.request_stream(
            "/appkit/subscribe",
            headers={"authorization": f"Bearer {bearer_token}"},
        )
        async for event in iter_sse(response):
            yield event
```

- [ ] **Step 6: Implement AgentKit client**

Write `agentos_sdk/clients/agentkit.py`:

```python
from __future__ import annotations

from typing import Any, AsyncIterator, Mapping

from agentos_sdk.normalizers import normalize_agent_event_name, normalize_capability, normalize_simple_capability, normalize_user_task
from agentos_sdk.transport import ApiClient, SseEvent, iter_sse


class AgentKitClient:
    def __init__(self, api_client: ApiClient | None = None) -> None:
        self.api_client = api_client or ApiClient()

    async def get_version(self, bearer_token: str) -> dict[str, Any]:
        return await self.api_client.request("/agentkit/version", headers=_auth(bearer_token))

    async def get_agent(self, bearer_token: str, agent_id: str) -> dict[str, Any]:
        return await self.api_client.request("/agentkit/agent", query={"agentId": agent_id}, headers=_auth(bearer_token))

    async def create_agent(self, bearer_token: str, agent: Mapping[str, Any]) -> dict[str, Any]:
        return await self.api_client.request("/agentkit/agent/create", method="POST", headers=_auth(bearer_token), data=dict(agent))

    async def update_agent(self, bearer_token: str, agent_id: str, agent: Mapping[str, Any]) -> dict[str, Any]:
        return await self.api_client.request("/agentkit/agent/update", method="POST", query={"agentId": agent_id}, headers=_auth(bearer_token), data=dict(agent))

    async def delete_agent(self, bearer_token: str, agent_id: str) -> dict[str, Any]:
        return await self.api_client.request("/agentkit/agent/delete", query={"agentId": agent_id}, headers=_auth(bearer_token))

    async def init_session(self, bearer_token: str, *, agent_id: str | None = None, capability: Mapping[str, Any] | None = None) -> dict[str, Any]:
        return await self.api_client.request(
            "/agentkit/initSession",
            method="POST",
            query={"agentId": agent_id} if agent_id else None,
            headers=_auth(bearer_token),
            data=normalize_capability(capability) if capability else None,
        )

    async def init_simple(self, bearer_token: str, simple_capability: Mapping[str, Any]) -> dict[str, Any]:
        return await self.api_client.request("/agentkit/initSimple", method="POST", headers=_auth(bearer_token), data=normalize_simple_capability(simple_capability))

    async def chat(self, bearer_token: str, session_id: str, user_task: Mapping[str, Any]) -> AsyncIterator[SseEvent]:
        response = await self.api_client.request_stream(
            "/agentkit/chat",
            method="POST",
            query={"sessionId": session_id},
            headers=_auth(bearer_token),
            data=normalize_user_task(user_task),
        )
        async for event in iter_sse(response):
            yield SseEvent(normalize_agent_event_name(event.event), event.data)

    async def chat_simple(self, bearer_token: str, session_id: str, user_task: Mapping[str, Any]) -> dict[str, Any]:
        return await self.api_client.request("/agentkit/chat/simple", method="POST", query={"sessionId": session_id}, headers=_auth(bearer_token), data=normalize_user_task(user_task))

    async def history(self, bearer_token: str, session_id: str) -> list[Any]:
        return await self.api_client.request("/agentkit/history", query={"sessionId": session_id}, headers=_auth(bearer_token))

    async def stop(self, bearer_token: str, session_id: str, task_id: str | None = None) -> dict[str, Any]:
        return await self.api_client.request("/agentkit/stop", query={"sessionId": session_id, "taskId": task_id}, headers=_auth(bearer_token))

    async def clear(self, bearer_token: str, session_id: str) -> dict[str, Any]:
        return await self.api_client.request("/agentkit/clear", query={"sessionId": session_id}, headers=_auth(bearer_token))

    async def callback(self, bearer_token: str, session_id: str, tool_return: Mapping[str, Any]) -> dict[str, Any]:
        return await self.api_client.request("/agentkit/callback", method="POST", query={"sessionId": session_id}, headers=_auth(bearer_token), data=dict(tool_return))

    async def stream_callback(self, bearer_token: str, session_id: str, event_tool_return: Mapping[str, Any]) -> dict[str, Any]:
        return await self.api_client.request("/agentkit/streamCallback", method="POST", query={"sessionId": session_id}, headers=_auth(bearer_token), data=dict(event_tool_return))


def _auth(token: str) -> dict[str, str]:
    return {"authorization": f"Bearer {token}"}
```

- [ ] **Step 7: Implement CronKit client**

Write `agentos_sdk/clients/cronkit.py`:

```python
from __future__ import annotations

from datetime import datetime
from typing import Any, Mapping

from agentos_sdk.normalizers import cron_create_defaults
from agentos_sdk.transport import ApiClient


class CronKitClient:
    def __init__(self, api_client: ApiClient | None = None) -> None:
        self.api_client = api_client or ApiClient()

    async def get_task(self, bearer_token: str, cron_id: str) -> dict[str, Any]:
        return await self.api_client.request("/cronkit/task", query={"cronId": cron_id}, headers=_auth(bearer_token))

    async def list_tasks(self, bearer_token: str, *, enabled: bool | None = None, offset: int | None = None, limit: int | None = None) -> list[dict[str, Any]]:
        return await self.api_client.request("/cronkit/task/list", query={"enabled": enabled, "offset": offset, "limit": limit}, headers=_auth(bearer_token))

    async def create_task(self, bearer_token: str, request: Mapping[str, Any]) -> dict[str, Any]:
        return await self.api_client.request("/cronkit/task/create", method="POST", headers=_auth(bearer_token), data=cron_create_defaults(request))

    async def update_task(self, bearer_token: str, request: Mapping[str, Any]) -> dict[str, Any]:
        return await self.api_client.request("/cronkit/task/update", method="POST", headers=_auth(bearer_token), data=dict(request))

    async def delete_task(self, bearer_token: str, cron_id: str) -> dict[str, Any]:
        return await self.api_client.request("/cronkit/task/delete", method="POST", headers=_auth(bearer_token), data={"cronId": cron_id})

    async def enable_task(self, bearer_token: str, cron_id: str) -> dict[str, Any]:
        return await self._set_task_enabled(bearer_token, cron_id, True)

    async def disable_task(self, bearer_token: str, cron_id: str) -> dict[str, Any]:
        return await self._set_task_enabled(bearer_token, cron_id, False)

    async def run_task_now(self, bearer_token: str, cron_id: str, scheduled_at: datetime | None = None) -> dict[str, Any]:
        data = {"cronId": cron_id}
        if scheduled_at:
            data["scheduledAt"] = scheduled_at.isoformat()
        return await self.api_client.request("/cronkit/task/runNow", method="POST", headers=_auth(bearer_token), data=data)

    async def get_run(self, bearer_token: str, run_id: str) -> dict[str, Any]:
        return await self.api_client.request("/cronkit/run", query={"runId": run_id}, headers=_auth(bearer_token))

    async def list_runs(self, bearer_token: str, *, cron_id: str | None = None, after: datetime | None = None, before: datetime | None = None, offset: int | None = None, limit: int | None = None) -> list[dict[str, Any]]:
        return await self.api_client.request("/cronkit/run/list", query={"cronId": cron_id, "after": after, "before": before, "offset": offset, "limit": limit}, headers=_auth(bearer_token))

    async def list_run_messages(self, bearer_token: str, run_id: str, *, offset: int | None = None, limit: int | None = None) -> list[dict[str, Any]]:
        return await self.api_client.request("/cronkit/run/messages", query={"runId": run_id, "offset": offset, "limit": limit}, headers=_auth(bearer_token))

    async def delete_run(self, bearer_token: str, run_id: str) -> dict[str, Any]:
        return await self.api_client.request("/cronkit/run/delete", method="POST", headers=_auth(bearer_token), data={"runId": run_id})

    async def _set_task_enabled(self, bearer_token: str, cron_id: str, enabled: bool) -> dict[str, Any]:
        return await self.api_client.request("/cronkit/task/setEnabled", method="POST", headers=_auth(bearer_token), data={"cronId": cron_id, "enabled": enabled})


def _auth(token: str) -> dict[str, str]:
    return {"authorization": f"Bearer {token}"}
```

- [ ] **Step 8: Implement ModelKit and ToolKit clients**

Write `agentos_sdk/clients/modelkit.py`:

```python
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, AsyncIterator, Mapping

from agentos_sdk.normalizers import normalize_model_info, serialize_chat_request
from agentos_sdk.transport import ApiClient, iter_sse


class ModelKitChatClient:
    def __init__(self, api_client: ApiClient) -> None:
        self.api_client = api_client
        base = api_client.base_url.rstrip("/")
        self.base_url = f"{base}/modelkit/chat"

    async def create(self, request: Mapping[str, Any]) -> dict[str, Any]:
        return await self.api_client.request(
            "/modelkit/chat/v1/chat/completions",
            method="POST",
            data=serialize_chat_request(request),
        )

    async def create_stream(self, request: Mapping[str, Any]) -> AsyncIterator[dict[str, Any]]:
        payload = serialize_chat_request({**dict(request), "stream": True})
        response = await self.api_client.request_stream(
            "/modelkit/chat/v1/chat/completions",
            method="POST",
            data=payload,
        )
        async for event in iter_sse(response):
            if event.data == "[DONE]":
                return
            yield json.loads(event.data)

    async def create_remote_function_stream(
        self, request: Mapping[str, Any]
    ) -> AsyncIterator[dict[str, Any]]:
        async for chunk in self.create_stream(request):
            yield chunk

    createStream = create_stream
    createRemoteFunctionStream = create_remote_function_stream


class ModelKitEmbeddingClient:
    def __init__(self, api_client: ApiClient) -> None:
        self.api_client = api_client

    async def create(self, request: Mapping[str, Any]) -> dict[str, Any]:
        return await self.api_client.request(
            "/modelkit/embedding/v1/embeddings",
            method="POST",
            data=dict(request),
        )


class ModelKitAsrClient:
    def __init__(self, api_client: ApiClient) -> None:
        self.api_client = api_client

    async def transcribe(self, request: Mapping[str, Any]) -> dict[str, Any]:
        file_value = request["file"]
        file_name = str(request.get("fileName", "audio.bin"))
        if isinstance(file_value, (str, Path)):
            path = Path(file_value)
            file_part = (request.get("fileName", path.name), path.read_bytes())
        elif isinstance(file_value, bytes):
            file_part = (file_name, file_value)
        else:
            file_part = file_value
        form_data = {
            key: json.dumps(value) if isinstance(value, (dict, list)) else str(value)
            for key, value in request.items()
            if key not in {"file", "fileName"} and value is not None
        }
        result = await self.api_client.request_multipart(
            "/modelkit/asr/v1/audio/transcriptions",
            data=form_data,
            files={"file": file_part},
        )
        if isinstance(result, dict):
            return result
        if isinstance(result, str) and result:
            try:
                decoded = json.loads(result)
                return decoded if isinstance(decoded, dict) else {"text": result}
            except json.JSONDecodeError:
                return {"text": result}
        return {}


class ModelKitTtsClient:
    def __init__(self, api_client: ApiClient) -> None:
        self.api_client = api_client

    async def synthesize(self, request: Mapping[str, Any]) -> bytes:
        return await self.api_client.request_bytes(
            "/modelkit/tts/v1/audio/speech",
            method="POST",
            data=dict(request),
            headers={"accept": "audio/*"},
        )

    async def list_voices(self) -> dict[str, Any]:
        result = await self.api_client.request("/modelkit/tts/v1/audio/voices")
        return result if isinstance(result, dict) else {}

    listVoices = list_voices


class ModelKitClient:
    def __init__(self, api_client: ApiClient | None = None) -> None:
        self.api_client = api_client or ApiClient()
        self.chat = ModelKitChatClient(self.api_client)
        self.embedding = ModelKitEmbeddingClient(self.api_client)
        self.asr = ModelKitAsrClient(self.api_client)
        self.tts = ModelKitTtsClient(self.api_client)

    async def list_models(self) -> list[dict[str, Any]]:
        data = await self.api_client.request("/modelkit/models")
        return [normalize_model_info(item) for item in data]

    async def list_models_by_task(self, task: str) -> list[dict[str, Any]]:
        return [model for model in await self.list_models() if model["task"] == task]

    listModels = list_models
    listModelsByTask = list_models_by_task
```

Write `agentos_sdk/clients/toolkit.py`:

```python
from __future__ import annotations

import json
from typing import Any, AsyncIterator

from agentos_sdk.protocol import OpenToolDefinition
from agentos_sdk.transport import ApiClient, iter_sse


class ToolKitClient:
    def __init__(self, api_client: ApiClient | None = None) -> None:
        self.api_client = api_client or ApiClient()

    async def list_tool(self, all: str | None = None) -> list[dict[str, Any]]:
        return await self.api_client.request(
            "/toolkit/list",
            query={"all": all} if all else None,
        )

    async def load_tool(self, tool_id: str) -> OpenToolDefinition | None:
        response = await self.api_client.request(f"/toolkit/{tool_id}/load")
        if response is None:
            return None
        return OpenToolDefinition(response)

    async def subscribe_tool_events(
        self,
        daemon_api_key: str,
        snapshot: bool = True,
    ) -> AsyncIterator[dict[str, Any]]:
        response = await self.api_client.request_stream(
            "/toolkit/events",
            query={"snapshot": "1" if snapshot else "0"},
            headers={"x-tool-api-key": daemon_api_key},
        )
        async for event in iter_sse(response):
            if event.event == "ready":
                continue
            yield json.loads(event.data)

    listTool = list_tool
    loadTool = load_tool
    subscribeToolEvents = subscribe_tool_events
```

- [ ] **Step 9: Update client package exports**

Write `agentos_sdk/clients/__init__.py`:

```python
from .agentkit import AgentKitClient
from .appkit import AppKitClient
from .cronkit import CronKitClient
from .modelkit import ModelKitClient
from .systemkit import SystemKitClient
from .toolkit import ToolKitClient

__all__ = [
    "AgentKitClient",
    "AppKitClient",
    "CronKitClient",
    "ModelKitClient",
    "SystemKitClient",
    "ToolKitClient",
]
```

- [ ] **Step 10: Run tests**

Run:

```bash
pytest tests/test_cronkit.py tests/test_modelkit.py tests/test_toolkit.py -q
```

Expected: PASS.

- [ ] **Step 11: Commit**

```bash
git add agentos_sdk/clients tests/test_cronkit.py tests/test_modelkit.py tests/test_toolkit.py
git commit -m "feat: add thin kit endpoint clients"
```

## Task 5: Handlers and SDK Facade

**Files:**
- Create: `agentos_sdk/handlers.py`
- Create: `agentos_sdk/sdk.py`
- Create: `tests/test_sdk_facade.py`
- Create: `tests/test_agentkit.py`
- Modify: `agentos_sdk/__init__.py`

- [ ] **Step 1: Write failing facade tests**

Write `tests/test_sdk_facade.py`:

```python
import httpx
import pytest

from agentos_sdk import AgentOSSDK


@pytest.mark.asyncio
async def test_register_bundle_stores_token_and_cron_uses_it():
    state = {"register_count": 0, "auth": None}

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/appkit/register":
            state["register_count"] += 1
            return httpx.Response(200, json={"token": "token-1"})
        if request.url.path == "/cronkit/task/list":
            state["auth"] = request.headers["authorization"]
            return httpx.Response(200, json=[])
        raise AssertionError(f"Unhandled {request.method} {request.url.path}")

    async with AgentOSSDK(http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler))) as sdk:
        await sdk.agentos.register_bundle({"bundleId": "com.demo.app"})
        tasks = await sdk.cronkit.list_tasks(limit=10)

    assert tasks == []
    assert state["auth"] == "Bearer token-1"


@pytest.mark.asyncio
async def test_auth_failure_registers_bundle_again_and_retries_once():
    state = {"register_count": 0, "tokens": []}

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/appkit/register":
            state["register_count"] += 1
            return httpx.Response(200, json={"token": f"token-{state['register_count']}"})
        if request.url.path == "/agentkit/agent":
            state["tokens"].append(request.headers["authorization"])
            if request.headers["authorization"] == "Bearer token-1":
                return httpx.Response(401, json={"error": "invalid app token"})
            return httpx.Response(200, json={"agentId": "agent-1"})
        raise AssertionError(f"Unhandled {request.method} {request.url.path}")

    async with AgentOSSDK(http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler))) as sdk:
        await sdk.agentos.register_bundle({"bundleId": "com.demo.app", "appGroupId": "grp"})
        agent = await sdk.agentkit.get_agent(agent_id="agent-1")

    assert agent["agentId"] == "agent-1"
    assert state["register_count"] == 2
    assert state["tokens"] == ["Bearer token-1", "Bearer token-2"]
```

- [ ] **Step 2: Write failing AgentKit handler tests**

Write `tests/test_agentkit.py`:

```python
import json

import httpx
import pytest

from agentos_sdk import AgentMessageHandler, AgentOSSDK, EventType, ToolReturn


@pytest.mark.asyncio
async def test_agentkit_chat_routes_function_call_to_callback():
    state = {"callback_body": None, "callback_session": None}

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/appkit/register":
            return httpx.Response(200, json={"token": "token-1"})
        if request.url.path == "/agentkit/chat":
            return httpx.Response(
                200,
                content='event: functionCall\ndata: {"sessionId":"child-1","functionCall":{"id":"call-1","name":"demo","arguments":{"q":"ping"}}}\n\n',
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

    async with AgentOSSDK(http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler))) as sdk:
        await sdk.agentos.register_bundle({"bundleId": "com.demo.app"})
        await sdk.agentkit.chat({"sessionId": "root"}, {"content": []}, Handler())

    assert state["callback_session"] == "child-1"
    assert state["callback_body"] == {"id": "call-1", "result": {"ok": True}}
```

- [ ] **Step 3: Run tests to verify failure**

Run:

```bash
pytest tests/test_sdk_facade.py tests/test_agentkit.py -q
```

Expected: FAIL because `AgentOSSDK` and handlers do not exist.

- [ ] **Step 4: Implement handlers**

Write `agentos_sdk/handlers.py`:

```python
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable


class EventType:
    DATA = "data"
    DONE = "done"
    ERROR = "error"


@dataclass
class ToolReturn:
    id: str
    result: Any

    def to_json(self) -> dict[str, Any]:
        return {"id": self.id, "result": self.result}

    def toJson(self) -> dict[str, Any]:
        return self.to_json()


class AgentOSEventHandler:
    async def on_welcome(self, welcome: dict[str, Any]) -> None:
        pass

    async def on_call_app(self, call: dict[str, Any]) -> None:
        pass

    async def on_done(self) -> None:
        pass

    async def on_error(self, error: Exception) -> None:
        pass


class AgentMessageHandler:
    async def on_function_call(self, session_id: str, function_call: dict[str, Any]) -> ToolReturn | dict[str, Any]:
        return ToolReturn(function_call["id"], {"error": "FunctionNotSupportedException", "message": function_call.get("name", "")})

    async def on_stream_function_call(
        self,
        session_id: str,
        function_call: dict[str, Any],
        on_tool_return: Callable[[dict[str, Any]], None],
    ) -> None:
        on_tool_return(
            {
                "event": EventType.ERROR,
                "toolReturn": ToolReturn(
                    function_call["id"],
                    {"error": "FunctionNotSupportedException", "message": function_call.get("name", "")},
                ).to_json(),
            }
        )

    async def on_message(self, session_id: str, message: dict[str, Any]) -> None:
        raise NotImplementedError

    async def on_chunk(self, session_id: str, chunk: dict[str, Any]) -> None:
        raise NotImplementedError

    async def on_done(self) -> None:
        raise NotImplementedError

    async def on_error(self, error: Exception) -> None:
        raise NotImplementedError
```

- [ ] **Step 5: Implement SDK facade**

Write `agentos_sdk/sdk.py`:

```python
from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Mapping

import httpx

from agentos_sdk.clients.agentkit import AgentKitClient
from agentos_sdk.clients.appkit import AppKitClient
from agentos_sdk.clients.cronkit import CronKitClient
from agentos_sdk.clients.modelkit import ModelKitClient
from agentos_sdk.clients.systemkit import SystemKitClient
from agentos_sdk.clients.toolkit import ToolKitClient
from agentos_sdk.handlers import AgentMessageHandler, AgentOSEventHandler, ToolReturn
from agentos_sdk.transport import ApiClient, ApiError


@dataclass(frozen=True)
class _AppAuthKey:
    bundle_id: str
    app_group_id: str | None = None


@dataclass
class _AppAuthContext:
    key: _AppAuthKey
    token: str


class AgentOSSDK:
    def __init__(
        self,
        *,
        base_url: str | None = None,
        connect_timeout: float = 5.0,
        receive_timeout: float = 10.0,
        api_client: ApiClient | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.api_client = api_client or ApiClient(
            base_url=base_url,
            connect_timeout=connect_timeout,
            receive_timeout=receive_timeout,
            http_client=http_client,
        )
        self.systemKit = SystemKitClient(self.api_client)
        self.appKit = AppKitClient(self.api_client)
        self.agentKit = AgentKitClient(self.api_client)
        self.cronKit = CronKitClient(self.api_client)
        self.modelKit = ModelKitClient(self.api_client)
        self.toolKit = ToolKitClient(self.api_client)
        self._tokens: dict[_AppAuthKey, str] = {}
        self._token_contexts: dict[str, _AppAuthKey] = {}
        self._refresh_locks: dict[_AppAuthKey, asyncio.Lock] = {}
        self._active_key: _AppAuthKey | None = None
        self.agentos = AgentOSModule(self)
        self.agentkit = AgentKitModule(self)
        self.cronkit = CronKitModule(self)
        self.modelkit = ModelKitModule(self)
        self.toolkit = ToolKitModule(self)

    async def __aenter__(self) -> "AgentOSSDK":
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        await self.api_client.aclose()

    async def register_bundle(self, bundle: Mapping[str, Any]) -> dict[str, Any]:
        info = await self.appKit.register_bundle(bundle)
        key = _AppAuthKey(bundle_id=bundle["bundleId"], app_group_id=bundle.get("appGroupId"))
        self._cache_token(key, info["token"], activate=True)
        return info

    async def _require_auth_context(self) -> _AppAuthContext:
        if self._active_key is None:
            raise RuntimeError("Bearer token is not set. Call agentos.register_bundle() first.")
        token = self._tokens.get(self._active_key)
        if not token:
            raise RuntimeError("Bearer token is not set. Call agentos.register_bundle() first.")
        return _AppAuthContext(self._active_key, token)

    async def _with_app_auth_retry(
        self,
        action: Callable[[str], Awaitable[Any]],
    ) -> Any:
        context = await self._require_auth_context()
        try:
            return await action(context.token)
        except Exception as error:
            if not self._should_recover_app_auth(error):
                raise
            refreshed = await self._refresh_app_token(context, context.token)
            return await action(refreshed)

    def _cache_token(self, key: _AppAuthKey, token: str, *, activate: bool) -> None:
        previous = self._tokens.get(key)
        if previous and previous != token:
            self._token_contexts.pop(previous, None)
        self._tokens[key] = token
        self._token_contexts[token] = key
        if activate:
            self._active_key = key

    async def _refresh_app_token(self, context: _AppAuthContext, failed_token: str) -> str:
        key = self._token_contexts.get(failed_token, context.key)
        current = self._tokens.get(key)
        if current and current != failed_token:
            return current
        lock = self._refresh_locks.setdefault(key, asyncio.Lock())
        async with lock:
            current = self._tokens.get(key)
            if current and current != failed_token:
                return current
            self._tokens.pop(key, None)
            self._token_contexts.pop(failed_token, None)
            info = await self.appKit.register_bundle(
                {"bundleId": key.bundle_id, **({"appGroupId": key.app_group_id} if key.app_group_id else {})}
            )
            self._cache_token(key, info["token"], activate=False)
            return info["token"]

    def _should_recover_app_auth(self, error: Exception) -> bool:
        if isinstance(error, ApiError) and error.status in {401, 403}:
            return True
        text = _collect_error_text(error).lower()
        return any(
            marker in text
            for marker in ["invalid app token", "token expired", "unauthorized", "forbidden", "auth"]
        )


class AgentOSModule:
    def __init__(self, sdk: AgentOSSDK) -> None:
        self._sdk = sdk

    async def get_version(self) -> dict[str, Any]:
        return await self._sdk.systemKit.get_version()

    async def get_root(self) -> dict[str, Any]:
        return await self._sdk.systemKit.get_root()

    async def get_ready(self) -> dict[str, Any]:
        return await self._sdk.systemKit.get_ready()

    async def register_bundle(self, bundle: Mapping[str, Any]) -> dict[str, Any]:
        return await self._sdk.register_bundle(bundle)

    async def subscribe(self, handler: AgentOSEventHandler) -> None:
        context = await self._sdk._require_auth_context()
        try:
            async for event in self._sdk.appKit.subscribe(context.token):
                data = json.loads(event.data)
                if event.event == "welcome":
                    await handler.on_welcome(data)
                elif event.event == "callApp":
                    await handler.on_call_app(data)
                elif event.event == "error":
                    await handler.on_error(RuntimeError(str(data.get("error", data))))
            await handler.on_done()
        except Exception as error:
            await handler.on_error(error)


class CronKitModule:
    def __init__(self, sdk: AgentOSSDK) -> None:
        self._sdk = sdk

    async def get_task(self, *, cron_id: str) -> dict[str, Any]:
        return await self._sdk._with_app_auth_retry(lambda token: self._sdk.cronKit.get_task(token, cron_id))

    async def list_tasks(self, *, enabled: bool | None = None, offset: int | None = None, limit: int | None = None) -> list[dict[str, Any]]:
        return await self._sdk._with_app_auth_retry(lambda token: self._sdk.cronKit.list_tasks(token, enabled=enabled, offset=offset, limit=limit))

    async def create_task(self, *, request: Mapping[str, Any]) -> dict[str, Any]:
        return await self._sdk._with_app_auth_retry(lambda token: self._sdk.cronKit.create_task(token, request))

    async def update_task(self, *, request: Mapping[str, Any]) -> dict[str, Any]:
        return await self._sdk._with_app_auth_retry(lambda token: self._sdk.cronKit.update_task(token, request))

    async def delete_task(self, *, cron_id: str) -> dict[str, Any]:
        return await self._sdk._with_app_auth_retry(lambda token: self._sdk.cronKit.delete_task(token, cron_id))

    async def enable_task(self, *, cron_id: str) -> dict[str, Any]:
        return await self._sdk._with_app_auth_retry(lambda token: self._sdk.cronKit.enable_task(token, cron_id))

    async def disable_task(self, *, cron_id: str) -> dict[str, Any]:
        return await self._sdk._with_app_auth_retry(lambda token: self._sdk.cronKit.disable_task(token, cron_id))

    async def run_task_now(self, *, cron_id: str, scheduled_at=None) -> dict[str, Any]:
        return await self._sdk._with_app_auth_retry(lambda token: self._sdk.cronKit.run_task_now(token, cron_id, scheduled_at))

    async def get_run(self, *, run_id: str) -> dict[str, Any]:
        return await self._sdk._with_app_auth_retry(lambda token: self._sdk.cronKit.get_run(token, run_id))

    async def list_runs(self, **options) -> list[dict[str, Any]]:
        return await self._sdk._with_app_auth_retry(lambda token: self._sdk.cronKit.list_runs(token, **options))

    async def list_run_messages(self, *, run_id: str, offset: int | None = None, limit: int | None = None) -> list[dict[str, Any]]:
        return await self._sdk._with_app_auth_retry(lambda token: self._sdk.cronKit.list_run_messages(token, run_id, offset=offset, limit=limit))

    async def delete_run(self, *, run_id: str) -> dict[str, Any]:
        return await self._sdk._with_app_auth_retry(lambda token: self._sdk.cronKit.delete_run(token, run_id))


class AgentKitModule:
    def __init__(self, sdk: AgentOSSDK) -> None:
        self._sdk = sdk

    async def get_agent(self, *, agent_id: str) -> dict[str, Any]:
        return await self._sdk._with_app_auth_retry(lambda token: self._sdk.agentKit.get_agent(token, agent_id))

    async def create_agent(self, *, agent: Mapping[str, Any]) -> dict[str, Any]:
        return await self._sdk._with_app_auth_retry(lambda token: self._sdk.agentKit.create_agent(token, agent))

    async def update_agent(self, *, agent_id: str, agent: Mapping[str, Any]) -> dict[str, Any]:
        return await self._sdk._with_app_auth_retry(lambda token: self._sdk.agentKit.update_agent(token, agent_id, agent))

    async def delete_agent(self, *, agent_id: str) -> dict[str, Any]:
        return await self._sdk._with_app_auth_retry(lambda token: self._sdk.agentKit.delete_agent(token, agent_id))

    async def init_session(self, *, agent_id: str | None = None, capability: Mapping[str, Any] | None = None) -> dict[str, Any]:
        return await self._sdk._with_app_auth_retry(lambda token: self._sdk.agentKit.init_session(token, agent_id=agent_id, capability=capability))

    async def init_simple(self, *, simple_capability: Mapping[str, Any]) -> dict[str, Any]:
        return await self._sdk._with_app_auth_retry(lambda token: self._sdk.agentKit.init_simple(token, simple_capability))

    async def chat(self, session: Mapping[str, Any], user_task: Mapping[str, Any], handler: AgentMessageHandler) -> None:
        session_id = session["sessionId"]
        try:
            stream = await self._sdk._with_app_auth_retry(lambda token: self._sdk.agentKit.chat(token, session_id, user_task))
            async for event in stream:
                data = json.loads(event.data)
                if event.event == "message":
                    await handler.on_message(session_id, data)
                elif event.event == "chunk":
                    await handler.on_chunk(session_id, data)
                elif event.event == "functionCall":
                    await self._handle_function_call(session_id, data, handler)
            await handler.on_done()
        except Exception as error:
            await handler.on_error(error)

    async def chat_simple(self, *, session_id: str, user_task: Mapping[str, Any]) -> dict[str, Any]:
        return await self._sdk._with_app_auth_retry(lambda token: self._sdk.agentKit.chat_simple(token, session_id, user_task))

    async def history(self, *, session_id: str) -> list[Any]:
        return await self._sdk._with_app_auth_retry(lambda token: self._sdk.agentKit.history(token, session_id))

    async def stop(self, *, session_id: str, task_id: str | None = None) -> dict[str, Any]:
        return await self._sdk._with_app_auth_retry(lambda token: self._sdk.agentKit.stop(token, session_id, task_id))

    async def clear(self, *, session_id: str) -> dict[str, Any]:
        return await self._sdk._with_app_auth_retry(lambda token: self._sdk.agentKit.clear(token, session_id))

    async def callback(self, *, session_id: str, tool_return: Mapping[str, Any] | ToolReturn) -> dict[str, Any]:
        body = tool_return.to_json() if isinstance(tool_return, ToolReturn) else dict(tool_return)
        return await self._sdk._with_app_auth_retry(lambda token: self._sdk.agentKit.callback(token, session_id, body))

    async def stream_callback(self, *, session_id: str, event_tool_return: Mapping[str, Any]) -> dict[str, Any]:
        return await self._sdk._with_app_auth_retry(lambda token: self._sdk.agentKit.stream_callback(token, session_id, event_tool_return))

    async def _handle_function_call(self, default_session_id: str, payload: Mapping[str, Any], handler: AgentMessageHandler) -> None:
        function_call = payload["functionCall"]
        session_id = payload.get("sessionId") or default_session_id
        is_stream = payload.get("stream") is True or payload.get("isStream") is True or function_call.get("stream") is True or function_call.get("isStream") is True
        if is_stream:
            pending = []

            def on_tool_return(event_tool_return: dict[str, Any]) -> None:
                pending.append(self.stream_callback(session_id=session_id, event_tool_return=event_tool_return))

            await handler.on_stream_function_call(session_id, function_call, on_tool_return)
            if pending:
                await asyncio.gather(*pending)
            return
        tool_return = await handler.on_function_call(session_id, function_call)
        await self.callback(session_id=session_id, tool_return=tool_return)


class ModelKitModule:
    def __init__(self, sdk: AgentOSSDK) -> None:
        self._sdk = sdk

    @property
    def chat(self):
        return self._sdk.modelKit.chat

    @property
    def embedding(self):
        return self._sdk.modelKit.embedding

    @property
    def asr(self):
        return self._sdk.modelKit.asr

    @property
    def tts(self):
        return self._sdk.modelKit.tts

    async def list_models(self) -> list[dict[str, Any]]:
        return await self._sdk.modelKit.list_models()

    async def list_models_by_task(self, task: str) -> list[dict[str, Any]]:
        return await self._sdk.modelKit.list_models_by_task(task)


class ToolKitModule:
    def __init__(self, sdk: AgentOSSDK) -> None:
        self._sdk = sdk

    async def list_tool(self, all: str | None = None) -> list[dict[str, Any]]:
        return await self._sdk.toolKit.list_tool(all)

    async def load_tool(self, tool_id: str):
        return await self._sdk.toolKit.load_tool(tool_id)

    def subscribe_tool_events(self, *, daemon_api_key: str, snapshot: bool = True):
        return self._sdk.toolKit.subscribe_tool_events(daemon_api_key, snapshot)


def _collect_error_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, ApiError):
        return f"{value} {_collect_error_text(value.data)}"
    if isinstance(value, BaseException):
        return str(value)
    if isinstance(value, str):
        return value
    if isinstance(value, Mapping):
        return " ".join(_collect_error_text(item) for item in value.values())
    if isinstance(value, list):
        return " ".join(_collect_error_text(item) for item in value)
    return str(value)


AgentOSModule.getVersion = AgentOSModule.get_version
AgentOSModule.getRoot = AgentOSModule.get_root
AgentOSModule.getReady = AgentOSModule.get_ready
AgentOSModule.registerBundle = AgentOSModule.register_bundle
CronKitModule.getTask = CronKitModule.get_task
CronKitModule.listTasks = CronKitModule.list_tasks
CronKitModule.createTask = CronKitModule.create_task
CronKitModule.updateTask = CronKitModule.update_task
CronKitModule.deleteTask = CronKitModule.delete_task
CronKitModule.enableTask = CronKitModule.enable_task
CronKitModule.disableTask = CronKitModule.disable_task
CronKitModule.runTaskNow = CronKitModule.run_task_now
CronKitModule.getRun = CronKitModule.get_run
CronKitModule.listRuns = CronKitModule.list_runs
CronKitModule.listRunMessages = CronKitModule.list_run_messages
CronKitModule.deleteRun = CronKitModule.delete_run
AgentKitModule.getAgent = AgentKitModule.get_agent
AgentKitModule.createAgent = AgentKitModule.create_agent
AgentKitModule.updateAgent = AgentKitModule.update_agent
AgentKitModule.deleteAgent = AgentKitModule.delete_agent
AgentKitModule.initSession = AgentKitModule.init_session
AgentKitModule.initSimple = AgentKitModule.init_simple
AgentKitModule.chatSimple = AgentKitModule.chat_simple
AgentKitModule.streamCallback = AgentKitModule.stream_callback
ModelKitModule.listModels = ModelKitModule.list_models
ModelKitModule.listModelsByTask = ModelKitModule.list_models_by_task
ToolKitModule.listTool = ToolKitModule.list_tool
ToolKitModule.loadTool = ToolKitModule.load_tool
ToolKitModule.subscribeToolEvents = ToolKitModule.subscribe_tool_events
```

- [ ] **Step 6: Update top-level public exports**

Write `agentos_sdk/__init__.py`:

```python
from .handlers import AgentMessageHandler, AgentOSEventHandler, EventType, ToolReturn
from .sdk import AgentOSSDK
from .transport import ApiClient, ApiError, SseEvent

__all__ = [
    "AgentMessageHandler",
    "AgentOSEventHandler",
    "AgentOSSDK",
    "ApiClient",
    "ApiError",
    "EventType",
    "SseEvent",
    "ToolReturn",
]
```

- [ ] **Step 7: Run facade tests**

Run:

```bash
pytest tests/test_sdk_facade.py tests/test_agentkit.py -q
```

Expected: PASS.

- [ ] **Step 8: Run full test suite**

Run:

```bash
pytest -q
```

Expected: PASS.

- [ ] **Step 9: Commit**

```bash
git add agentos_sdk/handlers.py agentos_sdk/sdk.py agentos_sdk/__init__.py tests/test_sdk_facade.py tests/test_agentkit.py
git commit -m "feat: add unified sdk facade and handlers"
```

## Task 6: README and Verification

**Files:**
- Modify: `README.md`

- [ ] **Step 1: Replace README with Python SDK documentation**

Write `README.md`:

```markdown
# AgentOS SDK for Python

Async Python SDK for AgentOS APIs. The SDK is a thin client over AgentOS HTTP and SSE endpoints with small compatibility helpers for tokens, stream callbacks, and request defaults.

## Install

```bash
pip install agentos-sdk
```

## Quickstart

```python
from agentos_sdk import AgentOSSDK

async with AgentOSSDK(base_url="http://localhost:8888") as sdk:
    version = await sdk.agentos.get_version()
    await sdk.agentos.register_bundle({"bundleId": "com.demo.app"})
    tasks = await sdk.cronkit.list_tasks(limit=10)
```

## ModelKit Chat

```python
async with AgentOSSDK() as sdk:
    completion = await sdk.modelkit.chat.create(
        {
            "model": "qwen3-1.7b",
            "messages": [{"role": "user", "content": "Hello"}],
            "maxTokens": 128,
        }
    )
```

## AgentKit Chat Handler

```python
from agentos_sdk import AgentMessageHandler, AgentOSSDK

class Handler(AgentMessageHandler):
    async def on_message(self, session_id, message):
        print(message)

    async def on_chunk(self, session_id, chunk):
        print(chunk)

    async def on_done(self):
        pass

    async def on_error(self, error):
        raise error

async with AgentOSSDK() as sdk:
    await sdk.agentos.register_bundle({"bundleId": "com.demo.app"})
    session = await sdk.agentkit.init_session()
    await sdk.agentkit.chat(session, {"content": [{"type": "text", "message": "Hi"}]}, Handler())
```

## Token Handling

`agentos.register_bundle(...)` stores the bearer token. `agentkit` and `cronkit` facade calls use it automatically. If the token fails with `401`, `403`, or recognizable invalid-token text, the SDK registers the same bundle once and retries the request.
```

- [ ] **Step 2: Run verification**

Run:

```bash
python -m compileall agentos_sdk
pytest -q
ruff check .
```

Expected:

```text
compileall exits 0
pytest exits 0
ruff exits 0
```

- [ ] **Step 3: Commit**

```bash
git add README.md
git commit -m "docs: add python sdk usage guide"
```

## Self-Review

- Spec coverage: Tasks cover transport, protocol types, normalizers, all required kit clients, unified facade, token retry, AgentKit callback routing, ModelKit stream behavior, ToolKit events, CronKit defaults, README, and verification.
- Placeholder scan: The plan contains concrete file paths, public method signatures, endpoint paths, test code, and implementation code blocks for the core SDK files.
- Type consistency: Public API uses snake_case names with selected camelCase aliases. Token names, endpoint names, and normalizer field names match the design spec.

## Execution Options

Plan complete and saved to `docs/superpowers/plans/2026-06/2026-06-11-python-sdk-thin-facade.md`. Two execution options:

1. Subagent-Driven (recommended) - dispatch a fresh subagent per task, review between tasks, fast iteration.
2. Inline Execution - execute tasks in this session using `executing-plans`, batch execution with checkpoints.
