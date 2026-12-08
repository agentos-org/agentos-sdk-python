# AgentOS Python SDK

AgentOS API 的异步 Python SDK。这个包是 AgentOS HTTP 与 SSE 端点之上的薄客户端，只包含少量兼容层：Bearer Token 管理、流式回调分发、Pythonic 方法名、请求默认值和常用 TS 风格别名。

## 安装

```bash
pip install agentos-sdk-python
```

本地开发：

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e ".[dev]"
```

## 快速开始

```python
from agentos_sdk import AgentOSSDK


async def main():
    async with AgentOSSDK(base_url="http://localhost:8888") as sdk:
        version = await sdk.agentos.get_version()
        print(version)

        registration = await sdk.agentos.register_bundle(
            {
                "bundleId": "com.demo.app",
                "appGroupId": "com.demo.group",
                "opentoolServers": [
                    {"ref": "websearch", "name": "opentool-server-websearch"}
                ],
            }
        )
        print(registration.get("opentoolServers", []))

        tasks = await sdk.cronkit.list_tasks(limit=10)
        print(tasks)
```

SDK 默认使用 snake_case 方法名，同时为常用迁移场景提供 camelCase 别名，例如 `registerBundle`、`listTasks`、`chatSimple`、`listModels`、`loadTool`、`getPeers` 和 `listTransfers`。

## 传输层

SDK 使用 `httpx.AsyncClient`，默认网关地址是 `http://localhost:8888`。

```python
from agentos_sdk import AgentOSSDK

sdk = AgentOSSDK(
    base_url="http://localhost:8888",
    connect_timeout=5.0,
    receive_timeout=10.0,
)
```

推荐使用 `async with AgentOSSDK(...)`，或在结束时调用 `await sdk.aclose()`。

## Token 处理

`sdk.agentos.register_bundle(...)` 会保存当前 app token。`sdk.agentkit`、`sdk.cronkit`、`sdk.authkit`、`sdk.discoverykit`、`sdk.transferkit`、`sdk.harnesskit` 和 `sdk.notifykit` 下的受保护 facade 方法会自动使用该 token。

如果请求遇到 HTTP `401`、HTTP `403`，或响应文本包含可识别的 token 失效信息，SDK 会使用同一个 bundle 重新注册一次，并重试当前请求一次。SDK 会保存 bundle 的防御性副本，因此刷新 token 时会保留原始 `opentoolServers` 声明。

## AgentOS 事件

```python
from agentos_sdk import AgentOSEventHandler, AgentOSSDK


class Handler(AgentOSEventHandler):
    async def on_welcome(self, welcome):
        print("welcome", welcome)

    async def on_app_event(self, event):
        if event["type"] == "toolkit.provision.succeeded":
            print("tool ready", event["data"]["ref"], event["data"]["id"])
        elif event["type"] == "toolkit.provision.failed":
            print("tool failed", event["data"]["error"])

    async def on_done(self):
        print("subscription ended")

    async def on_error(self, error):
        raise error


async with AgentOSSDK() as sdk:
    await sdk.agentos.register_bundle(
        {
            "bundleId": "com.demo.app",
            "opentoolServers": [
                {"ref": "websearch", "name": "opentool-server-websearch"}
            ],
        }
    )
    await sdk.agentos.subscribe(Handler())
```

注册状态包括 `running`、`starting` 和 `notFound`，只有 `running` 会返回可调用的 tool `id`。`starting` 声明需要等到 `toolkit.provision.succeeded` 才能调用；收到 `toolkit.tool.unavailable` 后应暂停使用，直到 `toolkit.tool.available`。

0.2.0 已移除 `on_call_app` / `onCallApp`，请改用 `on_app_event` / `onAppEvent`。

## 注册 App 自有的 OpenTool

在 Windows 或 macOS 的原生 App 进程中，将 HTTP/1.1 服务绑定到 `127.0.0.1`，端口填 `0` 让系统分配。连接可信的本机 Gateway，注册 bundle 并订阅 AppKit SSE。在每次 `on_welcome` 回调中执行以下代码。`listener` 代表 App 已启动的 HTTP 服务，其 `port` 是实际监听端口。

