"""HTTP routes for API Gateway HTTP API (payload v2). CORS is configured on the API, not here."""

import json
from http import HTTPStatus

from aws_lambda_powertools.event_handler import APIGatewayHttpResolver, Response
from aws_lambda_powertools.event_handler.exceptions import NotFoundError
from pydantic import BaseModel

from phishai.api.auth import user_id
from phishai.api.problems import ProblemError, problem
from phishai.api.requests import (
    AnalyzeRequest,
    AttemptRequest,
    GenerateRequest,
    parse_body,
    parse_scenario_id,
    parse_scenario_type,
)
from phishai.domain.errors import (
    ModelBlockedError,
    ModelError,
    ModelUnavailableError,
    NotAVoiceScenarioError,
    PhishAIError,
    QuotaExceededError,
    ScenarioNotFoundError,
)
from phishai.observability import logger
from phishai.service import TrainingService


def _json(status: HTTPStatus, payload: object) -> Response[str]:
    return Response(
        status_code=status.value,
        content_type="application/json",
        body=json.dumps(payload, separators=(",", ":")),
    )


def _dump(model: BaseModel) -> object:
    return model.model_dump(mode="json", exclude_none=True)


def _model_problem(error: ModelError) -> str:
    if isinstance(error, ModelBlockedError):
        return "The request was blocked by the content safety policy."
    if isinstance(error, ModelUnavailableError):
        return "The model service is busy. Try again shortly."
    return "The model did not return a usable answer. Try again."


def create_app(service: TrainingService) -> APIGatewayHttpResolver:
    app = APIGatewayHttpResolver()

    def request_id() -> str | None:
        return app.current_event.request_context.request_id

    def caller() -> str:
        return user_id(app.current_event.raw_event)

    @app.get("/v1/demo/scenarios")
    def list_demo_scenarios() -> Response[str]:
        scenario_type = parse_scenario_type(app.current_event.get_query_string_value("type"))
        views = service.list_demo(scenario_type)
        return _json(HTTPStatus.OK, {"scenarios": [_dump(v) for v in views]})

    @app.post("/v1/demo/scenarios/<scenario_id>/attempts")
    def submit_demo_attempt(scenario_id: str) -> Response[str]:
        scenario_id = parse_scenario_id(scenario_id)
        body = parse_body(AttemptRequest, app.current_event.decoded_body)
        return _json(HTTPStatus.OK, _dump(service.grade_demo(scenario_id, body.verdict)))

    @app.post("/v1/scenarios")
    def generate_scenario() -> Response[str]:
        user = caller()
        body = parse_body(GenerateRequest, app.current_event.decoded_body)
        return _json(HTTPStatus.CREATED, _dump(service.generate(user, body.type)))

    @app.post("/v1/scenarios/<scenario_id>/attempts")
    def submit_attempt(scenario_id: str) -> Response[str]:
        user = caller()
        scenario_id = parse_scenario_id(scenario_id)
        body = parse_body(AttemptRequest, app.current_event.decoded_body)
        return _json(HTTPStatus.OK, _dump(service.submit(user, scenario_id, body.verdict)))

    @app.get("/v1/scenarios/<scenario_id>/audio")
    def get_scenario_audio(scenario_id: str) -> Response[str]:
        user = caller()
        link = service.audio(user, parse_scenario_id(scenario_id))
        return _json(HTTPStatus.OK, {"url": link.url, "expiresInSeconds": link.expires_in_seconds})

    @app.get("/v1/me/progress")
    def get_progress() -> Response[str]:
        return _json(HTTPStatus.OK, _dump(service.progress(caller())))

    @app.post("/v1/analyses")
    def analyze_message() -> Response[str]:
        user = caller()
        body = parse_body(AnalyzeRequest, app.current_event.decoded_body)
        return _json(HTTPStatus.OK, _dump(service.analyze(user, body.kind, body.content)))

    def handle_problem(error: ProblemError) -> Response[str]:
        return problem(error.status, error.detail, request_id())

    def handle_domain_error(error: PhishAIError) -> Response[str]:
        match error:
            case ScenarioNotFoundError():
                return problem(HTTPStatus.NOT_FOUND, "Scenario not found.", request_id())
            case NotAVoiceScenarioError():
                return problem(
                    HTTPStatus.CONFLICT, "Audio exists only for voice scenarios.", request_id()
                )
            case QuotaExceededError():
                return problem(
                    HTTPStatus.TOO_MANY_REQUESTS,
                    "Daily limit reached. It resets at midnight UTC.",
                    request_id(),
                    headers={"Retry-After": str(error.retry_after_seconds)},
                )
            case ModelError():
                logger.warning("model call failed", extra={"error": type(error).__name__})
                return problem(HTTPStatus.BAD_GATEWAY, _model_problem(error), request_id())
        return handle_unexpected(error)

    def handle_unexpected(error: Exception) -> Response[str]:
        logger.exception("unhandled error", extra={"error": type(error).__name__})
        return problem(
            HTTPStatus.INTERNAL_SERVER_ERROR, "An unexpected error occurred.", request_id()
        )

    def handle_not_found(_: NotFoundError) -> Response[str]:
        return problem(HTTPStatus.NOT_FOUND, "No such route.", request_id())

    # Registered by call rather than decorator because Powertools leaves these untyped.
    app.exception_handler(ProblemError)(handle_problem)
    app.exception_handler(PhishAIError)(handle_domain_error)
    app.exception_handler(Exception)(handle_unexpected)
    app.not_found(handle_not_found)
    return app
