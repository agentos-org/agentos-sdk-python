from typing import cast

from agentos_sdk import (
    AgentOSSDK,
    AppModel,
    AppModelRegistration,
    AppModelUpdate,
    AppModelWriteResult,
    DecisionChoiceQuestion,
    DecisionQuestion,
    DecisionRequest,
    DecisionResponse,
    Modality,
    ModelSource,
    ModelTask,
)

# Decision questions are TypedDicts discriminated by ``type``.
questions: dict[str, DecisionQuestion] = {
    "route": {
        "type": "choice",
        "instructions": "Which team?",
        "criteria": {"billing": "Payments", "support": "Delivery problems"},
    },
    "urgency": {"type": "score", "instructions": "How urgent?", "criteria": ["low", "mid", "high"]},
    "angry": {"type": "noul", "instructions": "Is the user angry?"},
    "angry_with_hints": {
        "type": "noul",
        "instructions": "Is the user angry?",
        "criteria": {"true": "yes", "false": "no"},
    },
}

request: DecisionRequest = {
    "model": "systemone",
    "state": {"text": "hello"},
    "questions": questions,
    "images": ["data:image/png;base64,AAAA"],
}

# Choice criteria must map option -> description, not a list.
invalid_question: DecisionChoiceQuestion = {
    "type": "choice",
    "instructions": "invalid",
    "criteria": ["a", "b"],  # type: ignore[typeddict-item]
}

# The owning bundle cannot be changed on update.
invalid_update: AppModelUpdate = {"appBundleId": "com.other.app"}  # type: ignore[typeddict-unknown-key]

# ``decision`` is a first-class task and ``decisions`` an output modality.
task: ModelTask = "decision"
modality: Modality = "decisions"

# ``source`` is the mutually exclusive origin of a model.
source: ModelSource = "app"
invalid_source: ModelSource = "system"  # type: ignore[assignment]

# The gateway generates the model id; it is not part of the registration.
registration: AppModelRegistration = {"name": "router", "modelEndpoints": ["/v1/chat/completions"], "baseUrl": "http://localhost:9000"}
invalid_registration: AppModelRegistration = {"name": "router", "modelEndpoints": ["/v1/chat/completions"], "baseUrl": "http://localhost:9000", "id": "router"}  # type: ignore[typeddict-unknown-key]
full_registration: AppModelRegistration = {
    "name": "router",
    "task": "decision",
    "modelEndpoints": ["/v1/systemone"],
    "baseUrl": "http://127.0.0.1:9000",
    "apiKey": "secret",
    "capabilities": {"reasoning": False},
    "appBundleId": "com.demo.app",
}
update: AppModelUpdate = {"description": "Routes tickets"}


async def check_modelkit_usage(sdk: AgentOSSDK) -> None:
    # Requests are TypedDicts; responses are plain dicts that can be cast.
    response = cast(DecisionResponse, await sdk.modelkit.decision.create(request))
    response["answers"]["route"].get("choice")

    registered = cast(
        AppModelWriteResult, await sdk.modelkit.register_app_model(request=registration)
    )
    registered.get("updated")
    model_id = registered.get("id")
    assert model_id is not None
    await sdk.modelkit.update_app_model(model_id=model_id, request=update)
    await sdk.modelkit.toggle_app_model(model_id=model_id)
    await sdk.modelkit.unregister_app_model(model_id=model_id)

    app_models = cast(list[AppModel], await sdk.modelkit.list_app_models())
    app_models[0]["id"]
    app_models[0]["appBundleId"]
    app_models[0]["hasApiKey"]

    await sdk.modelkit.registerAppModel(request=full_registration)
    await sdk.modelkit.listAppModels()
