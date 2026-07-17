from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Literal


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

    async def on_app_event(self, event: dict[str, Any]) -> None:
        pass

    async def on_done(self) -> None:
        pass

    async def on_error(self, error: Exception) -> None:
        pass

    onWelcome = on_welcome
    onAppEvent = on_app_event
    onDone = on_done
    onError = on_error


FunctionCallFailureStage = Literal[
    "function_call_parse_failed",
    "function_call_handler_failed",
    "function_call_callback_failed",
]
CallbackMode = Literal["callback", "streamCallback"]


class FunctionCallLifecycleError(Exception):
    def __init__(
        self,
        stage: FunctionCallFailureStage,
        *,
        session_id: str,
        cause: object,
        call_id: str | None = None,
        function_name: str | None = None,
        callback_mode: CallbackMode | None = None,
    ) -> None:
        labels = [f"session_id={session_id}"]
        if call_id:
            labels.append(f"call_id={call_id}")
        if function_name:
            labels.append(f"function_name={function_name}")
        super().__init__(f"{stage}: {' '.join(labels)}: {cause}")
        self.stage = stage
        self.session_id = session_id
        self.call_id = call_id
        self.function_name = function_name
        self.callback_mode = callback_mode
        self.cause = cause
        if isinstance(cause, BaseException):
            self.__cause__ = cause


class AgentMessageHandler:
    async def on_function_call(
        self, session_id: str, function_call: dict[str, Any]
    ) -> ToolReturn | dict[str, Any]:
        return ToolReturn(
            function_call["id"],
            {
                "error": "FunctionNotSupportedException",
                "message": function_call.get("name", ""),
            },
        )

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
                    {
                        "error": "FunctionNotSupportedException",
                        "message": function_call.get("name", ""),
                    },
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

    onFunctionCall = on_function_call
    onStreamFunctionCall = on_stream_function_call
    onMessage = on_message
    onChunk = on_chunk
    onDone = on_done
    onError = on_error
