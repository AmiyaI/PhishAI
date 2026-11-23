"""HTTP routes for API Gateway HTTP API (payload v2). CORS is configured on the API, not here."""

import json
from http import HTTPStatus

from aws_lambda_powertools.event_handler import APIGatewayHttpResolver, Response
from aws_lambda_powertools.event_handler.exceptions import NotFoundError
from pydantic import BaseModel

from phishai.api.auth import user_id
from phishai.api.problems import ProblemCode, ProblemError, problem
from phishai.api.requests import (
    AnalyzeRequest,
    AttemptRequest,
    GenerateRequest,
    RequestBody,
    parse_body,
    parse_scenario_id,
    parse_scenario_type,
)
from phishai.domain.errors import (
    ContentBlockedError,
    NotAVoiceScenarioError,
    PhishAIError,
    QuotaExceededError,
    ScenarioNotFoundError,
    ServiceBusyError,
    UpstreamError,
    UpstreamUnavailableError,
)
from phishai.domain.quota import QuotaKind, QuotaScope
from phishai.observability import error_fields, logger
from phishai.service import TrainingService


def _json(status: HTTPStatus, payload: object) -> Response[str]:
    return Response(
        status_code=status.value,
        content_type="application/json",
        body=json.dumps(payload, separators=(",", ":")),
    )


def _dump(model: BaseModel) -> object:
    return model.model_dump(mode="json", exclude_none=True)


_QUOTA_SUBJECT = {QuotaKind.MODEL: "scenario and analysis", QuotaKind.AUDIO: "audio"}


def _quota_detail(error: QuotaExceededError) -> str:
    subject = _QUOTA_SUBJECT[error.kind]
    if error.scope is QuotaScope.GLOBAL:
        return (
            f"PhishAI has reached today's {subject} limit for everyone. It resets at midnight UTC."
        )
    return f"You have used today's {subject} limit. It resets at midnight UTC."


def _upstream_detail(error: UpstreamError) -> str:
    if isinstance(error, UpstreamUnavailableError):
        return "A service PhishAI depends on is busy or did not answer. Try again shortly."
    return "The model did not return a usable answer. Try again."


def _retry_after(seconds: int) -> dict[str, str]:
    return {"Retry-After": str(seconds)}


# Code, detail, headers and the problem's extension members.
type Documented = tuple[ProblemCode, str, dict[str, str] | None, dict[str, object] | None]


def _retry_later_problem(error: PhishAIError) -> Documented | None:
    """Refusals that tell the client when to try again (Retry-After)."""
    match error:
        case QuotaExceededError():
            return (
                ProblemCode.QUOTA_EXCEEDED,
                _quota_detail(error),
                _retry_after(error.retry_after_seconds),
                # Which limit refused the call, so clients need not parse detail.
                {"quota": {"kind": error.kind.value, "scope": error.scope.value}},
            )
        case ServiceBusyError():
            logger.warning("storage busy", extra={"retry_after": error.retry_after_seconds})
            return (
                ProblemCode.SERVICE_UNAVAILABLE,
                "PhishAI is busy right now. Nothing was saved or counted; try again shortly.",
                _retry_after(error.retry_after_seconds),
                None,
            )
    return None


def _domain_problem(error: PhishAIError) -> Documented | None:
    """The documented problem for an expected failure, or None if it is not one."""
    match error:
        case ScenarioNotFoundError():
            return ProblemCode.NOT_FOUND, "Scenario not found.", None, None
        case NotAVoiceScenarioError():
            return ProblemCode.CONFLICT, "Audio exists only for voice scenarios.", None, None
        case ContentBlockedError():
            logger.info("content blocked by the guardrail")
            return (
                ProblemCode.CONTENT_BLOCKED,
                "The request was blocked by the content safety policy.",
                None,
                None,
            )
        case UpstreamError():
            logger.warning("upstream call failed", extra={"error": type(error).__name__})
            return ProblemCode.UPSTREAM_ERROR, _upstream_detail(error), None, None
    return _retry_later_problem(error)


