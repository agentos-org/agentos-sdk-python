from agentos_sdk import (
    AgentOSEventHandler,
    AppEventType,
    FunctionCallLifecycleError,
    HistoryTurnStatus,
    OpenToolAvailability,
    OpenToolProvisionFailure,
    OpenToolProvisionSuccess,
    OpenToolRegistrationStatus,
)


def test_appkit_handler_exposes_only_app_event_callback():
    handler = AgentOSEventHandler()

    assert hasattr(handler, "on_app_event")
    assert hasattr(handler, "onAppEvent")
    assert not hasattr(handler, "on_call_app")
    assert not hasattr(handler, "onCallApp")


def test_public_status_constants_match_gateway_values():
    assert OpenToolRegistrationStatus.RUNNING == "running"
    assert OpenToolRegistrationStatus.STARTING == "starting"
    assert OpenToolRegistrationStatus.NOT_FOUND == "notFound"
    assert AppEventType.TOOLKIT_PROVISION_SUCCEEDED == "toolkit.provision.succeeded"
    assert AppEventType.TOOLKIT_PROVISION_FAILED == "toolkit.provision.failed"
    assert AppEventType.TOOLKIT_TOOL_AVAILABLE == "toolkit.tool.available"
    assert AppEventType.TOOLKIT_TOOL_UNAVAILABLE == "toolkit.tool.unavailable"
    assert HistoryTurnStatus.values() == ("running", "done", "error", "stopped")


def test_function_call_lifecycle_error_keeps_safe_context():
    cause = RuntimeError("handler failed")
    error = FunctionCallLifecycleError(
        "function_call_handler_failed",
        session_id="child-1",
        call_id="call-1",
        function_name="write_html",
        callback_mode="callback",
        cause=cause,
    )

    assert error.stage == "function_call_handler_failed"
    assert error.session_id == "child-1"
    assert error.call_id == "call-1"
    assert error.function_name == "write_html"
    assert error.callback_mode == "callback"
    assert error.cause is cause
    assert "handler failed" in str(error)
    assert "arguments" not in str(error)


def test_app_event_payload_types_expose_gateway_fields():
    assert OpenToolProvisionSuccess.__required_keys__ == {
        "ref",
        "name",
        "status",
        "server",
        "id",
    }
    assert OpenToolProvisionFailure.__annotations__.keys() == {
        "ref",
        "name",
        "status",
        "error",
        "server",
    }
    assert {"ref", "name", "id", "status", "scope", "reason", "server"} <= (
        OpenToolAvailability.__annotations__.keys()
    )
