from __future__ import annotations

from typing import Any, AsyncIterator, Mapping

from agentos_sdk.normalizers import (
    normalize_agent_event_name,
    normalize_capability,
    normalize_simple_capability,
    normalize_user_task,
)
from agentos_sdk.protocol import AgentMessage, HistoryTurnSummary
from agentos_sdk.transport import ApiClient, SseEvent, iter_sse


class AgentKitClient:
    def __init__(self, api_client: ApiClient | None = None) -> None:
        self.api_client = api_client or ApiClient()

    async def get_version(self, bearer_token: str) -> dict[str, Any]:
        return await self.api_client.request("/agentkit/version", headers=_auth(bearer_token))

    async def get_agent(self, bearer_token: str, agent_id: str) -> dict[str, Any]:
        return await self.api_client.request(
            "/agentkit/agent", query={"agentId": agent_id}, headers=_auth(bearer_token)
        )

    async def create_agent(self, bearer_token: str, agent: Mapping[str, Any]) -> dict[str, Any]:
        return await self.api_client.request(
            "/agentkit/agent/create",
            method="POST",
            headers=_auth(bearer_token),
            data=dict(agent),
        )

    async def update_agent(
        self, bearer_token: str, agent_id: str, agent: Mapping[str, Any]
    ) -> dict[str, Any]:
        return await self.api_client.request(
            "/agentkit/agent/update",
            method="POST",
            query={"agentId": agent_id},
            headers=_auth(bearer_token),
            data=dict(agent),
        )

    async def delete_agent(self, bearer_token: str, agent_id: str) -> dict[str, Any]:
        return await self.api_client.request(
            "/agentkit/agent/delete", query={"agentId": agent_id}, headers=_auth(bearer_token)
        )

    async def init_session(
        self,
        bearer_token: str,
        *,
        agent_id: str | None = None,
        capability: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        return await self.api_client.request(
            "/agentkit/initSession",
            method="POST",
            query={"agentId": agent_id} if agent_id else None,
            headers=_auth(bearer_token),
            data=normalize_capability(capability) if capability else None,
        )

    async def init_simple(
        self, bearer_token: str, simple_capability: Mapping[str, Any]
    ) -> dict[str, Any]:
        return await self.api_client.request(
            "/agentkit/initSimple",
            method="POST",
            headers=_auth(bearer_token),
            data=normalize_simple_capability(simple_capability),
        )

    async def chat(
        self, bearer_token: str, session_id: str, user_task: Mapping[str, Any]
    ) -> AsyncIterator[SseEvent]:
        response = await self.api_client.request_stream(
            "/agentkit/chat",
            method="POST",
            query={"sessionId": session_id},
            headers=_auth(bearer_token),
            data=normalize_user_task(user_task),
        )
        async for event in iter_sse(response):
            yield SseEvent(normalize_agent_event_name(event.event), event.data, event.id)

    async def chat_simple(
        self, bearer_token: str, session_id: str, user_task: Mapping[str, Any]
    ) -> dict[str, Any]:
        return await self.api_client.request(
            "/agentkit/chat/simple",
            method="POST",
            query={"sessionId": session_id},
            headers=_auth(bearer_token),
            data=normalize_user_task(user_task),
        )

    async def history(
        self,
        bearer_token: str,
        session_id: str,
        *,
        page: int | None = None,
        page_size: int | None = None,
    ) -> list[AgentMessage]:
        return await self.api_client.request(
            "/agentkit/history",
            query={"sessionId": session_id, "page": page, "pageSize": page_size},
            headers=_auth(bearer_token),
        )

    async def history_summary(
        self,
        bearer_token: str,
        session_id: str,
        *,
        page: int = 1,
        page_size: int = 30,
    ) -> list[HistoryTurnSummary]:
        page, page_size = _history_pagination(page, page_size)
        return await self.api_client.request(
            "/agentkit/history/summary",
            query={"sessionId": session_id, "page": page, "pageSize": page_size},
            headers=_auth(bearer_token),
        )

    async def history_process(
        self,
        bearer_token: str,
        session_id: str,
        original_task_id: str,
        *,
        page: int = 1,
        page_size: int = 50,
    ) -> list[AgentMessage]:
        if not original_task_id.strip():
            raise ValueError("original_task_id must not be empty")
        page, page_size = _history_pagination(page, page_size)
        return await self.api_client.request(
            "/agentkit/history/process",
            query={
                "sessionId": session_id,
                "originalTaskId": original_task_id,
                "page": page,
                "pageSize": page_size,
            },
            headers=_auth(bearer_token),
        )

    async def stop(
        self, bearer_token: str, session_id: str, task_id: str | None = None
    ) -> dict[str, Any]:
        return await self.api_client.request(
            "/agentkit/stop",
            query={"sessionId": session_id, "taskId": task_id},
            headers=_auth(bearer_token),
        )

    async def clear(self, bearer_token: str, session_id: str) -> dict[str, Any]:
        return await self.api_client.request(
            "/agentkit/clear", query={"sessionId": session_id}, headers=_auth(bearer_token)
        )

    async def callback(
        self, bearer_token: str, session_id: str, tool_return: Mapping[str, Any]
    ) -> dict[str, Any]:
        return await self.api_client.request(
            "/agentkit/callback",
            method="POST",
            query={"sessionId": session_id},
            headers=_auth(bearer_token),
            data=dict(tool_return),
        )

    async def stream_callback(
        self, bearer_token: str, session_id: str, event_tool_return: Mapping[str, Any]
    ) -> dict[str, Any]:
        return await self.api_client.request(
            "/agentkit/streamCallback",
            method="POST",
            query={"sessionId": session_id},
            headers=_auth(bearer_token),
            data=dict(event_tool_return),
        )

    getVersion = get_version
    getAgent = get_agent
    createAgent = create_agent
    updateAgent = update_agent
    deleteAgent = delete_agent
    initSession = init_session
    initSimple = init_simple
    chatSimple = chat_simple
    historySummary = history_summary
    historyProcess = history_process
    streamCallback = stream_callback


def _auth(token: str) -> dict[str, str]:
    return {"authorization": f"Bearer {token}"}


def _history_pagination(page: int, page_size: int) -> tuple[int, int]:
    if isinstance(page, bool) or not isinstance(page, int) or page <= 0:
        raise ValueError("page must be a positive integer")
    if (
        isinstance(page_size, bool)
        or not isinstance(page_size, int)
        or not 1 <= page_size <= 200
    ):
        raise ValueError("page_size must be an integer between 1 and 200")
    return page, page_size