def create_app(service: TrainingService) -> APIGatewayHttpResolver:
    app = APIGatewayHttpResolver()

    def request_id() -> str | None:
        return app.current_event.request_context.request_id

    def caller() -> str:
        return user_id(app.current_event.raw_event)

    def request_body[M: RequestBody](model: type[M]) -> M:
        # The raw body, not Powertools' decoded_body: decoding is validation and must
        # turn bad bytes into a 400 (see parse_body).
        event = app.current_event
        return parse_body(model, event.body, base64_encoded=event.is_base64_encoded is True)

    @app.get("/v1/demo/scenarios")
    def list_demo_scenarios() -> Response[str]:
        scenario_type = parse_scenario_type(app.current_event.get_query_string_value("type"))
        views = service.list_demo(scenario_type)
        return _json(HTTPStatus.OK, {"scenarios": [_dump(v) for v in views]})

    @app.post("/v1/demo/scenarios/<scenario_id>/attempts")
    def submit_demo_attempt(scenario_id: str) -> Response[str]:
        scenario_id = parse_scenario_id(scenario_id)
        body = request_body(AttemptRequest)
        return _json(HTTPStatus.OK, _dump(service.grade_demo(scenario_id, body.verdict)))

    @app.post("/v1/scenarios")
    def generate_scenario() -> Response[str]:
        user = caller()
        body = request_body(GenerateRequest)
        return _json(HTTPStatus.CREATED, _dump(service.generate(user, body.type)))

    @app.post("/v1/scenarios/<scenario_id>/attempts")
    def submit_attempt(scenario_id: str) -> Response[str]:
        user = caller()
        scenario_id = parse_scenario_id(scenario_id)
        body = request_body(AttemptRequest)
        return _json(HTTPStatus.OK, _dump(service.submit(user, scenario_id, body.verdict)))

    @app.post("/v1/scenarios/<scenario_id>/audio")
    def create_scenario_audio(scenario_id: str) -> Response[str]:
        user = caller()
        link = service.audio(user, parse_scenario_id(scenario_id))
        return _json(HTTPStatus.OK, {"url": link.url, "expiresInSeconds": link.expires_in_seconds})

    @app.get("/v1/me/progress")
    def get_progress() -> Response[str]:
        return _json(HTTPStatus.OK, _dump(service.progress(caller())))

    @app.post("/v1/analyses")
    def analyze_message() -> Response[str]:
        user = caller()
        body = request_body(AnalyzeRequest)
        return _json(HTTPStatus.OK, _dump(service.analyze(user, body.kind, body.content)))

    def handle_problem(error: ProblemError) -> Response[str]:
        return problem(error.code, error.detail, request_id())

    def handle_domain_error(error: PhishAIError) -> Response[str]:
        documented = _domain_problem(error)
        if documented is None:
            return handle_unexpected(error)
        code, detail, headers, extensions = documented
        return problem(code, detail, request_id(), headers=headers, extensions=extensions)

    def handle_unexpected(error: Exception) -> Response[str]:
        # No exc_info: a traceback ends in the exception's message, which may hold request
        # content. error_fields keeps the type, AWS error code and frames only.
        logger.error("unhandled error", extra=error_fields(error))
        return problem(ProblemCode.INTERNAL_ERROR, "An unexpected error occurred.", request_id())

    def handle_not_found(_: NotFoundError) -> Response[str]:
        return problem(ProblemCode.NOT_FOUND, "No such route.", request_id())

    # Registered by call rather than decorator because Powertools leaves these untyped.
    app.exception_handler(ProblemError)(handle_problem)
    app.exception_handler(PhishAIError)(handle_domain_error)
    app.exception_handler(Exception)(handle_unexpected)
    app.not_found(handle_not_found)
    return app
