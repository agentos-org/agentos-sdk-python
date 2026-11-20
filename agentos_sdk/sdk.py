from __future__ import annotations

import asyncio
import json
from copy import deepcopy
from dataclasses import dataclass
from typing import Any, AsyncGenerator, Awaitable, Callable, Mapping, TypeVar

import httpx

from agentos_sdk.clients.agentkit import AgentKitClient
from agentos_sdk.clients.appkit import AppKitClient
from agentos_sdk.clients.authkit import AuthKitClient
from agentos_sdk.clients.cronkit import CronKitClient
from agentos_sdk.clients.discoverykit import DiscoveryKitClient
from agentos_sdk.clients.harnesskit import (
    HarnessKitClient,
    stream_harness_events,
    validate_after_sequence,
)
from agentos_sdk.clients.modelkit import ModelKitClient
from agentos_sdk.clients.notifykit import NotifyKitClient
from agentos_sdk.clients.systemkit import SystemKitClient
from agentos_sdk.clients.toolkit import ToolKitClient
from agentos_sdk.clients.transferkit import TransferKitClient
from agentos_sdk.handlers import (
    AgentMessageHandler,
    AgentOSEventHandler,
    EventType,
    FunctionCallLifecycleError,
    ToolReturn,
)
from agentos_sdk.protocol import (
    AccessToken,
    AgentMessage,
    HarnessKitCommandReceipt,
    HarnessKitEngineId,
    HarnessKitEngineSwitchResult,
    HarnessKitEvent,
    HarnessKitHealth,
    HarnessKitOperationalSnapshot,
    HarnessKitPrivateToolsRegistrationResult,
    HarnessKitRunAccepted,
    HarnessKitRunResult,
    HarnessKitRuntimeInfo,
    HarnessKitThreadDeleteResult,
    HarnessKitThreadRenameResult,
    HarnessKitThreadSnapshot,
    HistoryTurnSummary,
    NotifyKitPublishResult,
    OpenToolDefinition,
    ToolDto,
    ToolStream,
    ToolStreamEvent,
)
from agentos_sdk.transport import ApiClient, ApiError

_T = TypeVar("_T")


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
        self.authKit = AuthKitClient(self.api_client)
        self.discoveryKit = DiscoveryKitClient(self.api_client)
        self.transferKit = TransferKitClient(self.api_client)
        self.harnessKit = HarnessKitClient(self.api_client)
        self.notifyKit = NotifyKitClient(self.api_client)
        self.modelKit = ModelKitClient(self.api_client)
        self.toolKit = ToolKitClient(self.api_client)
        self._tokens: dict[_AppAuthKey, str] = {}
        self._bundles: dict[_AppAuthKey, dict[str, Any]] = {}
        self._token_contexts: dict[str, _AppAuthKey] = {}
        self._refresh_locks: dict[_AppAuthKey, asyncio.Lock] = {}
        self._active_key: _AppAuthKey | None = None
        self.agentos = AgentOSModule(self)
        self.agentkit = AgentKitModule(self)
        self.cronkit = CronKitModule(self)
        self.authkit = AuthKitModule(self)
        self.discoverykit = DiscoveryKitModule(self)
        self.transferkit = TransferKitModule(self)
        self.harnesskit = HarnessKitModule(self)
        self.notifykit = NotifyKitModule(self)
        self.modelkit = ModelKitModule(self)
        self.toolkit = ToolKitModule(self)

    async def __aenter__(self) -> AgentOSSDK:
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        await self.api_client.aclose()

    async def dispose(self) -> None:
        await self.aclose()

    async def register_bundle(self, bundle: Mapping[str, Any]) -> AccessToken:
        registration_bundle = deepcopy(dict(bundle))
        info = await self.appKit.register_bundle(registration_bundle)
        key = _AppAuthKey(
            bundle_id=registration_bundle["bundleId"],
            app_group_id=registration_bundle.get("appGroupId"),
        )
        self._bundles[key] = registration_bundle
        self._cache_token(key, info["token"], activate=True)
        return info

    async def _require_auth_context(self) -> _AppAuthContext:
        if self._active_key is None:
            raise RuntimeError("Bearer token is not set. Call agentos.register_bundle() first.")
        token = self._tokens.get(self._active_key)
        if not token:
            raise RuntimeError("Bearer token is not set. Call agentos.register_bundle() first.")
        return _AppAuthContext(self._active_key, token)

    async def _with_app_auth_retry(self, action: Callable[[str], Awaitable[_T]]) -> _T:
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
            fallback_bundle: dict[str, Any] = {
                "bundleId": key.bundle_id,
                "appGroupId": key.app_group_id,
            }
            bundle = deepcopy(self._bundles.get(key, fallback_bundle))
            if bundle.get("appGroupId") is None:
                bundle.pop("appGroupId", None)
            info = await self.appKit.register_bundle(bundle)
            self._cache_token(key, info["token"], activate=False)
            return info["token"]

    def _should_recover_app_auth(self, error: Exception) -> bool:
        if isinstance(error, ApiError) and error.status == 403 and isinstance(error.data, Mapping):
            details = error.data.get("error")
            if (
                isinstance(details, Mapping)
                and details.get("code") == "harness_host_access_forbidden"
            ):
                return False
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

    async def register_bundle(self, bundle: Mapping[str, Any]) -> AccessToken:
        return await self._sdk.register_bundle(bundle)

    async def subscribe(self, handler: AgentOSEventHandler) -> None:
        context = await self._sdk._require_auth_context()
        try:
            async for event in self._sdk.appKit.subscribe(context.token):
                data = json.loads(event.data)
                if event.event == "welcome":
                    await _call_handler(handler, "on_welcome", "onWelcome", data)
                elif event.event == "appEvent":
                    await _call_handler(handler, "on_app_event", "onAppEvent", data)
                elif event.event == "error":
                    raise RuntimeError(str(data.get("error", data)))
                else:
                    raise RuntimeError(f"Unknown AgentOS event: {event.event}")
            await _call_handler(handler, "on_done", "onDone")
        except Exception as error:
            await _call_handler(handler, "on_error", "onError", error)

    getVersion = get_version
    getRoot = get_root
    getReady = get_ready
    registerBundle = register_bundle


