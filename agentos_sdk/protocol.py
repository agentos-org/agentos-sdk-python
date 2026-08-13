from __future__ import annotations

from typing import Any, AsyncIterator, Literal, Protocol, TypedDict, runtime_checkable

from typing_extensions import NotRequired

JsonMap = dict[str, Any]
ContentType = Literal["text", "imageUrl"]
ModelTask = Literal["chat", "embedding", "asr", "tts"]
Modality = Literal["text", "image", "audio", "video"]
ToolContentState = Literal["unknown", "current", "updatePending", "broken"]
OpenToolRegistrationStatusValue = Literal["running", "starting", "notFound"]
HistoryTurnStatusValue = Literal["running", "done", "error", "stopped"]


class OpenToolRegistrationStatus:
    RUNNING = "running"
    STARTING = "starting"
    NOT_FOUND = "notFound"


class AppEventType:
    TOOLKIT_PROVISION_SUCCEEDED = "toolkit.provision.succeeded"
    TOOLKIT_PROVISION_FAILED = "toolkit.provision.failed"
    TOOLKIT_TOOL_AVAILABLE = "toolkit.tool.available"
    TOOLKIT_TOOL_UNAVAILABLE = "toolkit.tool.unavailable"
    APP_COMMAND_REQUESTED = "app.command.requested"


class HistoryTurnStatus:
    RUNNING = "running"
    DONE = "done"
    ERROR = "error"
    STOPPED = "stopped"

    @classmethod
    def values(cls) -> tuple[str, str, str, str]:
        return cls.RUNNING, cls.DONE, cls.ERROR, cls.STOPPED


class Content(TypedDict):
    type: str
    message: str


class OpenToolServerDeclaration(TypedDict):
    ref: str
    name: str


class OpenToolResolvedServer(TypedDict):
    namespace: str
    name: str
    version: str


class OpenToolRegistration(TypedDict):
    ref: str
    status: OpenToolRegistrationStatusValue
    name: NotRequired[str]
    server: NotRequired[OpenToolResolvedServer]
    id: NotRequired[str]


class AppBundle(TypedDict):
    bundleId: str
    appGroupId: NotRequired[str]
    opentoolServers: NotRequired[list[OpenToolServerDeclaration]]


class AccessToken(TypedDict):
    token: str
    bundleId: NotRequired[str]
    appGroupId: NotRequired[str]
    opentoolServers: NotRequired[list[OpenToolRegistration]]


class Welcome(TypedDict):
    bundleId: str
    appGroupId: NotRequired[str]


class AppEvent(TypedDict):
    version: int
    id: str
    type: str
    source: str
    time: str
    subject: str
    data: dict[str, Any]


class AppEventError(TypedDict):
    code: str
    message: str


class OpenToolProvisionSuccess(TypedDict):
    ref: str
    name: str
    status: Literal["running"]
    server: OpenToolResolvedServer
    id: str


class OpenToolProvisionFailure(TypedDict):
    ref: str
    name: str
    status: Literal["failed"]
    error: AppEventError
    server: NotRequired[OpenToolResolvedServer]


class OpenToolAvailability(TypedDict):
    ref: str
    name: str
    id: str
    status: Literal["running", "unavailable"]
    scope: Literal["tool", "daemon"]
    reason: str
    server: OpenToolResolvedServer


class TokenUsage(TypedDict):
    promptTokens: int
    completionTokens: int
    totalTokens: int
    contextUsageRatio: NotRequired[float]


class AgentMessage(TypedDict):
    sessionId: str
    originalTaskId: str
    taskId: str
    role: str
    to: str
    type: str
    content: Any
    createTime: str
    agentId: NotRequired[str]
    parentTaskId: NotRequired[str]
    reasoningContent: NotRequired[str]


class AgentMessageChunk(TypedDict):
    sessionId: str
    taskId: str
    role: str
    to: str
    type: str
    part: Any
    createTime: str
    agentId: NotRequired[str]
    parentTaskId: NotRequired[str]


class TaskStatus(TypedDict):
    status: str
    taskId: NotRequired[str]
    description: NotRequired[dict[str, Any]]


class HistoryTurnSummary(TypedDict):
    originalTaskId: str
    sessionId: str
    userMessage: AgentMessage | None
    finalMessage: AgentMessage | None
    status: HistoryTurnStatusValue
    error: str | None
    createdAt: str | None
    completedAt: str | None
    durationMs: int | None
    usage: TokenUsage | None
    processMessageCount: int


class Session(TypedDict):
    sessionId: str


class ToolReturn(TypedDict):
    id: str
    result: Any


class ToolStreamEvent(TypedDict):
    event: str
    data: Any
    id: NotRequired[str]


@runtime_checkable
class ToolStream(Protocol):
    def __aiter__(self) -> AsyncIterator[ToolStreamEvent]: ...

    async def __anext__(self) -> ToolStreamEvent: ...

    async def aclose(self) -> None: ...


class EventToolReturn(TypedDict):
    event: str
    toolReturn: ToolReturn


class ToolServerDto(TypedDict):
    namespace: str
    name: str
    version: str


class ToolDto(TypedDict):
    id: str
    alias: NotRequired[str]
    host: NotRequired[str]
    port: NotRequired[int]
    status: NotRequired[str]
    serverId: NotRequired[str]
    server: NotRequired[ToolServerDto]
    materializedArtifactDigest: NotRequired[str]
    contentState: NotRequired[ToolContentState]


class ToolLifecycleEventDto(TypedDict):
    type: str
    reason: str
    occurredAt: str
    tool: ToolDto


class OpenToolDefinition:
    def __init__(self, raw: JsonMap) -> None:
        self.raw = raw
        info = raw.get("info")
        self.info = info if isinstance(info, dict) else {}

    def to_json(self) -> JsonMap:
        return dict(self.raw)

    def toJson(self) -> JsonMap:
        return self.to_json()
