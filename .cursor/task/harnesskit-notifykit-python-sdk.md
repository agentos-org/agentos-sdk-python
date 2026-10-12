# Context
Filename: harnesskit-notifykit-python-sdk.md
Created On: 2026-10-12
Created By: AI
Associated Protocol: RIPER-5 + Multidimensional + Agent Protocol

# Task Description
参考 `agentos-sdk-dart` 与 `agentos-sdk-ts` 中新增的 HarnessKit / NotifyKit 支持，在 `agentos-sdk-python`
中实现相同的逻辑和文档（代码、测试、README、README-zh_CN、CHANGELOG）。

# Project Overview
`agentos-sdk-python` 是 AgentOS API 的异步 Python SDK（httpx），采用「薄客户端」风格：
- `agentos_sdk/clients/*.py`：低层 kit 客户端，bearer token 作为首参显式传入，返回 dict。
- `agentos_sdk/sdk.py`：`AgentOSSDK` 门面，`*Module` 类通过 `_with_app_auth_retry` 自动附带 app token 并在 401/403 时刷新重试一次。
- `agentos_sdk/protocol.py`：`TypedDict` 类型声明（仅用于标注，运行时仍为 dict）。
- 同时提供 camelCase 别名（TS 风格）。

---
*The following sections are maintained by the AI during protocol execution*
---

# Analysis (Populated by RESEARCH mode)

## 关键发现：NotifyKit 在 Dart / TS SDK 中并不存在
- Dart：`9107947 feat(harnesskit)` 仅新增 HarnessKit（`lib/src/client/harnesskit/{dto,harnesskit_client}.dart`、`HarnessKitModule`、`test/harnesskit_test.dart`、README/CHANGELOG/example）。
- TS：`2dfe72c feat(harnesskit)`（2.1.0）仅新增 HarnessKit（`src/client/harnesskit/{dto,harnesskit_client}.ts`、`HarnessKitModule`、README/CHANGELOG）。
- 两个仓库全文检索均无 `notifykit`。NotifyKit 只存在于服务端 `agentos-api`（commit `93fa2e3 feat(notifykit)`）：
  `lib/src/controllers/notifykit/notifykit_controller.dart`、`lib/src/services/notifykit/notifykit_service.dart`、`API.md` 的 NotifyKit 章节。
- 结论：HarnessKit 按 Dart/TS 实现移植；NotifyKit 以服务端 API 为准、按 Python SDK 既有 kit 风格实现，并在最终说明里明确这一点。

## HarnessKit 参考实现要点（Dart/TS 一致的逻辑）
- 全部走 `/harnesskit/*`，bearer 必须是 AppKit token；门面层用 `withAppAuthRetry` 包装。
- 端点：`GET /healthz`、`GET|POST /v1/runtime/harness-engine`（POST body `{engine}`）、
  `GET /v1/threads`（取 `threads`，缺失返回 `[]`）、`GET|PATCH|DELETE /v1/threads/{id}`（PATCH body `{title}`）、
  `POST /v1/threads/{id}/runs`（body 合并 `threadId`）、`POST /v1/threads/{id}/commands`（body 合并 `threadId`）、
  `GET /v1/threads/{id}/events`（query `afterSequence` 默认 0、可选 `runId`；`accept: text/event-stream`）、
  `GET /v1/runs/{id}/result`、`GET /v1/ops/snapshot`。
- `submitCommand`：被拒绝的命令以 HTTP 400 + 回执体返回（含 `commandId`、`status` 字符串），应作为正常回执返回，其它错误照常抛出。
- `events`：`afterSequence` 必须为非负整数；逐条解析 SSE `data` 为 JSON，空 data 跳过，解析失败抛带事件名的错误。
- 通用 `request` / `requestStream`（TS 门面公开）：路径必须是相对路径；拒绝带 scheme 的 URL；剥离 `/harnesskit` 前缀后再统一加前缀；
  拒绝 `.`/`..` 段（含百分号解码后）与非法 URL 编码；调用方传入的 `authorization` 头被丢弃，强制使用 `Bearer <token>`。
- DTO 保持开放 JSON 形状（Dart `extra` / TS 索引签名），新增字段原样透传。
- 版本/文档：Dart 0.8.0→0.9.0、TS 2.0.0→2.1.0；README 增加功能项、模块表行、`HarnessKitModule` 方法表和示例；中英文 README 同步；CHANGELOG 新增条目。
- 服务端 Harness API（`agentos/vendor/agentos-harness/API.md`）：运行时引擎控制与 `ops/snapshot` 仅内置 Harness App 可用，
  其它 App 在网关得到 403 `harness_host_access_forbidden`；`/ops/snapshot` 在引擎不支持时返回 501；SSE 流以 `: harness-events` 注释开头。