class CronKitModule:
    def __init__(self, sdk: AgentOSSDK) -> None:
        self._sdk = sdk

    async def get_task(self, *, cron_id: str) -> dict[str, Any]:
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.cronKit.get_task(token, cron_id)
        )

    async def list_tasks(
        self,
        *,
        enabled: bool | None = None,
        offset: int | None = None,
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.cronKit.list_tasks(
                token, enabled=enabled, offset=offset, limit=limit
            )
        )

    async def create_task(self, *, request: Mapping[str, Any]) -> dict[str, Any]:
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.cronKit.create_task(token, request)
        )

    async def update_task(self, *, request: Mapping[str, Any]) -> dict[str, Any]:
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.cronKit.update_task(token, request)
        )

    async def delete_task(self, *, cron_id: str) -> dict[str, Any]:
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.cronKit.delete_task(token, cron_id)
        )

    async def enable_task(self, *, cron_id: str) -> dict[str, Any]:
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.cronKit.enable_task(token, cron_id)
        )

    async def disable_task(self, *, cron_id: str) -> dict[str, Any]:
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.cronKit.disable_task(token, cron_id)
        )

    async def run_task_now(self, *, cron_id: str, scheduled_at=None) -> dict[str, Any]:
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.cronKit.run_task_now(token, cron_id, scheduled_at)
        )

    async def get_run(self, *, run_id: str) -> dict[str, Any]:
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.cronKit.get_run(token, run_id)
        )

    async def list_runs(self, **options) -> list[dict[str, Any]]:
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.cronKit.list_runs(token, **options)
        )

    async def list_run_messages(
        self, *, run_id: str, offset: int | None = None, limit: int | None = None
    ) -> list[dict[str, Any]]:
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.cronKit.list_run_messages(
                token, run_id, offset=offset, limit=limit
            )
        )

    async def delete_run(self, *, run_id: str) -> dict[str, Any]:
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.cronKit.delete_run(token, run_id)
        )

    getTask = get_task
    listTasks = list_tasks
    createTask = create_task
    updateTask = update_task
    deleteTask = delete_task
    enableTask = enable_task
    disableTask = disable_task
    runTaskNow = run_task_now
    getRun = get_run
    listRuns = list_runs
    listRunMessages = list_run_messages
    deleteRun = delete_run


