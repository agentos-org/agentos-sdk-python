import json

import httpx
import pytest

from agentos_sdk.clients.modelkit import ModelKitClient
from agentos_sdk.transport import ApiClient


@pytest.mark.asyncio
async def test_chat_create_serializes_openai_style_fields():
    captured = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(request.content.decode())
        return httpx.Response(200, json={"id": "chatcmpl-1", "choices": []})

    modelkit = ModelKitClient(
        ApiClient(http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    )

    await modelkit.chat.create(
        {"model": "gpt", "messages": [], "maxTokens": 128, "toolChoice": "auto"}
    )

    assert captured["body"]["max_tokens"] == 128
    assert captured["body"]["tool_choice"] == "auto"


@pytest.mark.asyncio
async def test_chat_stream_yields_until_done():
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            content=(
                'data: {"id":"chunk-1","choices":[]}\n\n'
                'data: {"id":"chunk-2","choices":[]}\n\n'
                "data: [DONE]\n\n"
            ),
            headers={"content-type": "text/event-stream"},
        )

    modelkit = ModelKitClient(
        ApiClient(http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    )
    chunks = [chunk async for chunk in modelkit.chat.create_stream({"model": "gpt", "messages": []})]

    assert [chunk["id"] for chunk in chunks] == ["chunk-1", "chunk-2"]


@pytest.mark.asyncio
async def test_asr_multipart_and_tts_binary_requests():
    seen = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/audio/transcriptions"):
            seen["asr_content_type"] = request.headers["content-type"]
            body = request.content.decode(errors="replace")
            seen["asr_body"] = body
            return httpx.Response(200, json={"text": "hello"})
        if request.url.path.endswith("/audio/speech"):
            seen["tts_accept"] = request.headers["accept"]
            seen["tts_body"] = json.loads(request.content.decode())
            return httpx.Response(200, content=b"audio-bytes")
        raise AssertionError(f"Unhandled {request.method} {request.url.path}")

    modelkit = ModelKitClient(
        ApiClient(http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    )

    transcript = await modelkit.asr.transcribe({"model": "asr", "file": b"abc", "fileName": "a.wav"})
    audio = await modelkit.tts.synthesize({"model": "tts", "input": "hi", "voice": "default"})

    assert transcript == {"text": "hello"}
    assert "multipart/form-data" in seen["asr_content_type"]
    assert 'name="model"' in seen["asr_body"]
    assert seen["tts_accept"] == "audio/*"
    assert seen["tts_body"]["input"] == "hi"
    assert audio == b"audio-bytes"