## NotifyKit 服务端契约（agentos-api）
- `POST /notifykit/notifications`，Bearer 为 AppKit token；body 仅 `eventType`、`title`、`message`、可选 `subjectId`。
- 响应 `{"accepted": true, "notification": {id, source, sourceType, eventType, category, title, message, level, createdAt, updatedAt, count, subjectId?}}`。
- 错误：401 token 无效；400 `{"error": msg}`（JSON 非法、`eventType` 非小写点分名、title ≤180/message ≤4000/subjectId ≤256 超限或含控制字符）；
  429 `{"error", "retryAfterSeconds"}` + `retry-after` 头（每 App 每分钟 30 条）。
- 平台自行决定 level/category/分组/去重，App 不能提供优先级等字段。

## Python SDK 现状
- 工作区干净，HEAD `e91b5b3`（ModelKit decision / app models 已提交）；`pyproject.toml` 版本 `1.1.0`，CHANGELOG 已有 `1.1.0 - Unreleased`。
- 现有流式模式：`ApiClient.request_stream` 打开 SSE 并在 HTTP 错误时抛 `ApiError`；`iter_sse` 负责解析并关闭 response；
  `ToolKitModule._stream_call` 通过 `_with_app_auth_retry` 打开流后再迭代并在 `finally` 中关闭。
- 门面方法普遍使用 keyword-only 参数（如 `cron_id=`、`transfer_id=`、`request=`），并提供 camelCase 别名。
- 环境：仓库无 `.venv`，系统 Python 3.10 未安装 httpx/pytest/ruff/mypy，需要在 `.venv`（已被 `.gitignore`）中安装 dev 依赖验证。
- `tests/typecheck/*.py` 通过 mypy（`warn_unused_ignores`）验证公共类型。

# Proposed Solution (Populated by INNOVATE mode)

方案 A（采用）：dict + TypedDict 的薄客户端。
- 与 `cronkit` / `modelkit` / `toolkit` 一致：请求为 `Mapping[str, Any]`，响应为 dict，`protocol.py` 提供 `TypedDict` 仅用于标注。
- 优点：开放 JSON 形状天然成立（额外字段原样透传），无需维护 from_json/to_json；与现有风格一致。
- 缺点：TypedDict 不能静态表达「额外字段」，README 中说明运行时透传。

方案 B：像 Dart 一样使用 dataclass DTO（`from_json` / `to_json` / `extra`）。
- 优点：与 Dart 对象模型一一对应。缺点：与 Python SDK 其余 kit 风格割裂、引入大量样板代码。放弃。

方案 C：HarnessKit 仅提供通用 `request`，不提供具名方法。放弃，因为 Dart/TS 均提供完整具名方法。

事件流形态：
- Dart/TS 的 `events` 先 `await` 打开连接再返回流；Python 现有流式 API（`stream_peers`、`stream_progress`、`chat.create_stream`、`toolkit.stream_call`）都是直接 `async for` 使用。
- 采用：`events(...)` 为同步函数，立即校验 `after_sequence`，返回异步生成器；首次迭代时通过 `_with_app_auth_retry` 打开连接（401/403 刷新重试一次）、逐条解析并在 `finally` 中关闭 response，早停调用 `aclose()` 即可释放连接。

NotifyKit：`clients/notifykit.py` 的 `NotifyKitClient.publish(bearer_token, request)` + 门面 `sdk.notifykit.publish(request=...)`；
不在客户端裁剪字段（与其它 kit 一致地透传），429 / 400 通过现有 `ApiError`（`status`、`data`）暴露，不新增异常类型。

加固（相对参考实现的小幅增强，已在计划中显式列出）：对路径参数 ID（threadId/runId）拒绝空字符串与 `.`/`..`，
因为 `urllib.parse.quote` 不会编码点号，`..` 会被 URL 合并成上级路径。

# Implementation Plan (Generated by PLAN mode)

[Change Plan]
- File: `agentos_sdk/protocol.py`
  - 新增 HarnessKit TypedDict：`HarnessKitEngineId`(=str)、`HarnessKitHealth`、`HarnessKitRuntimeInfo`、`HarnessKitEngineSwitchResult`、
    `HarnessKitThreadMessage`、`HarnessKitThreadSnapshot`、`HarnessKitThreadRenameResult`、`HarnessKitThreadDeleteResult`、
    `HarnessKitLlmConfig`、`HarnessKitRunRequest`、`HarnessKitRunAccepted`、`HarnessKitCommand`、`HarnessKitCommandReceipt`、
    `HarnessKitEvent`、`HarnessKitRunError`、`HarnessKitRunUsage`、`HarnessKitRunResult`、`HarnessKitOperationalSnapshot`。
  - 新增 NotifyKit 类型：`NotifyKitLevel`、`NotifyKitEvent`、`NotifyKitNotification`、`NotifyKitPublishResult`。