class AgentKitModule:
    def __init__(self, sdk: AgentOSSDK) -> None:
        self._sdk = sdk

    async def init_session(self, *, capability: Mapping[str, Any]) -> dict[str, Any]:
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.agentKit.init_session(token, capability=capability)
        )

    async def init_simple(self, *, simple_capability: Mapping[str, Any]) -> dict[str, Any]:
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.agentKit.init_simple(token, simple_capability)
        )

    async def chat(
        self, session: Mapping[str, Any], user_task: Mapping[str, Any], handler: AgentMessageHandler
    ) -> None:
        session_id = session["sessionId"]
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
                            handler,
                            "on_message",
                            "onMessage",
                            _event_session_id(data, session_id),
                            data,
                        )
                    elif event.event == "chunk":
                        await _call_handler(
                            handler,
                            "on_chunk",
                            "onChunk",
                            _event_session_id(data, session_id),
                            data,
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

    async def chat_simple(self, *, session_id: str, user_task: Mapping[str, Any]) -> dict[str, Any]:
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.agentKit.chat_simple(token, session_id, user_task)
        )

    async def history(
        self,
        *,
        session_id: str,
        page: int | None = None,
        page_size: int | None = None,
    ) -> list[AgentMessage]:
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.agentKit.history(
                token,
                session_id,
                page=page,
                page_size=page_size,
            )
        )

    async def history_summary(
        self,
        *,
        session_id: str,
        page: int = 1,
        page_size: int = 30,
    ) -> list[HistoryTurnSummary]:
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.agentKit.history_summary(
                token,
                session_id,
                page=page,
                page_size=page_size,
            )
        )

    async def history_process(
        self,
        *,
        session_id: str,
        original_task_id: str,
        page: int = 1,
        page_size: int = 50,
    ) -> list[AgentMessage]:
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.agentKit.history_process(
                token,
                session_id,
                original_task_id,
                page=page,
                page_size=page_size,
            )
        )

    async def historySummary(
        self,
        *,
        sessionId: str,
        page: int = 1,
        pageSize: int = 30,
    ) -> list[HistoryTurnSummary]:
        return await self.history_summary(
            session_id=sessionId,
            page=page,
            page_size=pageSize,
        )

    async def historyProcess(
        self,
        *,
        sessionId: str,
        originalTaskId: str,
        page: int = 1,
        pageSize: int = 50,
    ) -> list[AgentMessage]:
        return await self.history_process(
            session_id=sessionId,
            original_task_id=originalTaskId,
            page=page,
            page_size=pageSize,
        )

    async def stop(self, *, session_id: str, task_id: str | None = None) -> dict[str, Any]:
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.agentKit.stop(token, session_id, task_id)
        )

    async def clear(self, *, session_id: str) -> dict[str, Any]:
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.agentKit.clear(token, session_id)
        )

    async def callback(
        self, *, session_id: str, tool_return: Mapping[str, Any] | ToolReturn
    ) -> dict[str, Any]:
        body = tool_return.to_json() if isinstance(tool_return, ToolReturn) else dict(tool_return)
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.agentKit.callback(token, session_id, body)
        )

    async def stream_callback(
        self, *, session_id: str, event_tool_return: Mapping[str, Any]
    ) -> dict[str, Any]:
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.agentKit.stream_callback(token, session_id, event_tool_return)
        )

    async def _handle_function_call(
        self, default_session_id: str, payload_json: str, handler: AgentMessageHandler
    ) -> None:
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

        is_stream = (
            payload.get("stream") is True
            or payload.get("isStream") is True
            or function_call.get("stream") is True
            or function_call.get("isStream") is True
        )
        if is_stream:
            pending: list[Awaitable[dict[str, Any]]] = []
            terminal_scheduled = False

            def on_tool_return(event_tool_return: dict[str, Any]) -> None:
                nonlocal terminal_scheduled
                if event_tool_return.get("event") in {EventType.DONE, EventType.ERROR}:
                    terminal_scheduled = True
                pending.append(
                    self.stream_callback(session_id=session_id, event_tool_return=event_tool_return)
                )

            handler_error: FunctionCallLifecycleError | None = None
            try:
                await _call_handler(
                    handler,
                    "on_stream_function_call",
                    "onStreamFunctionCall",
                    session_id,
                    function_call,
                    on_tool_return,
                )
            except Exception as cause:
                handler_error = self._lifecycle_error(
                    "function_call_handler_failed",
                    session_id,
                    function_call,
                    cause,
                    "streamCallback",
                )
                if not terminal_scheduled:
                    on_tool_return(
                        {
                            "event": EventType.ERROR,
                            "toolReturn": ToolReturn(
                                str(function_call.get("id", "")),
                                self._handler_error_result(handler_error),
                            ).to_json(),
                        }
                    )

            results = await asyncio.gather(*pending, return_exceptions=True)
            callback_error = next(
                (result for result in results if isinstance(result, BaseException)),
                None,
            )
            if callback_error is not None:
                raise self._lifecycle_error(
                    "function_call_callback_failed",
                    session_id,
                    function_call,
                    callback_error,
                    "streamCallback",
                ) from callback_error
            if handler_error is not None:
                if isinstance(handler_error.cause, BaseException):
                    raise handler_error from handler_error.cause
                raise handler_error
            return

        try:
            tool_return = await _call_handler(
                handler,
                "on_function_call",
                "onFunctionCall",
                session_id,
                function_call,
            )
        except Exception as cause:
            handler_error = self._lifecycle_error(
                "function_call_handler_failed",
                session_id,
                function_call,
                cause,
                "callback",
            )
            error_return = ToolReturn(
                str(function_call.get("id", "")),
                self._handler_error_result(handler_error),
            )
            try:
                await self.callback(session_id=session_id, tool_return=error_return)
            except Exception as callback_error:
                raise self._lifecycle_error(
                    "function_call_callback_failed",
                    session_id,
                    function_call,
                    callback_error,
                    "callback",
                ) from callback_error
            raise handler_error from cause

        try:
            await self.callback(session_id=session_id, tool_return=tool_return)
        except Exception as callback_error:
            raise self._lifecycle_error(
                "function_call_callback_failed",
                session_id,
                function_call,
                callback_error,
                "callback",
            ) from callback_error

    def _lifecycle_error(
        self,
        stage,
        session_id: str,
        function_call: Mapping[str, Any],
        cause: object,
        callback_mode=None,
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

    def _handler_error_result(
        self, error: FunctionCallLifecycleError
    ) -> dict[str, Any]:
        return {
            "error": "FunctionCallHandlerError",
            "stage": error.stage,
            "message": str(error.cause),
        }

    initSession = init_session
    initSimple = init_simple
    chatSimple = chat_simple
    streamCallback = stream_callback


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

    @property
    def decision(self):
        return self._sdk.modelKit.decision

    async def list_models(self) -> list[dict[str, Any]]:
        return await self._sdk.modelKit.list_models()

    async def list_models_by_task(self, task: str) -> list[dict[str, Any]]:
        return await self._sdk.modelKit.list_models_by_task(task)

    async def list_app_models(self) -> list[dict[str, Any]]:
        """List models registered by apps. No app registration needed."""
        return await self._sdk.modelKit.list_app_models()

    async def register_app_model(self, *, request: Mapping[str, Any]) -> dict[str, Any]:
        """Register (or replace) a model owned by the current app.

        Requires ``register_bundle`` first; the app token is attached automatically.
        """
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.modelKit.register_app_model(token, request)
        )

    async def update_app_model(
        self, *, model_id: str, request: Mapping[str, Any]
    ) -> dict[str, Any]:
        """Partially update a model owned by the current app."""
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.modelKit.update_app_model(token, model_id, request)
        )

    async def unregister_app_model(self, *, model_id: str) -> dict[str, Any]:
        """Remove a model owned by the current app."""
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.modelKit.unregister_app_model(token, model_id)
        )

    async def toggle_app_model(self, *, model_id: str) -> dict[str, Any]:
        """Enable or disable a model owned by the current app."""
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.modelKit.toggle_app_model(token, model_id)
        )

    listModels = list_models
    listModelsByTask = list_models_by_task
    listAppModels = list_app_models
    registerAppModel = register_app_model
    updateAppModel = update_app_model
    unregisterAppModel = unregister_app_model
    toggleAppModel = toggle_app_model


