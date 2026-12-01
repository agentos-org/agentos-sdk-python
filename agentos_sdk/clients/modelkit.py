from __future__ import annotations

import json
from pathlib import Path
from typing import Any, AsyncIterator, Mapping
from urllib.parse import quote

from agentos_sdk.normalizers import (
    normalize_app_model,
    normalize_model_info,
    serialize_chat_request,
)
from agentos_sdk.protocol import AppModelRegistration, AppModelUpdate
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


class ModelKitDecisionClient:
    """Typed-question decisions via ``POST /modelkit/decision``.

    Decision models (``task: "decision"``, llama.cpp ``/v1/systemone``) score
    caller-provided options instead of generating text. No app token needed.
    """

    def __init__(self, api_client: ApiClient) -> None:
        self.api_client = api_client

    async def create(self, request: Mapping[str, Any]) -> dict[str, Any]:
        return await self.api_client.request(
            "/modelkit/decision",
            method="POST",
            data=dict(request),
        )


class ModelKitClient:
    """Task-oriented ModelKit client.

    App-model write methods take the AppKit ``bearer_token`` explicitly; use
    ``AgentOSSDK.modelkit`` to have it attached and refreshed automatically.
    """

    def __init__(self, api_client: ApiClient | None = None) -> None:
        self.api_client = api_client or ApiClient()
        self.chat = ModelKitChatClient(self.api_client)
        self.embedding = ModelKitEmbeddingClient(self.api_client)
        self.asr = ModelKitAsrClient(self.api_client)
        self.tts = ModelKitTtsClient(self.api_client)
        self.decision = ModelKitDecisionClient(self.api_client)

    async def list_models(self) -> list[dict[str, Any]]:
        data = await self.api_client.request("/modelkit/models")
        return [normalize_model_info(item) for item in data]

    async def list_models_by_task(self, task: str) -> list[dict[str, Any]]:
        return [model for model in await self.list_models() if model["task"] == task]

    async def list_app_models(self) -> list[dict[str, Any]]:
        """List models registered by apps (``GET /modelkit/app-models``).

        Public endpoint, no token required. Disabled models are included; check
        ``isDisabled``.
        """
        data = await self.api_client.request("/modelkit/app-models")
        return [normalize_app_model(item) for item in data]

    async def register_app_model(
        self, bearer_token: str, request: AppModelRegistration
    ) -> dict[str, Any]:
        """Register (or replace) an app model (``POST /modelkit/app-models``).

        The gateway generates the model id from the app's bundle ID and the
        model ``name`` and returns it as ``id``; store it to maintain the model
        and as the ``model`` of requests. Registering a ``name`` the app already
        registered replaces that model and returns the same id (``updated`` is
        true).

        Raises ``ApiError`` with status 401 (missing/invalid token), 403
        (``appBundleId`` mismatch), 409 (the id derived from ``name`` is still
        held by a renamed model of the same app) or 400 (invalid body, missing
        ``name``, unknown ``task``, or a bundle ID outside ``[A-Za-z0-9._-]`` or
        over 128 characters).
        """
        return await self.api_client.request(
            "/modelkit/app-models",
            method="POST",
            headers=_auth(bearer_token),
            data=dict(request),
        )

    async def update_app_model(
        self, bearer_token: str, model_id: str, request: AppModelUpdate
    ) -> dict[str, Any]:
        """Partially update an owned app model (``PUT /modelkit/app-models/<id>``).

        ``model_id`` is the id returned by ``register_app_model``, looked up only
        among the calling app's models; an unknown id is a 404. Renaming the
        model keeps its id; a ``name`` already used by another model of the app
        is a 409.
        """
        return await self.api_client.request(
            _app_model_path(model_id),
            method="PUT",
            headers=_auth(bearer_token),
            data=dict(request),
        )

    async def unregister_app_model(self, bearer_token: str, model_id: str) -> dict[str, Any]:
        """Remove an owned app model (``DELETE /modelkit/app-models/<id>``)."""
        return await self.api_client.request(
            _app_model_path(model_id),
            method="DELETE",
            headers=_auth(bearer_token),
        )

    async def toggle_app_model(self, bearer_token: str, model_id: str) -> dict[str, Any]:
        """Flip an owned app model between enabled and disabled
        (``POST /modelkit/app-models/<id>/toggle``)."""
        return await self.api_client.request(
            f"{_app_model_path(model_id)}/toggle",
            method="POST",
            headers=_auth(bearer_token),
        )

    listModels = list_models
    listModelsByTask = list_models_by_task
    listAppModels = list_app_models
    registerAppModel = register_app_model
    updateAppModel = update_app_model
    unregisterAppModel = unregister_app_model
    toggleAppModel = toggle_app_model


def _app_model_path(model_id: str) -> str:
    return f"/modelkit/app-models/{quote(model_id, safe='')}"


def _auth(token: str) -> dict[str, str]:
    return {"authorization": f"Bearer {token}"}