```python
key = generate_open_tool_callback_key()
listener.callback_key = key
result = await sdk.agentos.register_open_tool({
    "bundleId": welcome["bundleId"], "name": "Status", "version": "1.0.0",
    "port": listener.port, "callbackKey": key,
    "rpc": {"protocol": "opentool", "version": 2, "discovery": "runtime"},
})
```

`sdk.agentos.register_open_tool` 用该订阅的 Bearer 调用 `POST /appkit/opentool/register`，成功返回 `toolId`。已有函数授权时，调用方可通过常规 ToolKit 接口使用它。`opentoolServers` 继续用于声明 Daemon 管理的依赖。

在回调服务的 `HEAD /opentool/version` 中读取 `X-AgentOS-Challenge`，用 `compute_open_tool_proof(key, challenge)` 计算 `X-AgentOS-Proof`，返回 HTTP 204 并保持连接。后续同一连接上的 `/version`、`/load`、`/call`、`/streamCall`（均相对于 `/opentool`）必须验证 `Authorization: Bearer <callbackKey>`。HTTP 服务需要支持分块传输的请求体。订阅关闭、App 退出或注册失败时停用密钥。重连后生成新密钥并重新注册。密钥仅保存在内存中。

## AgentKit

```python
from agentos_sdk import AgentMessageHandler, AgentOSSDK, ToolReturn


class ChatHandler(AgentMessageHandler):
    async def on_message(self, session_id, message):
        print("message", session_id, message)

    async def on_chunk(self, session_id, chunk):
        print("chunk", session_id, chunk)

    async def on_function_call(self, session_id, function_call):
        return ToolReturn(function_call["id"], {"ok": True})

    async def on_done(self):
        print("done")

    async def on_error(self, error):
        raise error


async with AgentOSSDK() as sdk:
    await sdk.agentos.register_bundle({"bundleId": "com.demo.app"})
    session = await sdk.agentkit.init_session(
        capability={"systemPrompt": "你是一个乐于助人的助手。"}
    )
    await sdk.agentkit.chat(
        session,
        {"content": [{"type": "text", "message": "Hello"}]},
        ChatHandler(),
    )
```

可以先加载会话摘要，再按需加载过程消息：

```python
summaries = await sdk.agentkit.history_summary(session_id=session["sessionId"])
messages = await sdk.agentkit.history_process(
    session_id=session["sessionId"],
    original_task_id=summaries[0]["originalTaskId"],
)
```

`history_summary` 默认第 1 页、每页 30 条；`history_process` 默认第 1 页、每页 50 条。每页数量必须在 1–200 之间。camelCase 调用方式为 `historySummary(sessionId=...)` 和 `historyProcess(sessionId=..., originalTaskId=...)`。

message、chunk 和 function-call handler 会优先收到事件中的子 `sessionId`，缺失时回退到根 session。function-call 错误会通过 `FunctionCallLifecycleError` 传给 `on_error`，其 `stage` 为 `function_call_parse_failed`、`function_call_handler_failed` 或 `function_call_callback_failed`。

AgentKit 1.0.0 对齐了仅以 session 为中心的网关契约。Agent CRUD 方法和
`init_session(agent_id=...)` 调用方式已移除。子智能体应通过
`Capability.subAgentList` 内联定义：

```python
session = await sdk.agentkit.init_session(
    capability={
        "systemPrompt": "协调任务。",
        "subAgentList": [
            {
                "name": "researcher",
                "capability": {"systemPrompt": "研究用户指定的主题。"},
            }
        ],
    }
)
```

AgentKit facade 包含 `init_session`、`init_simple`、`chat`、`chat_simple`、
`history`、`history_summary`、`history_process`、`stop`、`clear`、`callback`
和 `stream_callback`。

## CronKit