class ToolKitModule:
    def __init__(self, sdk: AgentOSSDK) -> None:
        self._sdk = sdk

    async def list_tool(self, all: str | None = None) -> list[ToolDto]:
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.toolKit.list_tool(all, bearer_token=token)
        )

    async def load_tool(self, tool_id: str) -> OpenToolDefinition | None:
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.toolKit.load_tool(tool_id, bearer_token=token)
        )

    async def call(
        self,
        tool_id: str,
        function_call: Mapping[str, Any],
    ) -> dict[str, Any]:
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.toolKit.call(
                tool_id,
                function_call,
                bearer_token=token,
            )
        )

    def stream_call(
        self,
        tool_id: str,
        function_call: Mapping[str, Any],
    ) -> ToolStream:
        return self._stream_call(tool_id, function_call)

    async def _stream_call(
        self,
        tool_id: str,
        function_call: Mapping[str, Any],
    ) -> AsyncGenerator[ToolStreamEvent, None]:
        stream = await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.toolKit._open_stream_call(
                tool_id,
                function_call,
                bearer_token=token,
            )
        )
        try:
            async for event in stream:
                yield event
        finally:
            await stream.aclose()

    def subscribe_tool_events(self, daemon_api_key: str, snapshot: bool = True):
        return self._sdk.toolKit.subscribe_tool_events(daemon_api_key, snapshot)

    listTool = list_tool
    loadTool = load_tool
    streamCall = stream_call
    subscribeToolEvents = subscribe_tool_events


