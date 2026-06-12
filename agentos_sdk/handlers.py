from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable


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

    async def on_call_app(self, call: dict[str, Any]) -> None:
        pass

    async def on_done(self) -> None:
        pass

    async def on_error(self, error: Exception) -> None:
        pass

    onWelcome = on_welcome
    onCallApp = on_call_app
    onDone = on_done
    onError = on_error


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
