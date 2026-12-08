# Changelog

## 4.1.0

- Register an app-owned OpenTool on a loopback gateway with
  `sdk.agentos.register_opentool()` after each AppKit welcome event. The
  explicit-token client exposes the same operation as `sdk.appKit.register_opentool()`.
- Use `generate_open_tool_callback_key()` to create a key for each subscription
  and `compute_open_tool_proof()` to answer the gateway's callback challenge.

## 4.0.0

- **Breaking change.** `list_models()` and `list_app_models()` expose
  `modelEndpoints`, a list of endpoint paths. The SDK converts a legacy
  `endpointProtocol` response field to a single-item `modelEndpoints` list.
- **Breaking change.** Pass a `modelEndpoints` list to `register_app_model()`.
  Use the same field in `update_app_model()` when changing endpoints.

## 3.0.0

- **Breaking change.** Include `baseUrl` and `endpointProtocol` alongside
  `name` in the request to `register_app_model`. Use `AppModelRegistration`
  for registration and `AppModelUpdate` for partial updates. Both request
  types accept optional `adapterSettings`.
- Model and app model listings recognize the `image`, `video`, and `music`
  task values. When the gateway supplies them, `list_models()` returns
  `endpointProtocol` and `provider`, and `list_app_models()` returns
  `endpointProtocol`.

## 2.0.0

- **Breaking:** Nearby discovery is device-level. Removed `register` and
  `unregister` from `DiscoveryKitClient` and the authenticated
  `sdk.discoverykit` facade. Apps can query nearby devices and the current
  device, and watch discovery events without registering.
- **Breaking:** Incoming nearby transfers are handled by the receiving device's
  built-in UI. Removed `respond`, `receive_stream`, `set_policy`, `get_policy`,
  `get_history`, `delete_history`, and `clear_history` from `TransferKitClient`
  and the authenticated `sdk.transferkit` facade, including their camelCase
  aliases. Apps can send files and track or cancel their own transfers.
- **Breaking:** Model info now takes the billing fields of the AgentOS server's
  model list as they are: `billingType` (`ModelBillingType`: `"free"`,
  `"in plan"`, `"pay as you go"` or `"benefit card"`), `cardName` (the benefit
  card, only for `"benefit card"`; it is the only identifier of a card) and
  `planNameZh` / `planNameEn` (the plan, only for `"free"` and `"in plan"`).
  The old `billingType` values `"plan"` and `"payAsYouGo"` are no longer
  understood, and `isBenefitCard`, `benefitCardId` and `benefitCardName` are
  removed: use `billingType == "benefit card"` and `cardName`. A benefit card
  model still keeps `source` `"platform"` and its plain `name` / `alias`.

## 1.1.1

- Added HarnessKit private App tool registration with `register_private_tools`
  and `registerPrivateTools` on both the authenticated facade and explicit-token
  client. Added registration, result and tool policy type declarations.
- Preserve the current AppKit token when HarnessKit returns
  `harness_host_access_forbidden` for a restricted action.
- Added `billingType` (`ModelBillingType`: `"free"`, `"plan"` or `"payAsYouGo"`) to
  model info for system models that are not benefit card models. It is omitted for
  benefit card, local, custom and app models, and on gateways that predate the
  field; blank and unknown values are dropped. Pickers can mark each type with a
  badge.
- Added `isBenefitCard`, `benefitCardId` and `benefitCardName` to model info for
  the models a benefit card serves. A card model keeps `source` `"platform"` and
  its plain `name` / `alias`; the same model can be listed once for the plan and
  once per card, and only `id` and the card fields tell them apart. Group card
  models one group per card (for example `Remote · System · {benefitCardName}`,
  falling back to `benefitCardId`). The fields are omitted for other models and
  on gateways that predate them; blank values are dropped.
- Added `maxOutputTokens` (the maximum number of tokens a model can generate in
  one response, the platform's `maxTokens`) to model info and app model
  records/requests, next to `contextWindowSize`. It is omitted when the gateway
  does not report it; the `AppModel*` type declarations include it.
- Model info now reports `source` (`ModelSource`: `"local"` / `"platform"` /
  `"custom"` / `"app"`), the gateway's mutually exclusive model origin, and
  `appName` for app models. Group and label models by `source` (for example
  `App · {appName}`) instead of combining `isRemote` / `isCustom` /
  `isAppModel`. `source` is always present: it is derived from those flags with
  the gateway's rules when the gateway predates `source` or reports an unknown
  value. `appName` is only present when the gateway reports a non-blank one.
  The `ModelSource` type declaration was added.
- **Breaking:** The gateway generates app model IDs. `AppModelRegistration` takes
  no `id`; the gateway derives a 12-character hashid from the app's bundle ID and
  the model `name` and returns it as `AppModelWriteResult["id"]`. Store it: it is the
  `model_id` of `update_app_model` / `unregister_app_model` /
  `toggle_app_model` (looked up only among the calling app's models, otherwise
  `404`) and the `model` of requests. `AppModel["id"]` and the model `id` in
  `list_models()` report the same value. A model's `name` is unique within its
  app: registering an existing `name` replaces that model and keeps its id
  (`updated` is true), and renaming through `update_app_model` keeps the id.
  `409` means the id derived from `name` is still held by a renamed model of the
  same app, or `update_app_model` renames a model to a `name` another model of
  the app already uses.

## 1.1.0

- Added HarnessKit support for the authenticated `/harnesskit/*` Gateway routes:
  `sdk.harnesskit` (with `health`, `get_runtime`, `switch_engine`,
  `list_threads`, `get_thread`, `rename_thread`, `delete_thread`, `start_run`,
  `submit_command`, `events`, `get_run_result`, `get_operational_snapshot`,
  `request` and `request_stream`, plus camelCase aliases) and the explicit-token
  `HarnessKitClient` (`sdk.harnessKit`). Calls use the app token from
  `register_bundle` and refresh it once on `401`/`403`. `events()` is a
  resumable SSE stream (`after_sequence`, `run_id`) that releases its connection
  when finished or closed. Rejected commands (HTTP `400` with a receipt body) are
  returned as receipts. Thread/run IDs and `request()` paths are validated so
  they cannot escape the Harness API root. The `HarnessKit*` type declarations
  were added.
- Added NotifyKit support: `sdk.notifykit.publish(request=...)` and the
  explicit-token `NotifyKitClient` (`sdk.notifyKit`) for
  `POST /notifykit/notifications`, with `NotifyKitEvent`, `NotifyKitNotification`,
  `NotifyKitPublishResult` and `NotifyKitLevel` type declarations. Invalid events
  and rate limits (`retryAfterSeconds`) surface as `ApiError`.
- Fixed a query string already present in a request path being dropped when no
  `query` argument was given.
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
