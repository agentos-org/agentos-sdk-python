from __future__ import annotations

from typing import Any, AsyncIterator, Literal, Protocol, TypedDict, runtime_checkable

from typing_extensions import NotRequired

JsonMap = dict[str, Any]
ContentType = Literal["text", "imageUrl"]
ModelTask = Literal["chat", "embedding", "asr", "tts", "decision", "image", "video", "music"]
Modality = Literal["text", "image", "audio", "video", "decisions"]
# 模型互斥的来源，对应网关 ``/modelkit/models`` 的 ``source`` 字段。
ModelSource = Literal["local", "platform", "custom", "app"]
# 系统模型的计费类型，对应网关 ``/modelkit/models`` 的 ``billingType`` 字段，取值与服务端模型列表一致。
ModelBillingType = Literal["free", "in plan", "pay as you go", "benefit card"]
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


class AppOpenToolRpc(TypedDict):
    protocol: Literal["opentool"]
    version: Literal[2]
    basePath: NotRequired[str]
    discovery: NotRequired[Literal["runtime", "static"]]
    systemMethods: NotRequired[list[str]]


class AppOpenToolRegistration(TypedDict):
    bundleId: str
    name: str
    version: str
    port: int
    callbackKey: str
    rpc: AppOpenToolRpc


class AppOpenToolRegistrationResult(TypedDict):
    toolId: str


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

    ``id`` is the model ID: a 12-character hashid the gateway generated from
    ``appBundleId + name`` when the app registered the model. It is identical to
    the model's ``id`` in ``list_models()``. Use it for ``update_app_model`` /
    ``unregister_app_model`` / ``toggle_app_model`` and as the ``model`` of
    requests to route to exactly this model.
    """

    id: str
    name: str
    alias: str
    description: str
    task: ModelTask
    modelEndpoints: NotRequired[list[str]]
    provider: str
    input: list[Modality]
    output: list[Modality]
    capabilities: AppModelCapabilities
    baseUrl: NotRequired[str]
    hasApiKey: bool
    contextWindowSize: NotRequired[int]
    # Maximum number of tokens the model can generate in one response.
    maxOutputTokens: NotRequired[int]
    isDisabled: bool
    appBundleId: str
    appName: str


class AppModelRegistration(TypedDict):
    """Request body of ``register_app_model``.

    ``name``, ``modelEndpoints`` and ``baseUrl`` are required; unset fields are omitted so the server applies
    its own defaults. The model id is not part of the request: the gateway
    generates it and returns it in ``AppModelWriteResult.id``.

    ``name`` is unique among the models of this app. The gateway derives the
    model id from ``appBundleId + name``, so registering the same name again
    replaces the model and returns the same id.
    """

    name: str
    alias: NotRequired[str]
    description: NotRequired[str]
    task: NotRequired[ModelTask]
    modelEndpoints: list[str]
    adapterSettings: NotRequired[JsonMap]
    provider: NotRequired[str]
    input: NotRequired[list[Modality]]
    output: NotRequired[list[Modality]]
    capabilities: NotRequired[dict[str, bool]]
    baseUrl: str
    apiKey: NotRequired[str]
    contextWindowSize: NotRequired[int]
    # Maximum number of tokens the model can generate in one response.
    maxOutputTokens: NotRequired[int]
    appBundleId: NotRequired[str]
    appName: NotRequired[str]


class AppModelUpdate(TypedDict, total=False):
    """Request body of ``update_app_model`` (partial update).

    Changing provider or origin clears the saved key unless a new one is supplied. When ``task`` changes, input/output/capabilities that are not
    provided are reset to the new task's defaults. The owning ``appBundleId``
    cannot be changed.
    """

    name: str
    alias: str
    description: str
    task: ModelTask
    modelEndpoints: list[str]
    adapterSettings: JsonMap
    provider: str
    input: list[Modality]
    output: list[Modality]
    capabilities: dict[str, bool]
    baseUrl: str
    apiKey: str
    contextWindowSize: int
    maxOutputTokens: int
    appName: str


class AppModelWriteResult(TypedDict):
    """Result of an app-model write call (register / update / unregister / toggle)."""

    success: bool
    # The model id generated by the gateway; returned by register only. Store
    # it: it maintains the model (``update_app_model`` / ``unregister_app_model``
    # / ``toggle_app_model``) and is the ``model`` of requests that route to
    # exactly this model.
    id: NotRequired[str]
    updated: NotRequired[bool]


# Harness engine id. Known values are ``agentos``, ``codex`` and ``deepseek``;
# hosts may advertise additional ids, so the type stays an open string.
HarnessKitEngineId = str


class HarnessKitHealth(TypedDict):
    """Response of ``GET /harnesskit/healthz``."""

    status: str


class HarnessKitRuntimeInfo(TypedDict):
    """Response of ``GET /harnesskit/v1/runtime/harness-engine``.

    ``status`` is ``starting``, ``ready`` or ``switching``.
    """

    status: str
    engine: HarnessKitEngineId
    activeEngine: NotRequired[HarnessKitEngineId]
    availableEngines: list[HarnessKitEngineId]
    switching: bool


class HarnessKitEngineSwitchResult(TypedDict):
    """Response of ``POST /harnesskit/v1/runtime/harness-engine``.

    ``status`` is ``switched``, ``unchanged`` or ``failed``; ``message`` carries
    the failure reason when the switch failed.
    """

    status: str
    engine: NotRequired[HarnessKitEngineId]
    activeEngine: NotRequired[HarnessKitEngineId]
    previousEngine: NotRequired[HarnessKitEngineId]
    requestedEngine: NotRequired[HarnessKitEngineId]
    message: NotRequired[str]


class HarnessKitThreadMessage(TypedDict):
    """One message of a thread transcript or of a run request."""

    role: str
    content: NotRequired[str]
    contentParts: NotRequired[list[Any]]
    toolCallId: NotRequired[str | None]
    metadata: NotRequired[dict[str, Any]]


class HarnessKitThreadSnapshot(TypedDict):
    """Persisted conversation state returned by the thread endpoints."""

    schemaVersion: NotRequired[int]
    threadId: str
    title: NotRequired[str]
    updatedAt: str
    activeRunId: NotRequired[str | None]
    queuedCommandCount: NotRequired[int]
    runCount: NotRequired[int]
    hasPausedRun: NotRequired[bool]
    messages: list[HarnessKitThreadMessage]


class HarnessKitThreadRenameResult(TypedDict):
    threadId: str
    title: str


class HarnessKitThreadDeleteResult(TypedDict):
    deleted: bool
    threadId: str


class HarnessKitPrivateToolsRegistration(TypedDict):
    """Local callback and OpenTool specification to register for a thread.

    ``token`` authenticates requests to the callback service and is separate
    from the AppKit token used to call HarnessKit.
    """

    endpoint: str
    token: str
    specification: dict[str, Any]


class HarnessKitPrivateToolsRegistrationResult(TypedDict):
    toolId: str


class HarnessKitLlmConfig(TypedDict):
    """Model configuration of a run. Only ``model`` is required.

    Unset fields are not sent, so the Harness applies its own defaults.
    Additional provider-specific keys are passed through at runtime.
    """

    model: str
    provider: NotRequired[str | None]
    baseUrl: NotRequired[str]
    apiKey: NotRequired[str | None]
    adapter: NotRequired[str | None]
    headers: NotRequired[dict[str, str] | None]
    providerOptions: NotRequired[dict[str, Any] | None]
    temperature: NotRequired[float]
    maxTokens: NotRequired[int]
    contextWindowSize: NotRequired[int | None]
    topP: NotRequired[float]
    supportsToolCall: NotRequired[bool]
    supportsReasoning: NotRequired[bool]


class HarnessKitToolPolicy(TypedDict):
    """Tool visibility and approval rules for a run or turn.

    A null or absent ``allowedToolIds`` leaves tools unrestricted; an empty
    list allows no tools. Denied tools take precedence over allowed tools.
    """

    allowedToolIds: NotRequired[list[str] | None]
    deniedToolIds: NotRequired[list[str]]
    approvalMode: NotRequired[str]
    requireApprovalForSideEffects: NotRequired[bool]


class HarnessKitRunRequest(TypedDict):
    """Request body of ``start_run``.

    The minimum useful fields are ``requestId``, ``goal`` and ``llmConfig.model``.
    Newer Harness fields (``limits``, ``plan``, ...) are passed
    through at runtime even though they are not declared here.
    """

    requestId: str
    goal: str
    llmConfig: HarnessKitLlmConfig
    toolPolicy: NotRequired[HarnessKitToolPolicy | None]
    actorId: NotRequired[str]
    messages: NotRequired[list[HarnessKitThreadMessage]]
    context: NotRequired[dict[str, Any]]


class HarnessKitRunAccepted(TypedDict):
    """Response of ``start_run`` (HTTP 202)."""

    status: str
    threadId: str
    runId: str
    events: NotRequired[str]


class HarnessKitCommand(TypedDict):
    """Command body of ``submit_command``.

    Command-specific fields (``input``, ``targetRunId``, ``llmConfig``, ...) are
    passed through at runtime, so build the dict without this annotation when
    you need them.
    """

    type: str
    commandId: str
    threadId: NotRequired[str]
    toolPolicy: NotRequired[HarnessKitToolPolicy | None]


class HarnessKitCommandReceipt(TypedDict):
    """Command receipt. ``status`` is ``accepted``, ``queued``, ``rejected`` or ``duplicate``."""

    commandId: str
    status: str
    threadId: NotRequired[str | None]
    turnId: NotRequired[str | None]
    runId: NotRequired[str | None]
    reason: NotRequired[str | None]


class HarnessKitEvent(TypedDict):
    """Event envelope streamed by ``events``.

    ``lifecycle`` is one of ``started``, ``delta``, ``completed``, ``failed`` or
    ``info``; ``data`` is event specific.
    """

    eventId: str
    threadId: str
    turnId: NotRequired[str | None]
    runId: NotRequired[str | None]
    stepId: NotRequired[str | None]
    callId: NotRequired[str | None]
    sequence: int
    timestamp: str
    type: str
    lifecycle: str
    data: dict[str, Any]


class HarnessKitRunError(TypedDict):
    code: NotRequired[str]
    message: NotRequired[str]
    source: NotRequired[str]
    retryable: NotRequired[bool]
    details: NotRequired[dict[str, Any]]


class HarnessKitRunUsage(TypedDict):
    inputTokens: NotRequired[int]
    outputTokens: NotRequired[int]
    totalTokens: NotRequired[int]


class HarnessKitRunResult(TypedDict):
    """Current or terminal result of a run."""

    runId: str
    status: str
    output: NotRequired[str | None]
    error: NotRequired[HarnessKitRunError | None]
    usage: NotRequired[HarnessKitRunUsage | None]
    steps: NotRequired[list[Any]]
    toolCalls: NotRequired[list[Any]]


class HarnessKitOperationalSnapshot(TypedDict):
    """Response of ``GET /harnesskit/v1/ops/snapshot``.

    The route answers HTTP ``501`` when the configured engine does not expose
    the optional operational reader.
    """

    schemaVersion: int
    capturedAt: str
    lifecycle: str
    threadCount: int
    activeRunCount: int
    pausedRunCount: int
    waitingForAdmissionCount: int
    waitingForApprovalCount: int
    waitingForHumanInputCount: int
    pendingCommandCount: int
    unresolvedToolReceiptCount: int
    unresolvedModelReceiptCount: int
    threads: list[Any]


NotifyKitLevel = Literal["info", "success", "warning", "error"]


class NotifyKitEvent(TypedDict):
    """The only fields an App may provide to NotifyKit.

    ``eventType`` is a lowercase dotted name such as ``task.completed``. The
    platform owns priority, grouping, deduplication and presentation.
    """

    eventType: str
    title: str
    message: str
    subjectId: NotRequired[str]


class NotifyKitNotification(TypedDict):
    """Platform-owned notification record created from an App event."""

    id: str
    source: str
    sourceType: str
    eventType: str
    category: str
    title: str
    message: str
    level: NotifyKitLevel
    createdAt: str
    updatedAt: str
    count: int
    subjectId: NotRequired[str]


class NotifyKitPublishResult(TypedDict):
    """Response of ``POST /notifykit/notifications``.

    ``notification.count`` is the aggregate number of collapsed repeats.
    """

    accepted: bool
    notification: NotifyKitNotification


class OpenToolDefinition:
    def __init__(self, raw: JsonMap) -> None:
        self.raw = raw
        info = raw.get("info")
        self.info = info if isinstance(info, dict) else {}

    def to_json(self) -> JsonMap:
        return dict(self.raw)

    def toJson(self) -> JsonMap:
        return self.to_json()