class AuthKitModule:
    def __init__(self, sdk: AgentOSSDK) -> None:
        self._sdk = sdk

    async def authorize(self, request: Mapping[str, Any] | None = None) -> dict[str, Any]:
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.authKit.authorize(token, request)
        )

    async def get_status(self, *, request_id: str) -> dict[str, Any]:
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.authKit.get_status(token, request_id)
        )

    async def exchange_token(self, *, request: Mapping[str, Any]) -> dict[str, Any]:
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.authKit.exchange_token(token, request)
        )

    async def get_user_info(self, *, access_token: str) -> dict[str, Any]:
        return await self._sdk.authKit.get_user_info(access_token)

    async def revoke(self, request: Mapping[str, Any] | None = None) -> dict[str, Any]:
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.authKit.revoke(token, request)
        )

    getStatus = get_status
    exchangeToken = exchange_token
    getUserInfo = get_user_info


class DiscoveryKitModule:
    def __init__(self, sdk: AgentOSSDK) -> None:
        self._sdk = sdk

    async def get_peers(self) -> list[dict[str, Any]]:
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.discoveryKit.get_peers(token)
        )

    async def stream_peers(self) -> AsyncGenerator[dict[str, Any], None]:
        context = await self._sdk._require_auth_context()
        async for event in self._sdk.discoveryKit.stream_peers(context.token):
            yield event

    async def get_self(self) -> dict[str, Any]:
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.discoveryKit.get_self(token)
        )

    async def register(self, request: Mapping[str, Any] | None = None) -> dict[str, Any]:
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.discoveryKit.register(token, request)
        )

    async def unregister(self) -> dict[str, Any]:
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.discoveryKit.unregister(token)
        )

    getPeers = get_peers
    streamPeers = stream_peers
    getSelf = get_self


