# AgentOS Python SDK Thin Facade Design

## Purpose

Build a Python SDK that gives Python users the same externally observable AgentOS capability surface as the TypeScript SDK, without reimplementing AgentOS server-side business logic. The SDK is a protocol and transport client with small compatibility facades for token handling, SSE dispatch, default request fields, and Pythonic naming.

The implementation target is:

```text
Protocol / API contract
↓
HTTP + SSE transport
↓
Python Kit Clients
↓
Small facade / helper layer
```

## Scope

### Must Implement

- `ApiClient`, `ApiError`, and SSE parsing.
- `SystemKitClient`, `AppKitClient`, `AgentKitClient`, `CronKitClient`, `ModelKitClient`, and `ToolKitClient`.
- `AgentOSSDK` unified entry point.
- Async HTTP JSON requests with default `base_url='http://localhost:8888'`.
- Async SSE streams for AppKit subscribe, AgentKit chat, ModelKit chat stream, and ToolKit events.
- Bearer token injection for token-protected AgentKit, AppKit subscribe, and CronKit calls.
- `agentos.register_bundle(...)` stores the active app token.
- One retry after `401`, `403`, or recognizable invalid-token text by re-running `register_bundle`.
- AgentKit chat event dispatch to handler callbacks.
- AgentKit function call callback and stream callback handling.
- ModelKit chat, embedding, ASR, and TTS clients.
- ToolKit list, load, and lifecycle event streaming.
- All CronKit task and run endpoints currently exposed by the TS SDK.
- Pythonic snake_case public method names, with TS-style camelCase aliases where they reduce migration friction.

### Weak or Deferred

- Complex reconnect policy beyond one simple AppKit subscribe reconnect loop.
- Multi-app concurrent refresh de-duplication beyond a simple per-app async lock.
- Full TS field alias coverage outside compatibility-critical request fields.
- Client-side response normalization that belongs in AgentOS server code.
- Complex handler inheritance hierarchies.
- Browser-only OpenTool bridge behavior.
- Full `opentool-ts` ecosystem parity.

### Minimum OpenTool Compatibility

`toolkit.load_tool(tool_id)` should return a small Python `OpenToolDefinition` wrapper that preserves the raw JSON definition and exposes `to_json()`. It should not attempt to execute tools or implement daemon/browser OpenTool bridging.

## Public API Shape

### Package Layout

```text
agentos_sdk/
  __init__.py
  transport.py
  protocol.py
  handlers.py
  normalizers.py
  sdk.py
  clients/
    __init__.py
    systemkit.py
    appkit.py
    agentkit.py
    cronkit.py
    modelkit.py
    toolkit.py
tests/
  test_transport.py
  test_sdk_facade.py
  test_agentkit.py
  test_modelkit.py
  test_cronkit.py
  test_toolkit.py
pyproject.toml
README.md
```

### Main Import

```python
from agentos_sdk import AgentOSSDK
```

### Basic Usage

```python
from agentos_sdk import AgentOSSDK

async with AgentOSSDK(base_url="http://localhost:8888") as sdk:
    version = await sdk.agentos.get_version()
    registration = await sdk.agentos.register_bundle(
        {"bundleId": "com.demo.app", "appGroupId": "com.demo.group"}
    )
    tasks = await sdk.cronkit.list_tasks(limit=10)
```

### Handler Usage

```python
from agentos_sdk import AgentMessageHandler

class Handler(AgentMessageHandler):
    async def on_message(self, session_id, message):
        pass

    async def on_chunk(self, session_id, chunk):
        pass

    async def on_done(self):
        pass

    async def on_error(self, error):
        raise error
```

## Architecture

### Transport

`transport.py` owns all HTTP and SSE mechanics:

- base URL joining
- query serialization
- JSON request/response handling
- binary response handling for TTS
- multipart upload support for ASR
- `ApiError(status, data)`
- async SSE parser yielding `{event, data}` frames

The transport should use `httpx.AsyncClient` because it supports async streaming, timeouts, multipart forms, binary responses, and testable in-memory transports.

### Protocol Types

`protocol.py` contains `TypedDict`, `Literal`, small enums, and constants. These types are for editor help and static checking. Runtime validation should stay minimal. The server remains the source of truth for business semantics.

