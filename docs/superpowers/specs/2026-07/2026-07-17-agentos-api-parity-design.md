# AgentOS API Parity Design

**Date:** 2026-07-17

**Status:** Pending written-spec review

## Goal

Bring the Python SDK up to date with the current `agentos-api` contract and the
corresponding TypeScript 1.3.0 and Dart 0.6.0 SDK behavior in four areas:

1. AppKit registration and application events.
2. AgentKit history APIs and child-session routing.
3. AgentKit function-call lifecycle handling.
4. ToolKit server metadata.

The SDK remains a thin asynchronous Python client. Public calls continue to
accept and return ordinary dictionaries, while `TypedDict`, `Literal`, and
purpose-built exception types provide static typing and discoverability.

## Compatibility Policy

This release is versioned as 0.2.0 and includes one intentional breaking
change: `AgentOSEventHandler.on_call_app` and `onCallApp` are removed and
replaced by `on_app_event` and `onAppEvent`. The obsolete `callApp` event is not
dispatched.

Existing snake_case methods and their camelCase migration aliases remain
available. New facade and low-level client methods follow the same convention.
No unrelated public API is removed or renamed.

## Public Data Model

`agentos_sdk.protocol` will define dictionary-shaped public types for the new
wire contracts. The SDK will not require callers to instantiate DTO classes.

### AppKit

- `AppBundle` adds optional `opentoolServers`.
- `OpenToolServerDeclaration` contains an app-stable `ref` and daemon package
  `name`.
- `AccessToken` adds optional `opentoolServers` registration results.
- OpenTool registration results expose `running`, `starting`, and `notFound`
  statuses. A running result has a resolved server and callable `id`; a missing
  result has the requested name; a starting result may have resolved server
  metadata but no callable ID.
- `OpenToolResolvedServer` contains `repo`, `name`, and `tag`.
- `Welcome` supports the optional effective `appGroupId`.
- `AppEvent` represents the versioned event envelope and keeps `data` generic.
- Typed event data covers provisioning success/failure and tool
  available/unavailable transitions. Unknown future `AppEvent.type` values are
  still delivered as ordinary `AppEvent` dictionaries.

Known event type constants are:

- `toolkit.provision.succeeded`
- `toolkit.provision.failed`
- `toolkit.tool.available`
- `toolkit.tool.unavailable`
- reserved `app.command.requested`

### AgentKit

Types cover history pagination, message task metadata, summary turns, token
usage, and process-history results. History statuses are `running`, `done`,
`error`, and `stopped`.

Agent messages expose `originalTaskId`; task status content may expose
`taskId`. These are type additions only: response dictionaries are passed
through without runtime remodeling.

### ToolKit

`ToolDto` covers `id`, `alias`, `host`, `port`, `status`, `serverId`, and an
optional `server`. `ToolServerDto` covers `repo`, `name`, and `tag`. Both types
permit additional gateway fields.

## AppKit Registration and Events

`register_bundle()` continues to accept a mapping. The mapping may contain:

```python
{
    "bundleId": "com.demo.app",
    "appGroupId": "com.demo.group",
    "opentoolServers": [
        {"ref": "websearch", "name": "opentool-server-websearch"},
    ],
}
```

The low-level AppKit client sends this mapping unchanged to
`POST /appkit/register` and returns the response unchanged. The facade caches a
defensive copy of the complete registration bundle alongside its auth key.
When a protected request receives a recoverable authentication failure, the
single-flight token refresh re-registers that complete bundle, including its
OpenTool declarations. A caller mutating its original nested list after
registration cannot change the cached refresh request.

`AgentOSModule.subscribe()` dispatches `welcome`, `error`, and `appEvent` SSE
events. `appEvent` JSON is passed to `on_app_event` or `onAppEvent`. Unknown SSE
event names remain errors rather than being silently discarded. Invalid JSON
or a handler exception is routed to `on_error`; normal stream completion calls
`on_done`.

Provisioning results returned synchronously from register and later AppKit
events remain separate. A declaration in `starting` state becomes callable
only after `toolkit.provision.succeeded` supplies its concrete tool ID. Clients
must stop using a tool on `toolkit.tool.unavailable` and may resume on
`toolkit.tool.available`.

## AgentKit History

The low-level and facade `history()` methods accept optional pagination.
Python facade parameters use `page` and `page_size`; the HTTP query uses `page`
and `pageSize`. As in the current API, omitting both pagination values from
`history()` omits both query fields.

Two new APIs are added:

- `history_summary()` / `historySummary()` calls
  `GET /agentkit/history/summary`, defaulting to page 1 and page size 30.
- `history_process()` / `historyProcess()` calls
  `GET /agentkit/history/process`, defaulting to page 1 and page size 50 and
  requiring `original_task_id` / `originalTaskId`.

For the two new APIs, `page` must be a positive integer and `page_size` must be
an integer from 1 through 200. Booleans are rejected even though `bool` is a
Python subclass of `int`. `original_task_id` must contain a non-whitespace
character. Invalid arguments fail before any HTTP request. All three history
APIs use the existing authenticated retry path and retry once after token
refresh.

## AgentKit Child-Session Routing

