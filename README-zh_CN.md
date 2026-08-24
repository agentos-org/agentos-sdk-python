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

`sdk.agentos.register_bundle(...)` 会保存当前 app token。`sdk.agentkit`、`sdk.cronkit`、`sdk.authkit`、`sdk.discoverykit` 和 `sdk.transferkit` 下的受保护 facade 方法会自动使用该 token。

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

AgentKit 0.3.0 对齐了仅以 session 为中心的网关契约。Agent CRUD 方法和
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

ModelKit 还支持：

- `sdk.modelkit.embedding.create(...)`
- `sdk.modelkit.asr.transcribe(...)`
- `sdk.modelkit.tts.synthesize(...)`
- `sdk.modelkit.tts.list_voices()`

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

```python
async with AgentOSSDK() as sdk:
    await sdk.agentos.register_bundle({"bundleId": "com.demo.app"})

    await sdk.discoverykit.register({"receivePolicy": "autoAccept"})

    peers = await sdk.discoverykit.get_peers()
    print(peers)

    self_info = await sdk.discoverykit.get_self()
    print(self_info["deviceName"], self_info["registered"])

    async for event in sdk.discoverykit.stream_peers():
        print(event["type"], event["device"]["name"])

    await sdk.discoverykit.unregister()
```

## TransferKit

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

    await sdk.transferkit.set_policy(request={"policy": "autoAccept"})
    policy = await sdk.transferkit.get_policy()

    history = await sdk.transferkit.get_history()
    await sdk.transferkit.clear_history()
```

`list_tool()` 的返回类型为 `list[ToolDto]`，并暴露 daemon 0.5 元数据。可选
`server` 标识使用 `namespace`、`name` 和 `version`；
`materializedArtifactDigest` 在可用时标识已安装内容，`contentState` 表示内容
是否为最新状态。

## 直接使用低层 Client

低层 client 可用于显式 token 或自定义传输层场景：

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
