# Changelog

## 1.1.0 - Unreleased

- Added ModelKit decision inference: task `"decision"`, modality `"decisions"`
  and `sdk.modelkit.decision.create(...)` (`POST /modelkit/decision`), plus the
  `DecisionRequest`, `DecisionQuestion`, `DecisionResponse`, `DecisionAnswer` and
  `DecisionUsage` type declarations.
- Added app model registration: `list_app_models`, `register_app_model`,
  `update_app_model`, `unregister_app_model` and `toggle_app_model` for
  `/modelkit/app-models` (with camelCase aliases). Write calls reuse the app token
  from `register_bundle` and refresh it once on `401`. `ModelKitClient` exposes
  the same methods with an explicit `bearer_token` argument.
- Model info now reports `isAppModel` and `appBundleId` for models registered
  by apps, and `AppModel*` type declarations were added.
- Fixed models with `decisions` output being reported as `text` output.

## 1.0.0 - 2026-09-01

- Updated AgentKit for the LiteAgent SDK 0.4 gateway contract.
- Added support and coverage for recursively nested inline agents through
  `Capability.subAgentList`.
- **Breaking:** Removed the AgentKit agent CRUD methods because the corresponding
  gateway routes no longer exist.
- **Breaking:** `init_session` now requires a Capability request body and no
  longer accepts the removed `agent_id` argument.
- Removed the obsolete `agentId` field from AgentKit message type declarations.

## 0.2.0 - 2026-07-17

- **Breaking:** Updated OpenTool server identities to daemon 0.5
  `namespace` / `name` / `version` fields.
- Added public `ToolContentState` and `ToolLifecycleEventDto` types.
- Added `materializedArtifactDigest` and `contentState` ToolKit metadata.
- Added OpenTool server declarations, registration statuses, and AppKit provisioning/availability events.
- Added paginated AgentKit history, summary history, and process history APIs.
- Added child-session routing and structured function-call lifecycle errors.
- Added ToolKit server metadata types and hardened SSE parsing.
- Added automatic app registration Bearer authentication to ToolKit list and load requests.
- Added one-time app token refresh and retry for ToolKit requests that return 401 or 403.
- Added `sdk.toolkit.call()` for non-streaming tool function calls.
- Added `sdk.toolkit.stream_call()` / `streamCall()` with typed stream events and safe
  response closure after normal completion, errors, cancellation, or explicit early close.
- **Breaking:** Replaced `AgentOSEventHandler.on_call_app` / `onCallApp` with `on_app_event` / `onAppEvent`.

## 0.1.0 - 2026-06-12

- Initial public release of the AgentOS Python SDK.
- Added async clients for AgentOS, AgentKit, CronKit, ModelKit, and ToolKit APIs.
- Added facade helpers for bearer token reuse, token refresh retry, stream callbacks, and TS-style alias compatibility.