AgentKit streaming payloads may identify a child session. For `message`,
`chunk`, and `functionCall` events, the SDK passes a non-empty payload
`sessionId` to the application handler and callback endpoint. If the payload
field is absent, non-string, or empty, the root session ID passed to `chat()` is
used.

This routing rule is centralized in one helper so message, chunk, regular
function calls, and streaming function calls cannot diverge.

## Function-Call Lifecycle

A public `FunctionCallLifecycleError` identifies one of three stages:

- `function_call_parse_failed`
- `function_call_handler_failed`
- `function_call_callback_failed`

The exception exposes `stage`, `session_id`, optional `call_id`, optional
`function_name`, optional `callback_mode`, and the original exception as its
cause. Its message contains identifiers and the cause message but never copies
function-call arguments, preventing large or sensitive payloads from being
duplicated in logs.

For a regular function call:

1. Validate that the SSE JSON contains a mapping-shaped `functionCall`.
2. Invoke the application handler.
3. If the handler succeeds, post its tool return once.
4. If the handler fails, post one structured `FunctionCallHandlerError` tool
   return, then surface the handler-stage lifecycle error.
5. If either callback post fails, surface a callback-stage lifecycle error.

For a streaming function call:

1. Queue each application-emitted stream callback and await all queued posts.
2. Track whether a terminal `DONE` or `ERROR` callback was scheduled.
3. If the handler fails before scheduling a terminal callback, enqueue exactly
   one terminal `ERROR` containing the structured handler failure.
4. Prefer a callback-stage error if posting any queued callback fails;
   otherwise surface the handler-stage error.

Any lifecycle failure closes the current HTTP stream, invokes `on_error` once,
and does not invoke `on_done`. An exception raised by the application's
`on_error` callback is contained so it cannot become an unhandled task error.

The Python method remains awaitable until stream processing finishes. This
preserves the current Python API rather than copying the TypeScript background
task behavior.

## SSE Integrity

The existing parser is retained and hardened to match the wire behavior needed
by large function calls:

- UTF-8 content may be split at arbitrary byte boundaries by `httpx`.
- Multiple `data` lines are joined with a newline.
- Only the optional single leading space after `:` is removed; meaningful
  trailing spaces are preserved.
- A final event is emitted at EOF even without a terminating blank line.
- Large Unicode and HTML/JSON function-call arguments are preserved exactly.

`SseEvent` gains an optional SSE `id`, populated when the stream supplies one.

## File Responsibilities

- `agentos_sdk/protocol.py`: public dictionary types, literals, and status/event
  constants.
- `agentos_sdk/handlers.py`: application handler bases and
  `FunctionCallLifecycleError`.
- `agentos_sdk/clients/appkit.py`: AppKit register and subscribe transport.
- `agentos_sdk/clients/agentkit.py`: history routes, query serialization, and
  pagination validation.
- `agentos_sdk/clients/toolkit.py`: ToolKit response type annotations without
  runtime field filtering.
- `agentos_sdk/sdk.py`: bundle/token caching, AppKit event dispatch, authenticated
  retry, child-session routing, and function-call orchestration.
- `agentos_sdk/__init__.py`: exports intended for application use.
- `tests/test_protocol.py`: dictionary contract and public constant coverage.
- Existing client/facade/transport test modules: behavioral tests beside their
  current subjects.
- `README.md`, `README-zh_CN.md`, and `CHANGELOG.md`: usage, migration note, new
  APIs, and release history.
- `pyproject.toml`: package version 0.2.0.

## Testing Strategy

Implementation follows red-green-refactor. Each behavior is introduced by a
failing test and the smallest production change that passes it.

Coverage includes:

- Register request declarations and all three synchronous registration states.
- Defensive bundle caching and token refresh preserving declarations.
- Provisioning success/failure and tool available/unavailable AppKit events.
- Removal of `callApp` dispatch and presence of snake/camel `appEvent`
  callbacks.
- History query spelling, defaults, validation, result passthrough, and auth
  retry.
- Child-session propagation and root-session fallback for all stream event
  forms.
- Successful regular and streaming callbacks.
- Parse, application handler, and callback-post failures, including exactly one
  terminal stream error and no `on_done` after failure.
- Large function-call payloads across small and irregular SSE chunks, EOF
  dispatch, Unicode integrity, and trailing-space preservation.
- ToolKit server metadata passthrough and typing.
- Public exports and both naming styles for new methods.

Final verification runs:

```bash
.venv/bin/python -m pytest -q
.venv/bin/ruff check .
.venv/bin/python -m compileall -q agentos_sdk
```

## Documentation and Release

Both READMEs will show OpenTool declarations, registration statuses,
`on_app_event`, history summary/process usage, lifecycle errors, and ToolKit
metadata. The changelog will call out the removed `on_call_app`/`onCallApp`
callbacks and the replacement names. Package metadata advances from 0.1.0 to
0.2.0.

## Non-Goals

- Python support for the browser/mobile WebView bridge, which is specific to
  the TypeScript SDK environment.
- A persistent AppKit auto-reconnect manager or connection-status observable;
  these were not part of the four requested parity groups.
- Replacing dictionary-shaped public values with dataclasses or runtime DTOs.
- OpenTool execution or daemon bridging inside the Python SDK.
- Refactoring unrelated CronKit or ModelKit behavior.