```python
async with AgentOSSDK() as sdk:
    await sdk.agentos.register_bundle({"bundleId": "com.demo.app"})
    task = await sdk.cronkit.create_task(
        request={
            "name": "Daily summary",
            "schedule": "0 9 * * *",
            "spec": {
                "systemPrompt": "You are a scheduled agent.",
                "content": [{"type": "text", "message": "Summarize today."}],
            },
        }
    )
    await sdk.cronkit.run_task_now(cron_id=task["cronId"])
```

CronKit 创建任务时会默认设置 `concurrency="skipIfRunning"`、`enabled=True` 和 `spec.timeoutSeconds=3600`。

## ModelKit

```python
async with AgentOSSDK() as sdk:
    models = await sdk.modelkit.list_models()
    chat_models = await sdk.modelkit.list_models_by_task("chat")
    print(models[0]["capabilities"]["reasoning"])

    completion = await sdk.modelkit.chat.create(
        {
            "model": "qwen3-1.7b",
            "messages": [{"role": "user", "content": "Hello"}],
            "maxTokens": 128,
        }
    )

    async for chunk in sdk.modelkit.chat.create_stream(
        {"model": "qwen3-1.7b", "messages": [{"role": "user", "content": "Stream"}]}
    ):
        print(chunk)
```

规范化后的模型能力包含 `vision`、`tool_call`、`stream` 和 `reasoning`
布尔字段。`reasoning` 只使用服务端返回的 `capabilities.reasoning`，字段缺失时
默认为 `False`。

每个模型还带有 `source`（`ModelSource`），表示模型互斥的来源。请按它分组/打标签，
而不要再组合 `isRemote` / `isCustom` / `isAppModel` 自行推导：

| `source` | 含义 | 建议分组 |
| --- | --- | --- |
| `"local"` | 在本机运行 | 本地模型 |
| `"platform"` | AgentOS 平台提供的远端模型 | 平台模型，另为每张权益卡单独分组 `远端 · 系统 · {cardName}`（见下） |
| `"custom"` | 用户自行配置的远端模型 | 自定义模型 |
| `"app"` | 第三方 app 注册的模型 | `App · {appName}`（每个 app 一组） |

```python
groups: dict[str, list[dict]] = {}
for model in await sdk.modelkit.list_models():
    if model["source"] == "app":
        title = f"App · {model.get('appName') or model.get('appBundleId')}"
    else:
        title = model["source"]
    groups.setdefault(title, []).append(model)
```

app 模型还会带有 `appBundleId` 与 `appName`（app 的可读名称，用作分组标题；
`appName` 仅在网关返回时才有值，缺失时请回退到 `appBundleId`）。对于尚未提供
`source` 的旧网关，或 `source` 为未知值时，会按网关的规则由旧布尔字段推导。

平台模型还带有 AgentOS 服务端模型列表里的计费字段，名称与取值都与服务端一致：`billingType`
（`"free"`、`"in plan"`、`"pay as you go"` 或 `"benefit card"`）、`cardName`（权益卡名称，仅
`"benefit card"` 带有）以及 `planNameZh` / `planNameEn`（套餐名称，仅 `"free"` 与 `"in plan"` 带有）。
未知时，以及本地、自定义和 App 模型，均不包含这些键。

由权益卡提供的模型仍保持 `source` 为 `"platform"` 与原样的 `name` / `alias`。同一个模型可能在套餐
和每张权益卡下各出现一次，请用 `id`、`billingType` 或 `cardName` 区分。`cardName` 是权益卡的唯一标识：
请让每张权益卡按其名称各自成组，并为每种计费类型加一个小标识：

```python
def system_group_title(model: dict) -> str:
    if model.get("billingType") == "benefit card":
        return f"远端 · 系统 · {model.get('cardName') or '权益卡'}"
    return "远端 · 系统"
```

模型字典还会带有 `contextWindowSize` 与 `maxOutputTokens`（模型单次响应最多可生成的
token 数）；`maxOutputTokens` 仅在网关返回时才存在。只有 chat 模型才会返回
`maxOutputTokens`（embedding、ASR、TTS、decision 模型不生成文本，不包含该键）；返回了
`contextWindowSize` 的 chat 模型一定会返回 `maxOutputTokens`，模型自身没有该值时与
`contextWindowSize` 相同。App 注册模型时可同时设置两者
（`register_app_model(request={"name": ..., "baseUrl": ..., "modelEndpoints": ..., "contextWindowSize": 32768,
"maxOutputTokens": 4096})`）；app 模型记录会原样返回，`update_app_model` 也可以修改。

