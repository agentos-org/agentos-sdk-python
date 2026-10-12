from collections.abc import AsyncGenerator
from typing import Any

import httpx
from typing_extensions import assert_type

from agentos_sdk import (
    AgentOSSDK,
    HarnessKitCommand,
    HarnessKitCommandReceipt,
    HarnessKitEngineSwitchResult,
    HarnessKitEvent,
    HarnessKitHealth,
    HarnessKitOperationalSnapshot,
    HarnessKitRunAccepted,
    HarnessKitRunRequest,
    HarnessKitRunResult,
    HarnessKitRuntimeInfo,
    HarnessKitThreadDeleteResult,
    HarnessKitThreadRenameResult,
    HarnessKitThreadSnapshot,
)


async def check_harnesskit_usage(sdk: AgentOSSDK) -> None:
    harness = sdk.harnesskit

    assert_type(await harness.health(), HarnessKitHealth)
    assert_type(await harness.get_runtime(), HarnessKitRuntimeInfo)
    assert_type(await harness.switch_engine(engine="codex"), HarnessKitEngineSwitchResult)
    assert_type(await harness.list_threads(), list[HarnessKitThreadSnapshot])
    assert_type(await harness.get_thread(thread_id="thread-1"), HarnessKitThreadSnapshot)
    assert_type(
        await harness.rename_thread(thread_id="thread-1", title="Title"),
        HarnessKitThreadRenameResult,
    )
    assert_type(await harness.delete_thread(thread_id="thread-1"), HarnessKitThreadDeleteResult)

    request: HarnessKitRunRequest = {
        "requestId": "request-1",
        "goal": "hello",
        "llmConfig": {"model": "model-1"},
    }
    accepted = await harness.start_run(thread_id="thread-1", request=request)
    assert_type(accepted, HarnessKitRunAccepted)

    command: HarnessKitCommand = {"type": "stop_turn", "commandId": "command-1"}
    receipt = await harness.submit_command(thread_id="thread-1", command=command)
    assert_type(receipt, HarnessKitCommandReceipt)
    assert_type(receipt["status"], str)

    events = harness.events(thread_id="thread-1", after_sequence=12, run_id=accepted["runId"])
    assert_type(events, AsyncGenerator[HarnessKitEvent, None])
    try:
        async for event in events:
            assert_type(event, HarnessKitEvent)
            assert_type(event["sequence"], int)
            assert_type(event["data"], dict[str, Any])
    finally:
        await events.aclose()

    assert_type(await harness.get_run_result(run_id=accepted["runId"]), HarnessKitRunResult)
    assert_type(await harness.get_operational_snapshot(), HarnessKitOperationalSnapshot)

    await harness.request("/v1/custom", method="POST", data={"key": "value"})
    response = await harness.request_stream("/v1/custom/stream")
    assert_type(response, httpx.Response)
    await response.aclose()

    # camelCase aliases keep the same signatures.
    assert_type(await harness.getRuntime(), HarnessKitRuntimeInfo)
    assert_type(await harness.listThreads(), list[HarnessKitThreadSnapshot])
    assert_type(await harness.getRunResult(run_id="run-1"), HarnessKitRunResult)
    camel_events = harness.events(thread_id="thread-1")
    await camel_events.aclose()


async def check_harnesskit_low_level_client(sdk: AgentOSSDK) -> None:
    client = sdk.harnessKit

    assert_type(await client.health("token"), HarnessKitHealth)
    assert_type(await client.get_thread("token", "thread-1"), HarnessKitThreadSnapshot)
    assert_type(await client.getThread("token", "thread-1"), HarnessKitThreadSnapshot)

    events = client.events("token", "thread-1", after_sequence=0)
    assert_type(events, AsyncGenerator[HarnessKitEvent, None])
    await events.aclose()

    response = await client.open_events("token", "thread-1")
    assert_type(response, httpx.Response)
    await response.aclose()