### Endpoint Clients

Each kit client is a thin wrapper around exact AgentOS endpoints:

- `SystemKitClient`: `/`, `/version`, `/ready`
- `AppKitClient`: `/appkit/register`, `/appkit/subscribe`
- `AgentKitClient`: `/agentkit/*`
- `CronKitClient`: `/cronkit/*`
- `ModelKitClient`: `/modelkit/*`
- `ToolKitClient`: `/toolkit/*`

Clients accept explicit tokens where needed. They do not own token refresh.

### SDK Facade

`AgentOSSDK` composes clients and owns cross-client behavior:

- active app auth context
- token cache keyed by `(bundle_id, app_group_id)`
- retry once after token failure
- module facades: `sdk.agentos`, `sdk.agentkit`, `sdk.cronkit`, `sdk.modelkit`, `sdk.toolkit`
- `async with` lifecycle
- AppKit subscription lifecycle

### Normalizers

`normalizers.py` contains compatibility-only request transformations:

- `normalize_llm_config`
- `normalize_simple_capability`
- `normalize_capability`
- `normalize_user_task`
- `serialize_chat_request`
- `normalize_agent_event_name`
- `normalize_model_info`
- `cron_create_defaults`

These functions should not infer business meaning beyond what the TS SDK already does.

## Endpoint Coverage

### SystemKit

- `get_version()` -> `GET /version`
- `get_root()` -> `GET /`
- `get_ready()` -> `GET /ready`

### AppKit

- `register_bundle(bundle)` -> `POST /appkit/register`
- `subscribe(token)` -> `GET /appkit/subscribe` SSE

### AgentKit

- `get_version(token)` -> `GET /agentkit/version`
- `get_agent(token, agent_id)` -> `GET /agentkit/agent?agentId=...`
- `create_agent(token, agent)` -> `POST /agentkit/agent/create`
- `update_agent(token, agent_id, agent)` -> `POST /agentkit/agent/update?agentId=...`
- `delete_agent(token, agent_id)` -> `GET /agentkit/agent/delete?agentId=...`
- `init_session(token, agent_id=None, capability=None)` -> `POST /agentkit/initSession`
- `init_simple(token, simple_capability)` -> `POST /agentkit/initSimple`
- `chat(token, session_id, user_task)` -> `POST /agentkit/chat?sessionId=...` SSE
- `chat_simple(token, session_id, user_task)` -> `POST /agentkit/chat/simple?sessionId=...`
- `history(token, session_id)` -> `GET /agentkit/history?sessionId=...`
- `stop(token, session_id, task_id=None)` -> `GET /agentkit/stop?sessionId=...`
- `clear(token, session_id)` -> `GET /agentkit/clear?sessionId=...`
- `callback(token, session_id, tool_return)` -> `POST /agentkit/callback?sessionId=...`
- `stream_callback(token, session_id, event_tool_return)` -> `POST /agentkit/streamCallback?sessionId=...`

### CronKit

- `get_task(token, cron_id)` -> `GET /cronkit/task?cronId=...`
- `list_tasks(token, enabled=None, offset=None, limit=None)` -> `GET /cronkit/task/list`
- `create_task(token, request)` -> `POST /cronkit/task/create`
- `update_task(token, request)` -> `POST /cronkit/task/update`
- `delete_task(token, cron_id)` -> `POST /cronkit/task/delete`
- `enable_task(token, cron_id)` -> `POST /cronkit/task/setEnabled`
- `disable_task(token, cron_id)` -> `POST /cronkit/task/setEnabled`
- `run_task_now(token, cron_id, scheduled_at=None)` -> `POST /cronkit/task/runNow`
- `get_run(token, run_id)` -> `GET /cronkit/run?runId=...`
- `list_runs(token, cron_id=None, after=None, before=None, offset=None, limit=None)` -> `GET /cronkit/run/list`
- `list_run_messages(token, run_id, offset=None, limit=None)` -> `GET /cronkit/run/messages`
- `delete_run(token, run_id)` -> `POST /cronkit/run/delete`

### ModelKit