ModelKit 还支持：

- `sdk.modelkit.embedding.create(...)`
- `sdk.modelkit.asr.transcribe(...)`
- `sdk.modelkit.tts.synthesize(...)`
- `sdk.modelkit.tts.list_voices()`
- `sdk.modelkit.decision.create(...)`：带类型问题的 decision 推理，见下文
- `sdk.modelkit.list_app_models()` 及 app model 注册相关方法，见下文

### Decision

Decision 模型（task 为 `"decision"`，由 llama.cpp `/v1/systemone` 提供）不生成
文本，而是针对给定的 `state`，对带类型问题的选项打分。`POST /modelkit/decision`
不需要 app token。

```python
async with AgentOSSDK() as sdk:
    decision_models = await sdk.modelkit.list_models_by_task("decision")

    response = await sdk.modelkit.decision.create(
        {
            "model": decision_models[0]["name"],  # 可选，缺省时由网关选择默认模型
            "state": {"text": "我的订单迟迟不到，太让人生气了！"},
            "questions": {
                # 单选（选项 -> 描述）
                "route": {
                    "type": "choice",
                    "instructions": "应该交给哪个团队处理？",
                    "criteria": {
                        "billing": "支付与发票",
                        "support": "商品或物流问题",
                    },
                },
                # 有序评分，2-10 个等级描述
                "urgency": {
                    "type": "score",
                    "instructions": "这件事有多紧急？",
                    "criteria": ["低", "中", "高"],
                },
                # 是/否判断，"criteria"（{"true": ..., "false": ...}）可选
                "angry": {"type": "noul", "instructions": "用户是否生气了？"},
            },
            # "images": ["data:image/png;base64,..."],  # 支持图片输入的模型可用
        }
    )

    route = response["answers"]["route"]
    print(route["choice"], route["confidence"])
    print(response["answers"]["urgency"]["score"], response["answers"]["angry"]["noul"])
    print(response["usage"]["input_tokens"], response["usage"]["output_tokens"])
```

响应按服务端原样返回（使用 wire 字段名）。每个答案包含与问题 `type` 对应的字段
（`choice` + `confidence`、`score` 或 `noul`）；`probabilities` 和 `legend` 原样透传。
`agentos_sdk` 导出了 `DecisionRequest`、`DecisionQuestion`、`DecisionResponse`
等 `TypedDict` 定义，可用于类型标注。

### App model

App 可以把自己的模型注册到网关。注册后的模型会出现在 `list_models()` /
`list_models_by_task()` 中，并带有 `source: "app"`、`isAppModel: True`、所属的
`appBundleId` 与 `appName`。

模型 id 不需要你指定：网关会根据你的 bundle ID 与模型 `name` 生成 12 位 hashid，并在
注册成功时返回。`list_models()` 与 `list_app_models()` 里的模型 `id` 就是这个值。请
保存它：维护模型（`update_app_model` / `toggle_app_model` / `unregister_app_model`）
和请求的 `model` 都用它来精准指向你的模型。`name` 在你的 app 内唯一；不同 app 可以使用
相同的 `name`，得到的 id 不同。