class TransferKitModule:
    def __init__(self, sdk: AgentOSSDK) -> None:
        self._sdk = sdk

    async def send(self, *, request: Mapping[str, Any]) -> dict[str, Any]:
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.transferKit.send(token, request)
        )

    async def list_transfers(self) -> list[dict[str, Any]]:
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.transferKit.list_transfers(token)
        )

    async def get_status(self, *, transfer_id: str) -> dict[str, Any]:
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.transferKit.get_status(token, transfer_id)
        )

    async def stream_progress(
        self, *, transfer_id: str
    ) -> AsyncGenerator[dict[str, Any], None]:
        context = await self._sdk._require_auth_context()
        async for event in self._sdk.transferKit.stream_progress(context.token, transfer_id):
            yield event

    async def cancel(self, *, transfer_id: str) -> dict[str, Any]:
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.transferKit.cancel(token, transfer_id)
        )

    async def respond(
        self, *, transfer_id: str, request: Mapping[str, Any]
    ) -> dict[str, Any]:
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.transferKit.respond(token, transfer_id, request)
        )

    async def receive_stream(self) -> AsyncGenerator[dict[str, Any], None]:
        context = await self._sdk._require_auth_context()
        async for event in self._sdk.transferKit.receive_stream(context.token):
            yield event

    async def set_policy(self, *, request: Mapping[str, Any]) -> dict[str, Any]:
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.transferKit.set_policy(token, request)
        )

    async def get_policy(self) -> dict[str, Any]:
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.transferKit.get_policy(token)
        )

    async def get_history(
        self, *, device_id: str | None = None, user_id: str | None = None
    ) -> list[dict[str, Any]]:
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.transferKit.get_history(
                token, device_id=device_id, user_id=user_id
            )
        )

    async def delete_history(
        self,
        *,
        record_id: str,
        device_id: str | None = None,
        user_id: str | None = None,
    ) -> dict[str, Any]:
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.transferKit.delete_history(
                token, record_id, device_id=device_id, user_id=user_id
            )
        )

    async def clear_history(
        self, *, device_id: str | None = None, user_id: str | None = None
    ) -> dict[str, Any]:
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.transferKit.clear_history(
                token, device_id=device_id, user_id=user_id
            )
        )

    listTransfers = list_transfers
    getStatus = get_status
    streamProgress = stream_progress
    receiveStream = receive_stream
    setPolicy = set_policy
    getPolicy = get_policy
    getHistory = get_history
    deleteHistory = delete_history
    clearHistory = clear_history


