from __future__ import annotations

from typing import Any, AsyncIterator, Literal, Protocol, TypedDict, runtime_checkable

from typing_extensions import NotRequired

JsonMap = dict[str, Any]
ContentType = Literal["text", "imageUrl"]
ModelTask = Literal["chat", "embedding", "asr", "tts", "decision"]
Modality = Literal["text", "image", "audio", "video", "decisions"]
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


DecisionQuestionType = Literal["choice", "score", "noul"]


class DecisionChoiceQuestion(TypedDict):
    """Pick exactly one option. ``criteria`` maps every option to its description."""

    type: Literal["choice"]
    instructions: str
    criteria: dict[str, str]


class DecisionScoreQuestion(TypedDict):
    """Ordinal scale. ``criteria`` lists the 2-10 level descriptions in order."""

    type: Literal["score"]
    instructions: str
    criteria: list[str]


class DecisionNoulQuestion(TypedDict):
    """Yes/no judgement. ``criteria`` optionally describes ``true`` and ``false``."""

    type: Literal["noul"]
    instructions: str
    criteria: NotRequired[dict[str, str]]


DecisionQuestion = DecisionChoiceQuestion | DecisionScoreQuestion | DecisionNoulQuestion


class DecisionRequest(TypedDict):
    """Request body of ``POST /modelkit/decision``."""

    model: NotRequired[str]
    state: str | dict[str, Any] | list[Any]
    questions: dict[str, DecisionQuestion]
    images: NotRequired[list[str]]


class DecisionAnswer(TypedDict):
    """Answer to one question; only the field matching ``type`` is populated.

    ``probabilities`` and ``legend`` are passed through exactly as the server
    returns them.
    """

    type: NotRequired[DecisionQuestionType]
    choice: NotRequired[str]
    score: NotRequired[float]
    noul: NotRequired[float]
    probabilities: NotRequired[Any]
    confidence: NotRequired[float]
    legend: NotRequired[Any]


class DecisionUsage(TypedDict):
    input_tokens: int
    output_tokens: int


class DecisionResponse(TypedDict):
    """Response of ``POST /modelkit/decision``."""

    model: NotRequired[str]
    answers: dict[str, DecisionAnswer]
    usage: NotRequired[DecisionUsage]


class AppModelCapabilities(TypedDict):
    stream: bool
    tool_call: bool
    reasoning: bool


class AppModel(TypedDict):
    """A model registered by a third-party app (``GET /modelkit/app-models``).

    The API key is never returned; ``hasApiKey`` only tells whether one is stored.
    """

    id: str
    name: str
    alias: str
    description: str
    task: ModelTask
    provider: str
    input: list[Modality]
    output: list[Modality]
    capabilities: AppModelCapabilities
    baseUrl: NotRequired[str]
    hasApiKey: bool
    contextWindowSize: NotRequired[int]
    isDisabled: bool
    appBundleId: str
    appName: str


class AppModelRegistration(TypedDict):
    """Request body of ``register_app_model``.

    Only ``id`` and ``name`` are required; unset fields are omitted so the
    server applies its own defaults.
    """

    id: str
    name: str
    alias: NotRequired[str]
    description: NotRequired[str]
    task: NotRequired[ModelTask]
    provider: NotRequired[str]
    input: NotRequired[list[Modality]]
    output: NotRequired[list[Modality]]
    capabilities: NotRequired[dict[str, bool]]
    baseUrl: NotRequired[str]
    apiKey: NotRequired[str]
    contextWindowSize: NotRequired[int]
    appBundleId: NotRequired[str]
    appName: NotRequired[str]


class AppModelUpdate(TypedDict, total=False):
    """Request body of ``update_app_model`` (partial update).

    Unset fields are left unchanged. ``apiKey`` is overwritten only when
    non-empty. When ``task`` changes, input/output/capabilities that are not
    provided are reset to the new task's defaults. The owning ``appBundleId``
    cannot be changed.
    """

    name: str
    alias: str
    description: str
    task: ModelTask
    provider: str
    input: list[Modality]
    output: list[Modality]
    capabilities: dict[str, bool]
    baseUrl: str
    apiKey: str
    contextWindowSize: int
    appName: str


class AppModelWriteResult(TypedDict):
    """Result of an app-model write call (register / update / unregister / toggle)."""

    success: bool
    id: NotRequired[str]
    updated: NotRequired[bool]


class OpenToolDefinition:
    def __init__(self, raw: JsonMap) -> None:
        self.raw = raw
        info = raw.get("info")
        self.info = info if isinstance(info, dict) else {}

    def to_json(self) -> JsonMap:
        return dict(self.raw)

    def toJson(self) -> JsonMap:
        return self.to_json()