```python
async with AgentOSSDK() as sdk:
    await sdk.agentos.register_bundle({"bundleId": "com.example.app"})

    # 注册（或替换）模型，必填字段为 `name`、`baseUrl` 和 `modelEndpoints`。
    result = await sdk.modelkit.register_app_model(
        request={
            "name": "my-router",
            "task": "decision",
            "modelEndpoints": ["/v1/systemone"],
            "baseUrl": "http://127.0.0.1:9000",
            "apiKey": "upstream-secret",  # 由服务端保存，不会再返回
        }
    )
    model_id = result["id"]  # 例如 "6f78dcce6717"：用它维护模型，或作为请求的 `model`
    print(result.get("updated"))  # 替换了该 app 已有的同名模型时为 True

    # 局部更新：未设置的字段保持不变。
    await sdk.modelkit.update_app_model(
        model_id=model_id, request={"description": "分流客服工单"}
    )

    # 启用/停用，无需删除。
    await sdk.modelkit.toggle_app_model(model_id=model_id)

    # 列出所有 app 注册的模型（公开接口，无需 token）。
    for model in await sdk.modelkit.list_app_models():
        print(model["id"], model["isDisabled"])

    await sdk.modelkit.unregister_app_model(model_id=model_id)
```

写操作会自动附带 app token，并在 `401` 时刷新一次。失败时抛出带服务端状态码的
`ApiError`：`401` token 无效，`403` `appBundleId` 不匹配，`404` id 不存在
（`model_id` 只在本 app 的模型中查找），`409` 由 `name` 生成的 id 仍被本 app 里一个
已改名的模型占用（或 `update_app_model` 把模型改成本 app 另一个模型已用的 `name`），
`400` 请求体非法、缺少 `name`、`task` 未知，或 bundleId 的字符或长度不合法。

注册已注册过的 `name` 会替换该模型并返回同一个 id；用 `update_app_model` 改名时 id
保持不变。

Decision 模型会被服务端规范化：输入为 `text`（可选 `image`），输出为
`decisions`，`stream` / `tool_call` / `reasoning` 均为 `False`。底层
`ModelKitClient`（`sdk.modelKit`）提供同样的 app model 方法，只是 bearer token
作为第一个参数显式传入，例如 `sdk.modelKit.register_app_model(token, request)`。
两者都提供 `registerAppModel`、`listAppModels` 等 camelCase 别名。

## ToolKit

```python
async with AgentOSSDK() as sdk:
    registration = await sdk.agentos.register_bundle(
        {
            "bundleId": "com.example.app",
            "opentoolServers": [
                {
                    "ref": "websearch",
                    "name": "opentool-server-websearch",
                }
            ],
        }
    )

    tools = await sdk.toolkit.list_tool()
    websearch_tool = next(
        (
            tool
            for tool in tools
            if tool.get("status") == "running"
            and (tool.get("server") or {}).get("name")
            == "opentool-server-websearch"
        ),
        None,
    )
    if websearch_tool is None:
        raise RuntimeError("已注册的 websearch 工具尚未运行")

    tool_id = websearch_tool["id"]
    definition = await sdk.toolkit.load_tool(tool_id)
    raw_json = definition.to_json() if definition else None

    result = await sdk.toolkit.call(
        tool_id,
        {
            "id": "call-1",
            "name": "websearch",
            "arguments": {
                "query": "AgentOS",
                "max_results": 5,
            },
        },
    )
    print(result)

```

当 `registration["opentoolServers"]` 中的记录状态为 `running` 时，它也会包含
解析后的 `id`；上例使用 `list_tool()`，以便按 `server.name` 选择正在运行的工具。

`subscribe_tool_events()` 仅为旧版直连 daemon 的部署方式保留。AgentOS API
网关不公开已弃用的 `/toolkit/events` 端点。

`stream_call()` 只适用于工具服务明确支持 `streamCall` 的函数。调用这类函数时，
应保留 stream，并在 consumer 提前结束时将其关闭：

```python
async def consume_streaming_function(sdk, streaming_tool_id):
    stream = sdk.toolkit.stream_call(
        streaming_tool_id,
        {"id": "call-2", "name": "streaming-function", "arguments": {}},
    )
    try:
        async for event in stream:
            print(event["event"], event["data"])
    finally:
        await stream.aclose()
```

高层 ToolKit 的列表、加载、调用和流式调用方法会自动使用
`register_bundle()` 返回的 Bearer token，遇到 401/403 时会刷新 token 并重试
一次。`load_tool()` 返回 `OpenToolDefinition` 包装对象，用于保留原始 JSON 定义。

## AuthKit