- File: `agentos_sdk/clients/harnesskit.py`（新）
  - `HarnessKitClient`：`health`、`get_runtime`、`switch_engine`、`list_threads`、`get_thread`、`rename_thread`、`delete_thread`、
    `start_run`、`submit_command`、`open_events`、`events`、`get_run_result`、`get_operational_snapshot`、`request`、`request_stream` + camelCase 别名。
  - 模块级：`validate_after_sequence`、`iter_harness_events`、`_to_gateway_path`、`_segment`、`_auth_headers`、`_is_command_receipt`。
- File: `agentos_sdk/clients/notifykit.py`（新）：`NotifyKitClient.publish`。
- File: `agentos_sdk/clients/__init__.py`：导出 `HarnessKitClient`、`NotifyKitClient`。
- File: `agentos_sdk/sdk.py`
  - `AgentOSSDK.__init__`：新增 `self.harnessKit`、`self.notifyKit`（低层）与 `self.harnesskit`、`self.notifykit`（门面）。
  - 新增 `HarnessKitModule`、`NotifyKitModule`。
- File: `agentos_sdk/__init__.py`：导出新增类型。
- File: `tests/test_harnesskit.py`、`tests/test_notifykit.py`（新）：见下方测试清单。
- File: `tests/typecheck/harnesskit_usage.py`、`tests/typecheck/notifykit_usage.py`（新）。
- File: `README.md`、`README-zh_CN.md`：简介、Token Handling、HarnessKit/NotifyKit 章节、Direct Clients。
- File: `CHANGELOG.md`：在 `1.1.0 - Unreleased` 下新增条目。
- File: `pyproject.toml`：keywords 增加 `harnesskit`、`notifykit`（版本保持 1.1.0，尚未发布）。

测试清单：
- HarnessKit client：路径/方法/鉴权头；switch/rename/start_run/submit_command 请求体（`threadId` 覆盖、额外字段保留）；
  `list_threads` 缺失 `threads` → `[]`；ID 路径编码；空/`..` ID 拒绝；拒绝命令回执（400）返回、非回执错误抛出；
  `events` query/accept 头、注释行与空 data 跳过、非法 JSON/非对象抛 `ValueError`、`after_sequence` 校验（负数/非整数/bool）；早停关闭 response；
  `request` 路径规范化与拒绝规则、强制覆盖 `authorization` 头、query 保留。
- HarnessKit 门面：使用 AppKit token（路径序列 + `Bearer token-1`）；401 后刷新并重试（`token-2`）；未注册时 `RuntimeError` 且无请求；
  拒绝回执；`events` 续传/过滤 runId 且打开时 401 刷新重试；camelCase 别名。
- NotifyKit：client/门面请求体与鉴权头；响应透传；401 刷新重试；未注册 `RuntimeError`；429 `ApiError`（`status`、`data["retryAfterSeconds"]`）；400 `ApiError`。

Implementation Checklist:
1. 在 `protocol.py` 新增 HarnessKit 与 NotifyKit 类型声明。
2. 新建 `clients/harnesskit.py`（`HarnessKitClient` 与辅助函数）。
3. 新建 `clients/notifykit.py`（`NotifyKitClient`）。
4. 更新 `clients/__init__.py` 导出。
5. 在 `sdk.py` 接入低层客户端并新增 `HarnessKitModule`、`NotifyKitModule`。
6. 更新 `agentos_sdk/__init__.py` 导出。
7. 新建 `tests/test_harnesskit.py`。
8. 新建 `tests/test_notifykit.py`。
9. 新建 `tests/typecheck/harnesskit_usage.py`、`notifykit_usage.py`。
10. 更新 `README.md`。
11. 更新 `README-zh_CN.md`。
12. 更新 `CHANGELOG.md` 与 `pyproject.toml` keywords。
13. 创建 `.venv` 安装 dev 依赖，运行 `compileall`、`pytest`、`ruff`、`mypy`（含 `tests/typecheck`），修复问题。

# Current Execution Step (Updated by EXECUTE mode when starting a step)
> 全部完成（1–13），已进入 REVIEW。

