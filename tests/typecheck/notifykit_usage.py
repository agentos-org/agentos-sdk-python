from typing_extensions import assert_type

from agentos_sdk import (
    AgentOSSDK,
    ApiError,
    NotifyKitEvent,
    NotifyKitLevel,
    NotifyKitNotification,
    NotifyKitPublishResult,
)


async def check_notifykit_usage(sdk: AgentOSSDK) -> None:
    event: NotifyKitEvent = {
        "eventType": "task.completed",
        "title": "Task completed",
        "message": "Your export is ready.",
        "subjectId": "export-1",
    }

    result = await sdk.notifykit.publish(request=event)
    assert_type(result, NotifyKitPublishResult)
    assert_type(result["accepted"], bool)
    assert_type(result["notification"], NotifyKitNotification)

    level: NotifyKitLevel = result["notification"]["level"]
    assert_type(level, NotifyKitLevel)
    assert_type(result["notification"]["count"], int)

    # ``subjectId`` is optional.
    minimal: NotifyKitEvent = {"eventType": "sync.completed", "title": "Done", "message": "Ok"}
    await sdk.notifykit.publish(request=minimal)

    # ``message`` is required.
    incomplete: NotifyKitEvent = {  # type: ignore[typeddict-item]
        "eventType": "sync.completed",
        "title": "Done",
    }
    del incomplete

    try:
        await sdk.notifykit.publish(request=event)
    except ApiError as error:
        assert_type(error.status, int)
        if error.status == 429:
            error.data["retryAfterSeconds"]


async def check_notifykit_low_level_client(sdk: AgentOSSDK) -> None:
    event: NotifyKitEvent = {"eventType": "task.completed", "title": "T", "message": "M"}

    result = await sdk.notifyKit.publish("token", event)

    assert_type(result, NotifyKitPublishResult)