```python
async with AgentOSSDK() as sdk:
    await sdk.agentos.register_bundle({"bundleId": "com.demo.app"})

    auth = await sdk.authkit.authorize({"scopes": ["profile"], "appName": "Demo"})
    print(auth["requestId"], auth["status"])

    status = await sdk.authkit.get_status(request_id=auth["requestId"])
    if status.get("authCode"):
        token_resp = await sdk.authkit.exchange_token(
            request={"authCode": status["authCode"]}
        )
        user = await sdk.authkit.get_user_info(access_token=token_resp["accessToken"])
        print(user["name"])

    await sdk.authkit.revoke({"bundleId": "com.other.app"})
```

## DiscoveryKit

附近 AgentOS 设备的设备级发现。App 可以查询附近设备和本机设备信息，不会被广播给其他设备。

```python
async with AgentOSSDK() as sdk:
    await sdk.agentos.register_bundle({"bundleId": "com.demo.app"})

    peers = await sdk.discoverykit.get_peers()
    print(peers)

    self_info = await sdk.discoverykit.get_self()
    print(self_info["deviceName"], self_info["nearbyTransferEnabled"])

    async for event in sdk.discoverykit.stream_peers():
        print(event["type"], event["device"]["name"])
```

## TransferKit

向附近的 AgentOS 设备发送文件，接收设备在其内置的附近传输界面中处理收到的文件。
App 可以发送文件，并跟踪或取消自己发起的传输。

```python
async with AgentOSSDK() as sdk:
    await sdk.agentos.register_bundle({"bundleId": "com.demo.app"})

    session = await sdk.transferkit.send(
        request={
            "targetDeviceId": "device-abc",
            "files": [
                {"fileName": "photo.jpg", "size": 1024, "filePath": "/tmp/photo.jpg"}
            ],
        }
    )
    print(session["transferId"], session["state"])

    transfers = await sdk.transferkit.list_transfers()

    async for progress in sdk.transferkit.stream_progress(
        transfer_id=session["transferId"]
    ):
        print(progress["progress"])
```

`list_tool()` 的返回类型为 `list[ToolDto]`，并暴露 daemon 0.5 元数据。可选
`server` 标识使用 `namespace`、`name` 和 `version`；
`materializedArtifactDigest` 在可用时标识已安装内容，`contentState` 表示内容
是否为最新状态。

## HarnessKit

HarnessKit 通过 Gateway 把请求转发到共享的宿主 Harness runtime。请先调用
`sdk.agentos.register_bundle()` 注册应用。Gateway 根据 bundle ID 隔离外部 App 的
线程、run 和事件。`sdk.harnesskit` 的所有方法都会使用当前 AppKit token，并在鉴权
失败后重试一次。

| 方法 | 参数 | 说明 |
| --- | --- | --- |
| `health()` | 无 | 通过已鉴权的 Gateway 路由检查 Harness runtime 健康状态。 |
| `get_runtime()` / `switch_engine(engine=...)` | `engine` | 读取运行时引擎，或请求切换引擎。 |
| `list_threads()` / `get_thread(thread_id=...)` | `thread_id` | 列出持久化会话线程，或读取单个线程快照。 |
| `rename_thread(thread_id=..., title=...)` / `delete_thread(thread_id=...)` | `thread_id`、`title` | 修改线程标题，或删除空闲线程。 |
| `register_private_tools(thread_id=..., registration=...)` | `thread_id`、`HarnessKitPrivateToolsRegistration` | 为线程注册或替换本地 App 的 OpenTool 回调。 |
| `start_run(thread_id=..., request=...)` | `thread_id`、run 请求 | 启动一次 Harness run 并返回其 `runId`。 |
| `submit_command(thread_id=..., command=...)` | `thread_id`、命令 | 提交工作或控制命令；被拒绝的命令会返回其回执。 |
| `events(thread_id=..., after_sequence=0, run_id=None)` | `thread_id`、`after_sequence`、`run_id` | 打开可续传的 SSE 事件流，返回带类型标注的事件。 |
| `get_run_result(run_id=...)` | `run_id` | 读取 run 的当前结果或终态结果。 |
| `get_operational_snapshot()` | 无 | 在运行时支持时读取运行状态快照。 |
| `request(path, ...)` | 相对 Harness 的路径、`method`、`query`、`data`、`headers` | 通过 `/harnesskit/*` 调用其它 JSON Harness 端点。 |
| `request_stream(path, ...)` | 与 `request` 相同 | 为其它 Harness 端点打开原始流式响应。 |

