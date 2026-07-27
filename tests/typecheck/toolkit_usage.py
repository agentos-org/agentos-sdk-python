from typing import Any

from typing_extensions import reveal_type

from agentos_sdk import AgentOSSDK


async def check_toolkit_usage(
    sdk: AgentOSSDK,
    function_call: dict[str, Any],
) -> None:
    tools = await sdk.toolkit.list_tool()
    definition = await sdk.toolkit.load_tool("tool-id")
    result = await sdk.toolkit.call("tool-id", function_call)

    tools[0]["id"] if tools else None
    definition.to_json() if definition else None
    result.get("result")

    stream = sdk.toolkit.stream_call("tool-id", function_call)
    try:
        async for event in stream:
            reveal_type(event)
    finally:
        await stream.aclose()

    camel_stream = sdk.toolkit.streamCall("tool-id", function_call)
    await camel_stream.aclose()
