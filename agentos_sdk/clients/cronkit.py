from __future__ import annotations

from datetime import datetime
from typing import Any, Mapping

from agentos_sdk.normalizers import cron_create_defaults
from agentos_sdk.transport import ApiClient


class CronKitClient:
    def __init__(self, api_client: ApiClient | None = None) -> None:
        self.api_client = api_client or ApiClient()

    async def get_task(self, bearer_token: str, cron_id: str) -> dict[str, Any]:
        return await self.api_client.request(
            "/cronkit/task", query={"cronId": cron_id}, headers=_auth(bearer_token)
        )

    async def list_tasks(
        self,
        bearer_token: str,
        *,
        enabled: bool | None = None,
        offset: int | None = None,
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        return await self.api_client.request(
            "/cronkit/task/list",
            query={"enabled": enabled, "offset": offset, "limit": limit},
            headers=_auth(bearer_token),
        )

    async def create_task(self, bearer_token: str, request: Mapping[str, Any]) -> dict[str, Any]:
        return await self.api_client.request(
            "/cronkit/task/create",
            method="POST",
            headers=_auth(bearer_token),
            data=cron_create_defaults(request),
        )

    async def update_task(self, bearer_token: str, request: Mapping[str, Any]) -> dict[str, Any]:
        return await self.api_client.request(
            "/cronkit/task/update", method="POST", headers=_auth(bearer_token), data=dict(request)
        )

    async def delete_task(self, bearer_token: str, cron_id: str) -> dict[str, Any]:
        return await self.api_client.request(
            "/cronkit/task/delete",
            method="POST",
            headers=_auth(bearer_token),
            data={"cronId": cron_id},
        )

    async def enable_task(self, bearer_token: str, cron_id: str) -> dict[str, Any]:
        return await self._set_task_enabled(bearer_token, cron_id, True)

    async def disable_task(self, bearer_token: str, cron_id: str) -> dict[str, Any]:
        return await self._set_task_enabled(bearer_token, cron_id, False)

    async def run_task_now(
        self, bearer_token: str, cron_id: str, scheduled_at: datetime | None = None
    ) -> dict[str, Any]:
        data = {"cronId": cron_id}
        if scheduled_at:
            data["scheduledAt"] = scheduled_at.isoformat()
        return await self.api_client.request(
            "/cronkit/task/runNow", method="POST", headers=_auth(bearer_token), data=data
        )

    async def get_run(self, bearer_token: str, run_id: str) -> dict[str, Any]:
        return await self.api_client.request(
            "/cronkit/run", query={"runId": run_id}, headers=_auth(bearer_token)
        )

    async def list_runs(
        self,
        bearer_token: str,
        *,
        cron_id: str | None = None,
        after: datetime | None = None,
        before: datetime | None = None,
        offset: int | None = None,
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        return await self.api_client.request(
            "/cronkit/run/list",
            query={
                "cronId": cron_id,
                "after": after,
                "before": before,
                "offset": offset,
                "limit": limit,
            },
            headers=_auth(bearer_token),
        )

    async def list_run_messages(
        self,
        bearer_token: str,
        run_id: str,
        *,
        offset: int | None = None,
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        return await self.api_client.request(
            "/cronkit/run/messages",
            query={"runId": run_id, "offset": offset, "limit": limit},
            headers=_auth(bearer_token),
        )

    async def delete_run(self, bearer_token: str, run_id: str) -> dict[str, Any]:
        return await self.api_client.request(
            "/cronkit/run/delete",
            method="POST",
            headers=_auth(bearer_token),
            data={"runId": run_id},
        )

    async def _set_task_enabled(
        self, bearer_token: str, cron_id: str, enabled: bool
    ) -> dict[str, Any]:
        return await self.api_client.request(
            "/cronkit/task/setEnabled",
            method="POST",
            headers=_auth(bearer_token),
            data={"cronId": cron_id, "enabled": enabled},
        )

    getTask = get_task
    listTasks = list_tasks
    createTask = create_task
    updateTask = update_task
    deleteTask = delete_task
    enableTask = enable_task
    disableTask = disable_task
    runTaskNow = run_task_now
    getRun = get_run
    listRuns = list_runs
    listRunMessages = list_run_messages
    deleteRun = delete_run


def _auth(token: str) -> dict[str, str]:
    return {"authorization": f"Bearer {token}"}