```python
import uuid

from agentos_sdk import AgentOSSDK


async def main():
    async with AgentOSSDK() as sdk:
        await sdk.agentos.register_bundle({"bundleId": "com.demo.harness-app"})

        runtime = await sdk.harnesskit.get_runtime()
        print("Harness 引擎:", runtime.get("activeEngine", runtime["engine"]))

        accepted = await sdk.harnesskit.start_run(
            thread_id="research-thread",
            request={
                "requestId": str(uuid.uuid4()),
                "goal": "总结项目的最新进展",
                "llmConfig": {
                    "provider": "openai-compatible",
                    "baseUrl": "http://127.0.0.1:1234/v1",
                    "model": "local-model",
                },
            },
        )

        async for event in sdk.harnesskit.events(
            thread_id="research-thread",
            run_id=accepted["runId"],
            after_sequence=0,
        ):
            print(event["type"], event["data"])
```

`events()` 返回异步生成器，首次迭代时才会建立连接。续传时把已处理的最后一个事件的
`sequence` 作为 `after_sequence` 传入即可。如果某一帧不是 JSON 对象，会抛出
`ValueError`。需要提前结束时，对生成器调用 `aclose()` 以释放连接：

```python
events = sdk.harnesskit.events(thread_id="research-thread")
try:
    async for event in events:
        if event["type"] == "run.completed":
            break
finally:
    await events.aclose()
```

请求体与响应体都是普通 dict，因此 Harness 新增的字段会原样透传；导出的
`HarnessKit*` `TypedDict`（例如 `HarnessKitRunRequest`、`HarnessKitCommand`）只用于类型标注。说明：

- Harness 拒绝的命令会以 HTTP `400` 加回执体返回。`submit_command()` 会把该回执
  （`status == "rejected"`）作为结果返回而不是抛出异常；其它错误一律抛出 `ApiError`。
- `switch_engine()` 和 `get_operational_snapshot()` 仅限内置 Harness App 使用，其它
  App 会得到状态码为 `403` 的 `ApiError`。当所配置的引擎没有提供可选的读取器时，
  `get_operational_snapshot()` 还会返回 `501`。
- 线程 ID 与 run ID 会做百分号编码。空 ID 以及 `.` / `..` 会在发出请求前抛出
  `ValueError`。
- `request()` 和 `request_stream()` 接受相对 Harness API 根的路径（`/harnesskit`
  前缀可省略）。绝对 URL、`.` / `..` 路径段以及格式错误的 URL 编码会抛出
  `ValueError`，调用方传入的 `authorization` 头会被 AppKit token 替换。`path` 中自带的
  查询串会被保留，`query` 中的同名键会覆盖它。

### 注册 App 私有工具

外部 App 可以通过本机直接连接 Gateway，为自己的线程注册 OpenTool 函数。请先启动
App 的 HTTP 回调服务，注册时使用该服务配置的 UUID 格式回调 token。这个 token 与
调用 Gateway 使用的 AppKit token 各自独立。

```python
import uuid

from agentos_sdk import AgentOSSDK


async def run_with_app_tools(callback_token: str):
    async with AgentOSSDK(base_url="http://127.0.0.1:8888") as sdk:
        await sdk.agentos.register_bundle({"bundleId": "com.example.app"})
        binding = await sdk.harnesskit.register_private_tools(
            thread_id="research-thread",
            registration={
                "endpoint": "http://127.0.0.1:8123/",
                "token": callback_token,
                "specification": {
                    "opentool": "1.0.0",
                    "info": {"title": "App tools", "version": "1.0.0"},
                    "functions": [{
                        "name": "list_assets",
                        "description": "List the app assets",
                        "parameters": [],
                        "return": {"name": "result", "schema": {"type": "object"}},
                    }],
                },
            },
        )
        return await sdk.harnesskit.start_run(
            thread_id="research-thread",
            request={
                "requestId": str(uuid.uuid4()),
                "goal": "列出 App 的资源",
                "llmConfig": {"model": "your-model"},
                "toolPolicy": {"allowedToolIds": [binding["toolId"]]},
            },
        )
```

