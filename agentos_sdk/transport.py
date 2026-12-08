from __future__ import annotations

from dataclasses import dataclass
from typing import Any, AsyncGenerator, Iterable, Mapping
from urllib.parse import urljoin

import httpx


@dataclass(frozen=True)
class SseEvent:
    event: str
    data: str
    id: str | None = None


class ApiError(Exception):
    def __init__(self, message: str, status: int, data: Any) -> None:
        super().__init__(message)
        self.status = status
        self.data = data


class ApiClient:
    def __init__(
        self,
        base_url: str | None = None,
        connect_timeout: float = 5.0,
        receive_timeout: float = 10.0,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.base_url = base_url or "http://localhost:8888"
        timeout = httpx.Timeout(receive_timeout, connect=connect_timeout)
        self._client = http_client or httpx.AsyncClient(timeout=timeout)
        self._owns_client = http_client is None

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def request(
        self,
        path: str,
        *,
        method: str | None = None,
        query: Mapping[str, Any] | None = None,
        data: Any = None,
        headers: Mapping[str, str] | None = None,
        allow_redirects: bool | None = None,
    ) -> Any:
        response = await self._client.request(
            method or ("GET" if data is None else "POST"),
            self.build_url(path),
            params=_request_params(query),
            json=data if data is not None else None,
            headers=dict(headers or {}),
            follow_redirects=(
                self._client.follow_redirects if allow_redirects is None else allow_redirects
            ),
        )
        if allow_redirects is False and response.is_redirect:
            raise ApiError("Unexpected redirect", response.status_code, None)
        return self._parse_response(response)

    async def request_stream(
        self,
        path: str,
        *,
        method: str | None = None,
        query: Mapping[str, Any] | None = None,
        data: Any = None,
        headers: Mapping[str, str] | None = None,
    ) -> httpx.Response:
        request = self._client.build_request(
            method or ("GET" if data is None else "POST"),
            self.build_url(path),
            params=_request_params(query),
            json=data if data is not None else None,
            headers=dict(headers or {}),
            extensions={"timeout": {"read": None}},
        )
        response = await self._client.send(request, stream=True)
        if response.is_error:
            body = await _read_body(response)
            await response.aclose()
            raise ApiError(
                f"Request failed with status {response.status_code}",
                response.status_code,
                body,
            )
        return response

    async def request_bytes(
        self,
        path: str,
        *,
        method: str = "GET",
        data: Any = None,
        headers: Mapping[str, str] | None = None,
    ) -> bytes:
        response = await self._client.request(
            method,
            self.build_url(path),
            json=data if data is not None else None,
            headers=dict(headers or {}),
        )
        if response.is_error:
            raise ApiError(
                f"Request failed with status {response.status_code}",
                response.status_code,
                _decode_body(response),
            )
        return response.content

    async def request_multipart(
        self,
        path: str,
        *,
        data: Mapping[str, Any],
        files: Mapping[str, Any],
    ) -> Any:
        response = await self._client.post(self.build_url(path), data=data, files=files)
        if response.is_error:
            raise ApiError(
                f"Request failed with status {response.status_code}",
                response.status_code,
                _decode_body(response),
            )
        return _decode_body(response)

    def build_url(self, path: str) -> str:
        normalized_base = self.base_url if self.base_url.endswith("/") else f"{self.base_url}/"
        normalized_path = path[1:] if path.startswith("/") else path
        return urljoin(normalized_base, normalized_path)

    def _parse_response(self, response: httpx.Response) -> Any:
        body = _decode_body(response)
        if response.is_error:
            raise ApiError(
                f"Request failed with status {response.status_code}",
                response.status_code,
                body,
            )
        return body


async def iter_sse(response: httpx.Response) -> AsyncGenerator[SseEvent, None]:
    buffer: list[str] = []
    try:
        async for line in response.aiter_lines():
            buffer.append(line)
            if line == "":
                for event in parse_sse_lines(buffer):
                    yield event
                buffer.clear()
        if buffer:
            for event in parse_sse_lines(buffer):
                yield event
    finally:
        await response.aclose()


def _field_value(line: str, prefix: str) -> str:
    value = line[len(prefix) :]
    return value[1:] if value.startswith(" ") else value


def parse_sse_lines(lines: Iterable[str]) -> Iterable[SseEvent]:
    current_event = ""
    current_id: str | None = None
    current_data: list[str] = []
    for raw_line in lines:
        line = raw_line[:-1] if raw_line.endswith("\r") else raw_line
        if line.startswith("event:"):
            current_event = _field_value(line, "event:")
        elif line.startswith("data:"):
            current_data.append(_field_value(line, "data:"))
        elif line.startswith("id:"):
            current_id = _field_value(line, "id:")
        elif line == "" and current_data:
            yield SseEvent(
                event=current_event or "message",
                data="\n".join(current_data),
                id=current_id,
            )
            current_event = ""
            current_id = None
            current_data = []
    if current_data:
        yield SseEvent(
            event=current_event or "message",
            data="\n".join(current_data),
            id=current_id,
        )


async def _read_body(response: httpx.Response) -> Any:
    content = await response.aread()
    if not content:
        return None
    text = content.decode(errors="replace")
    try:
        return response.json()
    except ValueError:
        return text


def _decode_body(response: httpx.Response) -> Any:
    if not response.content:
        return None
    try:
        return response.json()
    except ValueError:
        return response.text


def _clean_query(query: Mapping[str, Any] | None) -> dict[str, str]:
    if not query:
        return {}
    return {
        key: value.isoformat() if hasattr(value, "isoformat") else str(value)
        for key, value in query.items()
        if value is not None and value != ""
    }


def _request_params(query: Mapping[str, Any] | None) -> dict[str, str] | None:
    # httpx replaces a URL's own query string with ``params`` even when ``params``
    # is empty, so only pass it when there is something to send.
    return _clean_query(query) or None