- `list_models()` -> `GET /modelkit/models`
- `list_models_by_task(task)` -> client-side filter of `list_models`
- `chat.create(request)` -> `POST /modelkit/chat/v1/chat/completions`
- `chat.create_stream(request)` -> same path with `stream=true`, SSE frames until `[DONE]`
- `chat.create_remote_function_stream(request)` -> alias of `create_stream`
- `embedding.create(request)` -> `POST /modelkit/embedding/v1/embeddings`
- `asr.transcribe(request)` -> `POST /modelkit/asr/v1/audio/transcriptions` multipart
- `tts.synthesize(request)` -> `POST /modelkit/tts/v1/audio/speech`, binary bytes
- `tts.list_voices()` -> `GET /modelkit/tts/v1/audio/voices`

### ToolKit

- `list_tool(all=None)` -> `GET /toolkit/list`
- `load_tool(tool_id)` -> `GET /toolkit/{tool_id}/load`
- `subscribe_tool_events(daemon_api_key, snapshot=True)` -> `GET /toolkit/events` SSE

## Compatibility Rules

### Naming

Pythonic methods are snake_case. CamelCase aliases should exist for high-traffic TS names:

- `registerBundle = register_bundle`
- `listTasks = list_tasks`
- `createTask = create_task`
- `runTaskNow = run_task_now`
- `chatSimple = chat_simple`
- `streamCallback = stream_callback`
- `listModels = list_models`
- `listModelsByTask = list_models_by_task`
- `listTool = list_tool`
- `loadTool = load_tool`

### Token Refresh

Protected facade methods call:

```text
require active token
run action(token)
if action fails with auth failure:
  register same bundle/app_group once
  retry action(new_token)
```

Auth failure means:

- HTTP `401`
- HTTP `403`
- error text containing `invalid app token`, `token expired`, `unauthorized`, `forbidden`, or `auth`

### SSE Event Names

Normalize AgentKit event names:

- `agentmessage` -> `message`
- `agentmessagechunk` -> `chunk`

Preserve all other event names.

### Request Defaults

LLM config:

- `temperature`: default `0`
- `maxTokens`: default `4096`
- `topP`: default `1`
- `supportsToolCall`: default `supportsToolCalling` or `True`
- `supportsReasoning`: default `supportsDeepThinking` or `True`

Capability:

- `timeoutSeconds`: default `3600`
- `taskPipelineStrategy`: default `parallel`
- normalize `llmConfig`, `llmConfigList`, and `reflectPromptList[].llmConfig`

Cron create:

- `concurrency`: default `skipIfRunning`
- `enabled`: default `True`
- `spec.timeoutSeconds`: default `3600`

ModelKit chat:

- `toolChoice` -> `tool_choice`
- `maxTokens` -> `max_tokens`
- `topP` -> `top_p`
- `presencePenalty` -> `presence_penalty`
- `frequencyPenalty` -> `frequency_penalty`
- `logitBias` -> `logit_bias`
- `responseFormat` -> `response_format`
- `streamOptions` -> `stream_options`
- `topLogprobs` -> `top_logprobs`
- `reasoningEffort` -> `reasoning_effort`
- `enableThinking` -> `enable_thinking`

## Testing Strategy

Tests should use `pytest`, `pytest-asyncio`, and `httpx.MockTransport`.

Required coverage:

- URL building, query filtering, JSON parsing, error parsing.
- SSE parsing for named events, default message events, multi-line data, and `[DONE]`.
- System/App/Cron/Model/Tool facade flow through `AgentOSSDK`.
- Token storage and retry after auth failure.
- AgentKit function call and stream function call callback routing.
- LLM config, capability, user task, cron create, and model chat normalization.
- Direct client usage with explicit bearer token.
- ASR multipart and TTS binary response behavior.

## Success Criteria

- Python users can perform every current TS SDK public AgentOS API flow without writing raw HTTP.
- The SDK remains thin: no server business logic and no OpenTool execution runtime.
- Async public API works with `asyncio`.
- Tests prove endpoint parity, token refresh, SSE streaming, callback routing, and request normalization.
- README documents install, quickstart, ModelKit, AgentKit chat handler, ToolKit events, and CronKit examples.