`endpoint` 必须是 `http://127.0.0.1:<port>/` 格式的根地址。回调服务需要接受
`Authorization: Bearer <token>`，并提供以下接口。

- `GET /private-tools/opentool/version` 用于健康检查，返回 HTTP `200`。
- `POST /private-tools/opentool/call` 接收包含 `jsonrpc: "2.0.0"`、`id`、`method` 和
  `params` 的 JSON。响应返回 HTTP `200`，JSON 中包含相同的 `jsonrpc`、`id`，以及
  `result` 或 `error`。
- `POST /private-tools/opentool/streamCall` 用于流式函数。返回 SSE 数据事件，事件数据
  使用相同的 JSON 响应格式，最后发送 `DONE` 事件。

返回的 `toolId` 标识该线程注册的工具。如果使用 `toolPolicy.allowedToolIds` 允许列表，
需要把它加入列表。省略允许列表或设置为 `None` 表示不限制工具，空列表表示不允许
任何工具。同一线程再次注册会替换原有绑定。删除线程或回调服务连续未通过健康检查时，
绑定会被移除。Harness 重启或绑定被移除后，需要重新注册。Gateway 对远程注册和内置
Harness App 的注册返回 HTTP `403` 和 `harness_host_access_forbidden`，该错误不会触发
AppKit token 刷新。

## NotifyKit

NotifyKit 让 App 向 AgentOS 通知中心提交面向用户的事件。请先调用
`sdk.agentos.register_bundle()` 注册应用；`sdk.notifykit.publish()` 会使用当前
AppKit token，并在鉴权失败后重试一次。

```python
from agentos_sdk import AgentOSSDK, ApiError


async def main():
    async with AgentOSSDK() as sdk:
        await sdk.agentos.register_bundle({"bundleId": "com.demo.billing"})

        try:
            result = await sdk.notifykit.publish(
                request={
                    "eventType": "billing.invoice_ready",
                    "title": "账单已生成",
                    "message": "你的 10 月账单已生成。",
                    "subjectId": "invoice-1",
                }
            )
        except ApiError as error:
            if error.status == 429:
                print("请在", error.data["retryAfterSeconds"], "秒后重试")
            else:
                raise
        else:
            print(result["accepted"], result["notification"]["id"])
```

App 只需提供内容：`eventType`（小写点分名称，例如 `task.completed`）、`title`、
`message`，以及可选的 `subjectId`。通知级别、分类、分组和去重由平台决定，因此重复事件
可能被合并为同一条通知，其 `count` 会递增。无效事件会抛出状态码为 `400` 的
`ApiError`。当 App 超出每分钟的速率限制时，调用会抛出状态码为 `429` 的 `ApiError`，
`error.data["retryAfterSeconds"]` 表示需要等待的秒数。

## 直接使用低层 Client

低层 client 可用于显式 token 或自定义传输层场景。`sdk.harnessKit` 和 `sdk.notifyKit`
在已有的 `AgentOSSDK` 上暴露 HarnessKit 与 NotifyKit 的 client，它们的第一个参数是
AppKit Bearer Token：

```python
from agentos_sdk.clients import AgentKitClient, CronKitClient, ModelKitClient
from agentos_sdk.transport import ApiClient

api = ApiClient(base_url="http://localhost:8888")
agentkit = AgentKitClient(api)
session = await agentkit.init_session(
    "bearer-token",
    capability={"systemPrompt": "你是一个乐于助人的助手。"},
)
```

## 开发验证

```bash
.venv/bin/python -m compileall agentos_sdk
.venv/bin/python -m pytest -q
.venv/bin/ruff check .
```
