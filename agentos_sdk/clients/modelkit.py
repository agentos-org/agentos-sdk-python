from __future__ import annotations

import json
from pathlib import Path
from typing import Any, AsyncIterator, Mapping

from agentos_sdk.normalizers import normalize_model_info, serialize_chat_request
from agentos_sdk.transport import ApiClient, iter_sse


class ModelKitChatClient:
    def __init__(self, api_client: ApiClient) -> None:
        self.api_client = api_client
        self.base_url = f"{api_client.base_url.rstrip('/')}/modelkit/chat"

    async def create(self, request: Mapping[str, Any]) -> dict[str, Any]:
        return await self.api_client.request(
            "/modelkit/chat/v1/chat/completions",
            method="POST",
            data=serialize_chat_request(request),
        )

    async def create_stream(self, request: Mapping[str, Any]) -> AsyncIterator[dict[str, Any]]:
        payload = serialize_chat_request({**dict(request), "stream": True})
        response = await self.api_client.request_stream(
            "/modelkit/chat/v1/chat/completions",
            method="POST",
            data=payload,
        )
        async for event in iter_sse(response):
            if event.data == "[DONE]":
                return
            yield json.loads(event.data)

    async def create_remote_function_stream(
        self, request: Mapping[str, Any]
    ) -> AsyncIterator[dict[str, Any]]:
        async for chunk in self.create_stream(request):
            yield chunk

    createStream = create_stream
    createRemoteFunctionStream = create_remote_function_stream


class ModelKitEmbeddingClient:
    def __init__(self, api_client: ApiClient) -> None:
        self.api_client = api_client

    async def create(self, request: Mapping[str, Any]) -> dict[str, Any]:
        return await self.api_client.request(
            "/modelkit/embedding/v1/embeddings",
            method="POST",
            data=dict(request),
        )


class ModelKitAsrClient:
    def __init__(self, api_client: ApiClient) -> None:
        self.api_client = api_client

    async def transcribe(self, request: Mapping[str, Any]) -> dict[str, Any]:
        file_value = request["file"]
        file_name = str(request.get("fileName", "audio.bin"))
        if isinstance(file_value, (str, Path)):
            path = Path(file_value)
            file_part = (str(request.get("fileName", path.name)), path.read_bytes())
        elif isinstance(file_value, bytes):
            file_part = (file_name, file_value)
        else:
            file_part = file_value
        form_data = {
            key: json.dumps(value) if isinstance(value, (dict, list)) else str(value)
            for key, value in request.items()
            if key not in {"file", "fileName"} and value is not None
        }
        result = await self.api_client.request_multipart(
            "/modelkit/asr/v1/audio/transcriptions",
            data=form_data,
            files={"file": file_part},
        )
        if isinstance(result, dict):
            return result
        if isinstance(result, str) and result:
            try:
                decoded = json.loads(result)
            except json.JSONDecodeError:
                return {"text": result}
            return decoded if isinstance(decoded, dict) else {"text": result}
        return {}


class ModelKitTtsClient:
    def __init__(self, api_client: ApiClient) -> None:
        self.api_client = api_client

    async def synthesize(self, request: Mapping[str, Any]) -> bytes:
        return await self.api_client.request_bytes(
            "/modelkit/tts/v1/audio/speech",
            method="POST",
            data=dict(request),
            headers={"accept": "audio/*"},
        )

    async def list_voices(self) -> dict[str, Any]:
        result = await self.api_client.request("/modelkit/tts/v1/audio/voices")
        return result if isinstance(result, dict) else {}

    listVoices = list_voices


class ModelKitClient:
    def __init__(self, api_client: ApiClient | None = None) -> None:
        self.api_client = api_client or ApiClient()
        self.chat = ModelKitChatClient(self.api_client)
        self.embedding = ModelKitEmbeddingClient(self.api_client)
        self.asr = ModelKitAsrClient(self.api_client)
        self.tts = ModelKitTtsClient(self.api_client)

    async def list_models(self) -> list[dict[str, Any]]:
        data = await self.api_client.request("/modelkit/models")
        return [normalize_model_info(item) for item in data]

    async def list_models_by_task(self, task: str) -> list[dict[str, Any]]:
        return [model for model in await self.list_models() if model["task"] == task]

    listModels = list_models
    listModelsByTask = list_models_by_task
