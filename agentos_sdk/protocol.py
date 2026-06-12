from __future__ import annotations

from typing import Any, Literal, NotRequired, TypedDict

JsonMap = dict[str, Any]
ContentType = Literal["text", "imageUrl"]
ModelTask = Literal["chat", "embedding", "asr", "tts"]
Modality = Literal["text", "image", "audio", "video"]


class Content(TypedDict):
    type: str
    message: str


class AppBundle(TypedDict):
    bundleId: str
    appGroupId: NotRequired[str]


class AccessToken(TypedDict):
    token: str
    bundleId: NotRequired[str]
    appGroupId: NotRequired[str]


class Session(TypedDict):
    sessionId: str


class ToolReturn(TypedDict):
    id: str
    result: Any


class EventToolReturn(TypedDict):
    event: str
    toolReturn: ToolReturn


class OpenToolDefinition:
    def __init__(self, raw: JsonMap) -> None:
        self.raw = raw
        info = raw.get("info")
        self.info = info if isinstance(info, dict) else {}

    def to_json(self) -> JsonMap:
        return dict(self.raw)

    def toJson(self) -> JsonMap:
        return self.to_json()