# Task Progress (Appended by EXECUTE mode after each step completion)
* 2026-10-12
  * Step: 13（前置）创建 `.venv` 并建立基线
  * Modifications: 无源码改动；`.venv` 已被 `.gitignore` 忽略
  * Change Summary: 基线为 70 个 pytest 通过、mypy 干净、ruff 23 条存量问题（新版 ruff 导致）
  * Blockers: None
  * Status: 自动继续
* 2026-10-12
  * Step: 1–4 类型与客户端
  * Modifications: `protocol.py`（HarnessKit/NotifyKit TypedDict）、`clients/harnesskit.py`、`clients/notifykit.py`、`clients/__init__.py`
  * Change Summary: HarnessKitClient 全部端点 + SSE 事件流 + 通用 request/request_stream；NotifyKitClient.publish
  * Blockers: None
  * Status: 自动继续
* 2026-10-12
  * Step: 5–6 门面与导出
  * Modifications: `sdk.py`（`harnessKit`/`notifyKit`/`harnesskit`/`notifykit`、`HarnessKitModule`、`NotifyKitModule`）、`agentos_sdk/__init__.py`
  * Change Summary: 门面方法 keyword-only、camelCase 别名；`events()` 同步校验、延迟连接、401/403 刷新重试
  * Minor deviation: `clients/__init__.py` 中的导出在工作区被还原，已按步骤 4 补回，并新增包级导出守护测试
  * Blockers: None
  * Status: 自动继续
* 2026-10-12
  * Step: 7–9 测试与类型检查
  * Modifications: `tests/test_harnesskit.py`、`tests/test_notifykit.py`、`tests/typecheck/harnesskit_usage.py`、`tests/typecheck/notifykit_usage.py`、`tests/test_transport.py`
  * Change Summary: 覆盖路径/鉴权/请求体/拒绝回执/事件流/早停关闭/路径安全/门面刷新重试/包级导出
  * Deviation（测试发现的真实缺陷，已修复并记录）: httpx 的 `params={}` 会清掉 URL 自带 query，导致 `request("/v1/threads?limit=2")` 静默丢参。
    修复：`transport.py` 新增 `_request_params`（无显式 query 时不传 params）；`harnesskit.py` 新增 `_gateway_target`（路径 query 与显式 query 合并，显式同名键优先，与 TS `searchParams.set` 语义一致）；`test_transport.py` 增加回归测试
  * Blockers: None
  * Status: 自动继续
* 2026-10-12
  * Step: 10–12 文档与元数据
  * Modifications: `README.md`、`README-zh_CN.md`（HarnessKit、NotifyKit 章节，Token Handling，Direct Clients）、`CHANGELOG.md`（1.1.0 Unreleased）、`pyproject.toml`（keywords）
  * Change Summary: 文档示例的 Python 代码块均已用 `compile()` 语法校验
  * Blockers: None
  * Status: 自动继续
* 2026-10-12
  * Step: 13 最终验证
  * Modifications: 无新增；修复 ruff 新增项（`__init__.py` import 排序、`TRY004` 加原因说明的 noqa、测试中的 `PLR0402`/`B015`）
  * Change Summary: `compileall` 通过；`pytest` 154 个通过；`mypy`（含 `tests/typecheck`）无问题；`ruff` 与基线完全一致（仅 23 条存量，忽略行号后逐条相同）
  * Blockers: None
  * Status: 自动继续

# Final Review (Populated by REVIEW mode)
对照最终计划逐项核对：

1. `protocol.py` 类型：已完成。偏离：`HarnessKitEngineSwitchResult.engine` 设为 `NotRequired`（服务端在 `failed` 时可能不返回）。
2. `clients/harnesskit.py`：已完成，计划内的函数均存在，并新增 `_decode_segment`、`_gateway_target` 两个辅助函数。
3. `clients/notifykit.py`、`clients/__init__.py`：已完成。
4. `sdk.py` / `agentos_sdk/__init__.py`：已完成。
5. 测试与类型检查：已完成，覆盖计划清单全部条目，另增早停关闭、query 合并、包级导出等用例。
6. README / README-zh_CN / CHANGELOG / pyproject：已完成。

相对计划的已报告偏离（均已在上方进度中记录）：
- 修复了测试发现的 query 丢失缺陷（`transport.py` 的 `_request_params` 是对共享传输层的一处小改动，行为仅变为"路径自带 query 不再被丢弃"）。
- NotifyKit 在 Dart/TS 中并不存在，实现依据为 `agentos-api` 的控制器、服务与 `API.md`。
- 路径参数 ID 加固（拒绝空串与 `.`/`..`），为计划中显式列出的增强。

未执行 `git commit`（遵守用户规则）。工作区文件已处于暂存状态，非本次操作所致。

Implementation matches the final plan, with the deviations listed above all reported.