class HarnessKitModule:
    """AppKit-authenticated Harness runtime and conversation API.

    Call ``agentos.register_bundle()`` first. Every method uses the active app
    token and, after an authentication failure, re-registers the bundle once and
    retries. The Gateway normally routes Apps to a shared Harness runtime and
    scopes their data by bundle ID. ``switch_engine`` and
    ``get_operational_snapshot`` are reserved for the built-in Harness App;
    other Apps get an ``ApiError`` with status 403.
    """

    def __init__(self, sdk: AgentOSSDK) -> None:
        self._sdk = sdk

    async def health(self) -> HarnessKitHealth:
        """Check whether the Harness runtime is reachable."""
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.harnessKit.health(token)
        )

    async def get_runtime(self) -> HarnessKitRuntimeInfo:
        """Read the active Harness runtime engine."""
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.harnessKit.get_runtime(token)
        )

    async def switch_engine(self, *, engine: HarnessKitEngineId) -> HarnessKitEngineSwitchResult:
        """Request a switch of the active Harness runtime engine."""
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.harnessKit.switch_engine(token, engine)
        )

    async def list_threads(self) -> list[HarnessKitThreadSnapshot]:
        """List saved conversation threads."""
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.harnessKit.list_threads(token)
        )

    async def get_thread(self, *, thread_id: str) -> HarnessKitThreadSnapshot:
        """Read one thread snapshot."""
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.harnessKit.get_thread(token, thread_id)
        )

    async def rename_thread(
        self, *, thread_id: str, title: str
    ) -> HarnessKitThreadRenameResult:
        """Set a thread title."""
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.harnessKit.rename_thread(token, thread_id, title)
        )

    async def delete_thread(self, *, thread_id: str) -> HarnessKitThreadDeleteResult:
        """Delete an idle thread."""
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.harnessKit.delete_thread(token, thread_id)
        )

    async def register_private_tools(
        self, *, thread_id: str, registration: Mapping[str, Any]
    ) -> HarnessKitPrivateToolsRegistrationResult:
        """Register or replace a local App's OpenTool callbacks for a thread.

        The callback token in ``registration`` is separate from the AppKit token.
        The Gateway requires a direct local connection from an external App.
        """
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.harnessKit.register_private_tools(
                token, thread_id, registration
            )
        )

    async def start_run(
        self, *, thread_id: str, request: Mapping[str, Any]
    ) -> HarnessKitRunAccepted:
        """Start a run on a thread and return its ``runId``."""
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.harnessKit.start_run(token, thread_id, request)
        )

    async def submit_command(
        self, *, thread_id: str, command: Mapping[str, Any]
    ) -> HarnessKitCommandReceipt:
        """Submit a work or control command and return its receipt.

        A rejected command (HTTP 400 with a receipt body) is returned as a
        receipt whose ``status`` is ``rejected``; other failures raise ``ApiError``.
        """
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.harnessKit.submit_command(token, thread_id, command)
        )

    def events(
        self,
        *,
        thread_id: str,
        after_sequence: int = 0,
        run_id: str | None = None,
    ) -> AsyncGenerator[HarnessKitEvent, None]:
        """Stream typed thread events, resumable from ``after_sequence``.

        ``after_sequence`` must be a non-negative integer (``ValueError``
        otherwise). The connection opens on first iteration, re-registering the
        bundle once after an authentication failure. Call ``aclose()`` on the
        returned generator to stop early and release the connection::

            async for event in sdk.harnesskit.events(thread_id="t", run_id=run_id):
                print(event["sequence"], event["type"])
        """
        validate_after_sequence(after_sequence)
        return stream_harness_events(
            lambda: self._sdk._with_app_auth_retry(
                lambda token: self._sdk.harnessKit.open_events(
                    token, thread_id, after_sequence=after_sequence, run_id=run_id
                )
            )
        )

    async def get_run_result(self, *, run_id: str) -> HarnessKitRunResult:
        """Read the current or terminal result of a run."""
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.harnessKit.get_run_result(token, run_id)
        )

    async def get_operational_snapshot(self) -> HarnessKitOperationalSnapshot:
        """Read the runtime operational snapshot (HTTP 501 when unsupported)."""
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.harnessKit.get_operational_snapshot(token)
        )

    async def request(
        self,
        path: str,
        *,
        method: str | None = None,
        query: Mapping[str, Any] | None = None,
        data: Any = None,
        headers: Mapping[str, str] | None = None,
    ) -> Any:
        """Call another JSON Harness endpoint through ``/harnesskit/*``."""
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.harnessKit.request(
                token, path, method=method, query=query, data=data, headers=headers
            )
        )

    async def request_stream(
        self,
        path: str,
        *,
        method: str | None = None,
        query: Mapping[str, Any] | None = None,
        data: Any = None,
        headers: Mapping[str, str] | None = None,
    ) -> httpx.Response:
        """Open a raw streaming Harness endpoint. The caller must close the response."""
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.harnessKit.request_stream(
                token, path, method=method, query=query, data=data, headers=headers
            )
        )

    getRuntime = get_runtime
    switchEngine = switch_engine
    listThreads = list_threads
    getThread = get_thread
    renameThread = rename_thread
    deleteThread = delete_thread
    registerPrivateTools = register_private_tools
    startRun = start_run
    submitCommand = submit_command
    getRunResult = get_run_result
    getOperationalSnapshot = get_operational_snapshot
    requestStream = request_stream


class NotifyKitModule:
    """AppKit-authenticated NotifyKit API for user-facing App notifications.

    Call ``agentos.register_bundle()`` first. The call uses the active app token
    and, after an authentication failure, re-registers the bundle once and retries.
    """

    def __init__(self, sdk: AgentOSSDK) -> None:
        self._sdk = sdk

    async def publish(self, *, request: Mapping[str, Any]) -> NotifyKitPublishResult:
        """Submit an App event to the AgentOS notification center.

        ``request`` carries ``eventType`` (lowercase dotted name), ``title``,
        ``message`` and an optional ``subjectId``. Priority, grouping and
        deduplication are decided by the platform. Raises ``ApiError`` with status
        400 for an invalid event or 429 when rate limited (``error.data`` has
        ``retryAfterSeconds``).
        """
        return await self._sdk._with_app_auth_retry(
            lambda token: self._sdk.notifyKit.publish(token, request)
        )


async def _identity(value: Any) -> Any:
    return value


def _event_session_id(payload: Mapping[str, Any], root_session_id: str) -> str:
    candidate = payload.get("sessionId")
    return candidate if isinstance(candidate, str) and candidate else root_session_id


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
