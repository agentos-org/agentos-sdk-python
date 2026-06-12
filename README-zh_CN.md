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

        await sdk.agentos.register_bundle(
            {"bundleId": "com.demo.app", "appGroupId": "com.demo.group"}
        )

        tasks = await sdk.cronkit.list_tasks(limit=10)
        print(tasks)
```

SDK 默认使用 snake_case 方法名，同时为常用迁移场景提供 camelCase 别名，例如 `registerBundle`、`listTasks`、`chatSimple`、`listModels` 和 `loadTool`。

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

`sdk.agentos.register_bundle(...)` 会保存当前 app token。`sdk.agentkit` 和 `sdk.cronkit` 下的受保护 facade 方法会自动使用该 token。

如果请求遇到 HTTP `401`、HTTP `403`，或响应文本包含可识别的 token 失效信息，SDK 会使用同一个 bundle 重新注册一次，并重试当前请求一次。

## AgentOS 事件

```python
from agentos_sdk import AgentOSEventHandler, AgentOSSDK


class Handler(AgentOSEventHandler):
    async def on_welcome(self, welcome):
        print("welcome", welcome)

    async def on_call_app(self, call):
        print("call app", call)

    async def on_done(self):
        print("subscription ended")

    async def on_error(self, error):
        raise error


async with AgentOSSDK() as sdk:
    await sdk.agentos.register_bundle({"bundleId": "com.demo.app"})
    await sdk.agentos.subscribe(Handler())
```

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
    session = await sdk.agentkit.init_session()
    await sdk.agentkit.chat(
        session,
        {"content": [{"type": "text", "message": "Hello"}]},
        ChatHandler(),
    )
```

AgentKit facade 包含 `get_agent`、`create_agent`、`update_agent`、`delete_agent`、`init_session`、`init_simple`、`chat`、`chat_simple`、`history`、`stop`、`clear`、`callback` 和 `stream_callback`。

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

ModelKit 还支持：

- `sdk.modelkit.embedding.create(...)`
- `sdk.modelkit.asr.transcribe(...)`
- `sdk.modelkit.tts.synthesize(...)`
- `sdk.modelkit.tts.list_voices()`

## ToolKit

```python
async with AgentOSSDK() as sdk:
    tools = await sdk.toolkit.list_tool()
    definition = await sdk.toolkit.load_tool("tool-id")
    raw_json = definition.to_json() if definition else None

    async for event in sdk.toolkit.subscribe_tool_events("daemon-api-key"):
        print(event)
```

`load_tool()` 返回 `OpenToolDefinition` 包装对象，用于保留原始 JSON 定义。它不会执行工具，也不会实现浏览器或 daemon 的 OpenTool bridge。

## 直接使用低层 Client

低层 client 可用于显式 token 或自定义传输层场景：

```python
from agentos_sdk.clients import AgentKitClient, CronKitClient, ModelKitClient
from agentos_sdk.transport import ApiClient

api = ApiClient(base_url="http://localhost:8888")
agentkit = AgentKitClient(api)
agent = await agentkit.get_agent("bearer-token", "agent-id")
```

## 开发验证

```bash
.venv/bin/python -m compileall agentos_sdk
.venv/bin/python -m pytest -q
.venv/bin/ruff check .
```
