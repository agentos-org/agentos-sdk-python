from __future__ import annotations

import json
import re
from collections.abc import AsyncGenerator, Awaitable, Callable, Mapping
from contextlib import aclosing
from typing import Any, cast
from urllib.parse import parse_qsl, quote, unquote, urlencode

import httpx

from agentos_sdk.protocol import (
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
)
from agentos_sdk.transport import ApiClient, ApiError, _clean_query, iter_sse

_URL_SCHEME = re.compile(r"^[a-z][a-z\d+.-]*://", re.IGNORECASE)
_MALFORMED_PERCENT = re.compile(r"%(?![0-9A-Fa-f]{2})")
_PATH_END = re.compile(r"[?#]")


class HarnessKitClient:
    """HTTP client for the authenticated AgentOS HarnessKit gateway (``/harnesskit/*``).

    Every method takes the AppKit ``bearer_token`` explicitly; use
    ``AgentOSSDK.harnesskit`` to have it attached and refreshed automatically.
    Request bodies and responses are plain dicts, so fields the Harness adds
    later pass through untouched.
    """

    def __init__(self, api_client: ApiClient | None = None) -> None:
        self.api_client = api_client or ApiClient()

    async def health(self, bearer_token: str) -> HarnessKitHealth:
        """Check whether the Harness runtime is reachable (``GET /healthz``)."""
        return await self.request(bearer_token, "/healthz")

    async def get_runtime(self, bearer_token: str) -> HarnessKitRuntimeInfo:
        """Read the active Harness runtime engine (``GET /v1/runtime/harness-engine``)."""
        return await self.request(bearer_token, "/v1/runtime/harness-engine")

    async def switch_engine(
        self, bearer_token: str, engine: HarnessKitEngineId
    ) -> HarnessKitEngineSwitchResult:
        """Request an engine switch (``POST /v1/runtime/harness-engine``)."""
        return await self.request(
            bearer_token,
            "/v1/runtime/harness-engine",
            method="POST",
            data={"engine": engine},
        )

    async def list_threads(self, bearer_token: str) -> list[HarnessKitThreadSnapshot]:
        """List saved threads. An absent ``threads`` field yields an empty list."""
        response = await self.request(bearer_token, "/v1/threads")
        threads = response.get("threads") if isinstance(response, dict) else None
        return threads if isinstance(threads, list) else []

    async def get_thread(self, bearer_token: str, thread_id: str) -> HarnessKitThreadSnapshot:
        """Read one thread snapshot (``GET /v1/threads/{threadId}``)."""
        return await self.request(bearer_token, _thread_path(thread_id))

    async def rename_thread(
        self, bearer_token: str, thread_id: str, title: str
    ) -> HarnessKitThreadRenameResult:
        """Set a thread title (``PATCH /v1/threads/{threadId}``)."""
        return await self.request(
            bearer_token,
            _thread_path(thread_id),
            method="PATCH",
            data={"title": title},
        )

    async def delete_thread(
        self, bearer_token: str, thread_id: str
    ) -> HarnessKitThreadDeleteResult:
        """Delete an idle thread (``DELETE /v1/threads/{threadId}``)."""
        return await self.request(bearer_token, _thread_path(thread_id), method="DELETE")

    async def register_private_tools(
        self, bearer_token: str, thread_id: str, registration: Mapping[str, Any]
    ) -> HarnessKitPrivateToolsRegistrationResult:
        """Register or replace a local App's OpenTool callbacks for a thread.

        ``registration`` contains the callback ``endpoint``, callback ``token``
        and OpenTool ``specification``. The callback token is separate from the
        AppKit bearer token. Returns the registered ``toolId``.
        """
        return await self.request(
            bearer_token,
            f"{_thread_path(thread_id)}/private-tools",
            method="PUT",
            data=dict(registration),
        )

    async def start_run(
        self, bearer_token: str, thread_id: str, request: Mapping[str, Any]
    ) -> HarnessKitRunAccepted:
        """Start a run on a thread (``POST /v1/threads/{threadId}/runs``).

        The path ``thread_id`` always replaces any ``threadId`` in ``request``.
        """
        return await self.request(
            bearer_token,
            f"{_thread_path(thread_id)}/runs",
            method="POST",
            data={**dict(request), "threadId": thread_id},
        )

    async def submit_command(
        self, bearer_token: str, thread_id: str, command: Mapping[str, Any]
    ) -> HarnessKitCommandReceipt:
        """Submit a work or control command (``POST /v1/threads/{threadId}/commands``).

        A rejected command is answered with HTTP 400 and a receipt body rather
        than an error envelope; that receipt is returned instead of raising.
        Any other failure raises ``ApiError``.
        """
        try:
            return await self.request(
                bearer_token,
                f"{_thread_path(thread_id)}/commands",
                method="POST",
                data={**dict(command), "threadId": thread_id},
            )
        except ApiError as error:
            if _is_command_receipt(error.data):
                return error.data
            raise

    async def open_events(
        self,
        bearer_token: str,
        thread_id: str,
        *,
        after_sequence: int = 0,
        run_id: str | None = None,
    ) -> httpx.Response:
        """Open the raw SSE response of a thread event stream.

        The caller owns the response and must close it, or hand it to
        ``iter_harness_events``. Raises ``ValueError`` when ``after_sequence`` is
        not a non-negative integer.
        """
        validate_after_sequence(after_sequence)
        return await self.request_stream(
            bearer_token,
            f"{_thread_path(thread_id)}/events",
            query={"afterSequence": after_sequence, "runId": run_id},
            headers={"accept": "text/event-stream"},
        )

    def events(
        self,
        bearer_token: str,
        thread_id: str,
        *,
        after_sequence: int = 0,
        run_id: str | None = None,
    ) -> AsyncGenerator[HarnessKitEvent, None]:
        """Stream typed events of a thread (``GET /v1/threads/{threadId}/events``).

        Resume after a disconnect by passing the last processed ``sequence`` as
        ``after_sequence`` (validated immediately, ``ValueError`` otherwise). The
        connection opens on first iteration; call ``aclose()`` on the returned
        generator to stop early.
        """
        validate_after_sequence(after_sequence)
        return stream_harness_events(
            lambda: self.open_events(
                bearer_token, thread_id, after_sequence=after_sequence, run_id=run_id
            )
        )

    async def get_run_result(self, bearer_token: str, run_id: str) -> HarnessKitRunResult:
        """Read the current or terminal result of a run (``GET /v1/runs/{runId}/result``)."""
        return await self.request(
            bearer_token, f"/v1/runs/{_segment(run_id, 'run_id')}/result"
        )

    async def get_operational_snapshot(
        self, bearer_token: str
    ) -> HarnessKitOperationalSnapshot:
        """Read the runtime operational snapshot (``GET /v1/ops/snapshot``).

        Raises ``ApiError`` with status 501 when the engine has no such reader.
        """
        return await self.request(bearer_token, "/v1/ops/snapshot")

    async def request(
        self,
        bearer_token: str,
        path: str,
        *,
        method: str | None = None,
        query: Mapping[str, Any] | None = None,
        data: Any = None,
        headers: Mapping[str, str] | None = None,
    ) -> Any:
        """Call a Harness endpoint by its path relative to the Harness API root.

        ``path`` may omit the ``/harnesskit`` prefix and may carry its own query
        string; keys in ``query`` override the same keys there. Absolute URLs and
        dot segments are rejected with ``ValueError``; a caller-supplied
        ``authorization`` header is replaced by the bearer token.
        """
        target, params = _gateway_target(path, query)
        return await self.api_client.request(
            target,
            method=method,
            query=params,
            data=data,
            headers=_auth_headers(bearer_token, headers),
        )

    async def request_stream(
        self,
        bearer_token: str,
        path: str,
        *,
        method: str | None = None,
        query: Mapping[str, Any] | None = None,
        data: Any = None,
        headers: Mapping[str, str] | None = None,
    ) -> httpx.Response:
        """Open a streaming Harness endpoint. The caller must close the response.

        ``path`` and ``query`` follow the same rules as ``request``.
        """
        target, params = _gateway_target(path, query)
        return await self.api_client.request_stream(
            target,
            method=method,
            query=params,
            data=data,
            headers=_auth_headers(bearer_token, headers),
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
    openEvents = open_events
    getRunResult = get_run_result
    getOperationalSnapshot = get_operational_snapshot
    requestStream = request_stream


def validate_after_sequence(after_sequence: int) -> int:
    """Return ``after_sequence`` or raise ``ValueError`` unless it is a non-negative integer."""
    if (
        isinstance(after_sequence, bool)
        or not isinstance(after_sequence, int)
        or after_sequence < 0
    ):
        raise ValueError("HarnessKit after_sequence must be a non-negative integer.")
    return after_sequence


async def iter_harness_events(
    response: httpx.Response,
) -> AsyncGenerator[HarnessKitEvent, None]:
    """Decode the SSE ``data`` frames of an opened Harness events response.

    Frames without data (comments, keep-alives) are skipped. A frame that is not
    a JSON object raises ``ValueError`` naming the SSE event. The response is
    closed when the generator finishes, fails or is closed early.
    """
    try:
        async with aclosing(iter_sse(response)) as frames:
            async for frame in frames:
                if not frame.data:
                    continue
                try:
                    decoded = json.loads(frame.data)
                except ValueError as error:
                    raise ValueError(
                        f'Invalid HarnessKit SSE event "{frame.event}": {error}'
                    ) from error
                if not isinstance(decoded, dict):
                    # Bad payload data, not a caller type error: keep one exception
                    # type (``ValueError``) for every malformed frame.
                    raise ValueError(  # noqa: TRY004
                        f'Invalid HarnessKit SSE event "{frame.event}": expected a JSON object'
                    )
                yield cast(HarnessKitEvent, decoded)
    finally:
        await response.aclose()


async def stream_harness_events(
    open_response: Callable[[], Awaitable[httpx.Response]],
) -> AsyncGenerator[HarnessKitEvent, None]:
    """Open a Harness events response lazily and yield its decoded events."""
    response = await open_response()
    try:
        async with aclosing(iter_harness_events(response)) as events:
            async for event in events:
                yield event
    finally:
        await response.aclose()


def to_gateway_path(path: str) -> str:
    """Map a Harness-relative path to its ``/harnesskit/*`` gateway path."""
    if not isinstance(path, str):
        raise TypeError("HarnessKit path must be a string.")
    trimmed = path.strip()
    if not trimmed or _URL_SCHEME.match(trimmed):
        raise ValueError("HarnessKit path must be a non-empty relative API path.")
    normalized = trimmed if trimmed.startswith("/") else f"/{trimmed}"
    if normalized == "/harnesskit":
        relative = "/"
    elif normalized.startswith("/harnesskit/"):
        relative = normalized[len("/harnesskit") :]
    else:
        relative = normalized
    for segment in _PATH_END.split(relative, maxsplit=1)[0].split("/"):
        if _decode_segment(segment) in {".", ".."}:
            raise ValueError("HarnessKit path cannot contain dot segments.")
    return f"/harnesskit{relative}"


def _gateway_target(
    path: str, query: Mapping[str, Any] | None
) -> tuple[str, Mapping[str, Any] | None]:
    """Resolve ``path`` and ``query`` into the gateway path and extra query params.

    A query string already present in ``path`` is kept, with same-named keys in
    ``query`` taking precedence. It is folded into the returned path because the
    transport sends ``query`` as the complete query string.
    """
    # Fragments are never sent to the server.
    target, _, raw_query = to_gateway_path(path).split("#", 1)[0].partition("?")
    if not raw_query:
        return target, query
    explicit = _clean_query(query)
    if not explicit:
        return f"{target}?{raw_query}", None
    kept = [
        (name, value)
        for name, value in parse_qsl(raw_query, keep_blank_values=True)
        if name not in explicit
    ]
    return f"{target}?{urlencode([*kept, *explicit.items()])}", None


def _decode_segment(segment: str) -> str:
    # Mirror ``decodeURIComponent``: malformed escapes and invalid UTF-8 both fail.
    if _MALFORMED_PERCENT.search(segment):
        raise ValueError("HarnessKit path contains invalid URL encoding.")
    try:
        return unquote(segment, errors="strict")
    except UnicodeDecodeError as error:
        raise ValueError("HarnessKit path contains invalid URL encoding.") from error


def _segment(value: str, name: str) -> str:
    # ``quote`` leaves dots untouched, so ``..`` would otherwise climb out of the
    # intended route when the URL is resolved.
    if not isinstance(value, str) or not value or value in {".", ".."}:
        raise ValueError(f"HarnessKit {name} must be a non-empty string other than '.' or '..'.")
    return quote(value, safe="")


def _thread_path(thread_id: str) -> str:
    return f"/v1/threads/{_segment(thread_id, 'thread_id')}"


def _auth_headers(
    bearer_token: str, headers: Mapping[str, str] | None = None
) -> dict[str, str]:
    result = {
        name: value for name, value in (headers or {}).items() if name.lower() != "authorization"
    }
    result["authorization"] = f"Bearer {bearer_token}"
    return result


def _is_command_receipt(value: Any) -> bool:
    return (
        isinstance(value, dict)
        and isinstance(value.get("commandId"), str)
        and isinstance(value.get("status"), str)
    )
