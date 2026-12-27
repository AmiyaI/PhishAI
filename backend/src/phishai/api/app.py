"""HTTP routes for API Gateway HTTP API (payload v2). CORS is configured on the API, not here."""

import base64
import binascii
import json
from collections.abc import Callable, Mapping
from http import HTTPStatus
from types import MappingProxyType
from typing import Any, Protocol

from aws_lambda_powertools.event_handler import APIGatewayHttpResolver, Response
from aws_lambda_powertools.event_handler.exceptions import NotFoundError
from pydantic import BaseModel

from phishai.api.auth import user_id
from phishai.api.problems import ProblemCode, ProblemError, problem
from phishai.api.requests import (
    NO_OPEN_ROUND,
    AddBrandWatchDomainRequest,
    AnalyzeRequest,
    AttemptRequest,
    CheckoutSessionRequest,
    CompleteRoundRequest,
    CorrectionRequest,
    CreateInviteRequest,
    CreateOrgRequest,
    GenerateRequest,
    IssueCertificateRequest,
    JoinOrgRequest,
    PortalSessionRequest,
    RequestBody,
    ReviewAnswerRequest,
    StartRoundRequest,
    WaitlistJoinRequest,
    parse_body,
    parse_certificate_id,
    parse_item_id,
    parse_org_id,
    parse_records_cursor,
    parse_round_id,
    parse_scenario_id,
    parse_scenario_type,
    parse_user_id_param,
)
from phishai.b2b_service import (
    B2BConflictProblemError,
    B2BNotFoundError,
    B2BService,
    B2BValidationError,
    WebhookSignatureError,
)
from phishai.domain.errors import (
    ContentBlockedError,
    CountedNotSavedError,
    ForbiddenError,
    NotAVoiceScenarioError,
    PhishAIError,
    QuotaExceededError,
    ScenarioNotFoundError,
    ServiceBusyError,
    SignupOpenError,
    UpstreamError,
    UpstreamUnavailableError,
    WaitlistBusyError,
    WaitlistFullError,
)
from phishai.domain.progression.learner import (
    AttemptOutOfStepError,
    CorrectionNotOpenError,
    CorrectionsPendingError,
    FixItCheckNotReadyError,
    FixItNotFoundError,
    ReviewItemNotFoundError,
    RoundClosedError,
    RoundExpiredError,
    RoundItemNotFoundError,
    RoundNotOpenError,
)
from phishai.domain.progression.pool import (
    OutOfPracticeError,
    PoolAlreadySufficientError,
    PoolExhaustedError,
)
from phishai.domain.quota import QuotaKind, QuotaScope
from phishai.observability import error_fields, logger
from phishai.progression_service import (
    OpenRoundBelief,
    OpenRoundMismatchError,
    ProgressionService,
    RecordsCursorError,
)
from phishai.service import TrainingService
from phishai.waitlist_service import JoinRequest, WaitlistService


def _json(status: HTTPStatus, payload: object) -> Response[str]:
    return Response(
        status_code=status.value,
        content_type="application/json",
        body=json.dumps(payload, separators=(",", ":")),
    )


def _dump(model: BaseModel) -> object:
    return model.model_dump(mode="json", exclude_none=True)


_QUOTA_SUBJECT = {
    QuotaKind.MODEL: "scenario and analysis",
    QuotaKind.AUDIO: "audio",
    QuotaKind.POOL: "practice scenario",
}


def _quota_detail(error: QuotaExceededError) -> str:
    if error.kind is QuotaKind.WAITLIST:
        if error.scope is QuotaScope.GLOBAL:
            return "The waitlist has taken all it can for today. It resets at midnight UTC."
        return "Too many waitlist requests came from your network today. It resets at midnight UTC."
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
        case CountedNotSavedError():
            logger.warning("storage busy", extra={"retry_after": error.retry_after_seconds})
            return (
                ProblemCode.SERVICE_UNAVAILABLE,
                "PhishAI is busy right now and could not save the new scenario. It counted"
                " toward today's limit; try again shortly.",
                _retry_after(error.retry_after_seconds),
                None,
            )
        case WaitlistBusyError():
            logger.warning("storage busy", extra={"retry_after": error.retry_after_seconds})
            return (
                ProblemCode.SERVICE_UNAVAILABLE,
                "PhishAI is busy right now and did not store this request. It counted toward"
                " today's limits; try again shortly.",
                _retry_after(error.retry_after_seconds),
                None,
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


# Refusals of the round, pool and review operations: a fixed code and detail per error.
_PROGRESSION_PROBLEMS: Mapping[type[PhishAIError], tuple[ProblemCode, str]] = MappingProxyType(
    {
        RoundNotOpenError: (ProblemCode.NOT_FOUND, "Round not found."),
        RoundItemNotFoundError: (ProblemCode.NOT_FOUND, "That item is not in this round."),
        ReviewItemNotFoundError: (ProblemCode.NOT_FOUND, "That item is not waiting for review."),
        FixItNotFoundError: (ProblemCode.NOT_FOUND, "No fix-it of that item is open."),
        FixItCheckNotReadyError: (
            ProblemCode.CONFLICT,
            "No fix-it check can start now: a fix-it is checked from a later day, once its"
            " explanation was seen, while new items for its check remain. Nothing was changed.",
        ),
        RecordsCursorError: (
            ProblemCode.VALIDATION_ERROR,
            "cursor is past the end of the records: start again without one.",
        ),
        OpenRoundMismatchError: (
            ProblemCode.OPEN_ROUND_MISMATCH,
            "The open round is not the one this start expected, so nothing was changed:"
            " resume the round in `openRound`, or start again saying it is the one open.",
        ),
        AttemptOutOfStepError: (
            ProblemCode.ATTEMPT_OUT_OF_STEP,
            "That attempt is out of step: another device answered it first, or it skips a"
            " number. Nothing was recorded; the next attempt is the one after `attempts`.",
        ),
        CorrectionNotOpenError: (
            ProblemCode.CONFLICT,
            "That item cannot be answered again now: answer every item of the round first,"
            " and only items answered wrongly are answered again. Nothing was recorded.",
        ),
        CorrectionsPendingError: (
            ProblemCode.CORRECTIONS_PENDING,
            "Answer the items you got wrong again to finish this round. Nothing was changed.",
        ),
        RoundExpiredError: (
            ProblemCode.CONFLICT,
            "This round has expired. Nothing was recorded; start a new round.",
        ),
        RoundClosedError: (
            ProblemCode.CONFLICT,
            "This round has closed. Nothing was recorded; start a new round.",
        ),
        PoolAlreadySufficientError: (
            ProblemCode.CONFLICT,
            "There are already enough new scenarios for a full round. Nothing was counted.",
        ),
        OutOfPracticeError: (
            ProblemCode.OUT_OF_PRACTICE,
            "You have practised every scenario PhishAI can make for now; new ones come as"
            " the scenario library grows. Reviewing your misses and checking a real message"
            " with the analyzer still earn XP. Nothing was counted.",
        ),
        PoolExhaustedError: (
            ProblemCode.POOL_EXHAUSTED,
            "There are not enough new scenarios for a round yet. Each new scenario you ask"
            " for takes a few seconds to make. Nothing was counted.",
        ),
    }
)
# Refusals of the waitlist: the same answer for a listed and a new address.
_WAITLIST_PROBLEMS: Mapping[type[PhishAIError], tuple[ProblemCode, str]] = MappingProxyType(
    {
        SignupOpenError: (
            ProblemCode.SIGNUP_OPEN,
            "Sign up is open, so there is no waitlist. Create an account instead.",
        ),
        WaitlistFullError: (
            ProblemCode.WAITLIST_FULL,
            "The waitlist is full and is not taking new addresses. Nothing was stored.",
        ),
    }
)


def _progression_problem(error: PhishAIError) -> Documented | None:
    """Refusals with a fixed code and detail: the progression and waitlist operations'."""
    found = _PROGRESSION_PROBLEMS.get(type(error)) or _WAITLIST_PROBLEMS.get(type(error))
    if found is None:
        return None
    if isinstance(error, (PoolExhaustedError, OutOfPracticeError)):
        if error.practice is None:
            raise RuntimeError("a practice refusal reached the API unexplained")
        return (*found, None, {"practice": _dump(error.practice)})
    if isinstance(error, AttemptOutOfStepError):
        return (*found, None, {"attempts": error.attempts})
    if isinstance(error, OpenRoundMismatchError) and error.open_round is not None:
        return (*found, None, {"openRound": _dump(error.open_round)})
    return (*found, None, None)


def _b2b_problem(error: PhishAIError) -> Documented | None:
    if isinstance(error, B2BNotFoundError):
        return ProblemCode.NOT_FOUND, error.detail, None, None
    if isinstance(error, B2BConflictProblemError):
        return ProblemCode.CONFLICT, error.detail, None, None
    if isinstance(error, B2BValidationError):
        return ProblemCode.VALIDATION_ERROR, error.detail, None, None
    if isinstance(error, ForbiddenError):
        return ProblemCode.FORBIDDEN, error.detail, None, None
    if isinstance(error, WebhookSignatureError):
        return ProblemCode.UNAUTHENTICATED, error.detail, None, None
    return None


def _domain_problem(error: PhishAIError) -> Documented | None:
    """The documented problem for an expected failure, or None if it is not one."""
    result = _progression_problem(error) or _b2b_problem(error)
    if result is not None:
        return result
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


def _belief(if_open_round: str | None) -> OpenRoundBelief | None:
    """startRound's `ifOpenRound`: absent, no precondition; "none", no round is open; else
    the id of the round the client believes is open."""
    if if_open_round is None:
        return None
    return OpenRoundBelief(None if if_open_round == NO_OPEN_ROUND else if_open_round)


class BodyReader(Protocol):
    def __call__[M: RequestBody](self, model: type[M]) -> M: ...


def _progression_routes(
    app: APIGatewayHttpResolver,
    progression: ProgressionService,
    caller: Callable[[], str],
    request_body: BodyReader,
) -> None:
    """Rounds, the practice pool, the progress page and reviews."""

    @app.post("/v1/rounds")
    def start_round() -> Response[str]:
        user = caller()
        body = request_body(StartRoundRequest)
        started = progression.start_round(
            user,
            body.round_id,
            body.time_zone,
            corrections=body.corrections,
            fix_it_check=body.fix_it_check,
            fix_it_id=body.fix_it_id,
            if_open_round=None
            if body.if_open_round is None
            else OpenRoundBelief(
                None if body.if_open_round == NO_OPEN_ROUND else body.if_open_round
            ),
        )
        status = HTTPStatus.CREATED if started.created else HTTPStatus.OK
        return _json(status, _dump(started.view))

    @app.get("/v1/rounds/current")
    def get_current_round() -> Response[str]:
        return _json(HTTPStatus.OK, _dump(progression.current_round(caller())))

    @app.post("/v1/rounds/<round_id>/items/<item_id>/answer")
    def answer_round_item(round_id: str, item_id: str) -> Response[str]:
        user = caller()
        round_id, item_id = parse_round_id(round_id), parse_item_id(item_id)
        body = request_body(AttemptRequest)
        return _json(
            HTTPStatus.OK, _dump(progression.answer(user, round_id, item_id, body.verdict))
        )

    @app.post("/v1/rounds/<round_id>/items/<item_id>/correction")
    def answer_round_item_correction(round_id: str, item_id: str) -> Response[str]:
        user = caller()
        round_id, item_id = parse_round_id(round_id), parse_item_id(item_id)
        body = request_body(CorrectionRequest)
        corrected = progression.correct(user, round_id, item_id, body.verdict, body.attempt)
        return _json(HTTPStatus.OK, _dump(corrected))

    @app.post("/v1/rounds/<round_id>/completion")
    def complete_round(round_id: str) -> Response[str]:
        user = caller()
        round_id = parse_round_id(round_id)
        # The body is optional: a client from before 1.7.0 sends none.
        body = request_body(CompleteRoundRequest) if app.current_event.body else None
        corrections = body.corrections if body else False
        return _json(
            HTTPStatus.OK, _dump(progression.complete(user, round_id, corrections=corrections))
        )

    @app.post("/v1/practice-pool/items")
    def add_practice_pool_item() -> Response[str]:
        return _json(HTTPStatus.CREATED, _dump(progression.add_pool_item(caller())))

    @app.get("/v1/me/progression")
    def get_progression() -> Response[str]:
        return _json(HTTPStatus.OK, _dump(progression.progression(caller())))

    @app.get("/v1/me/reviews")
    def list_review_items() -> Response[str]:
        items = progression.reviews(caller())
        return _json(HTTPStatus.OK, {"items": [_dump(i) for i in items]})

    @app.get("/v1/me/fix-its")
    def get_fix_its() -> Response[str]:
        return _json(HTTPStatus.OK, _dump(progression.fix_its(caller())))

    @app.post("/v1/me/fix-its/<item_id>/acknowledgement")
    def acknowledge_fix_it(item_id: str) -> Response[str]:
        user = caller()
        return _json(
            HTTPStatus.OK, _dump(progression.acknowledge_fix_it(user, parse_item_id(item_id)))
        )

    @app.get("/v1/me/records")
    def get_learner_records() -> Response[str]:
        user = caller()
        cursor = parse_records_cursor(app.current_event.get_query_string_value("cursor"))
        return _json(HTTPStatus.OK, _dump(progression.records(user, cursor)))

    @app.post("/v1/me/reviews/<item_id>/answer")
    def answer_review_item(item_id: str) -> Response[str]:
        user = caller()
        item_id = parse_item_id(item_id)
        body = request_body(ReviewAnswerRequest)
        graded = progression.review(user, item_id, body.verdict, body.attempt)
        return _json(HTTPStatus.OK, _dump(graded))


def _waitlist_routes(
    app: APIGatewayHttpResolver, waitlist: WaitlistService, request_body: BodyReader
) -> None:
    """The public waitlist (docs/architecture.md, Waitlist)."""

    @app.post("/v1/waitlist")
    def join_waitlist() -> Response[str]:
        waitlist.require_waitlist_mode()
        body = request_body(WaitlistJoinRequest)
        request = JoinRequest(
            email=body.email,
            consent_version=body.consent_version,
            source=body.source,
            honeypot=body.website,
        )
        # The address API Gateway saw the connection come from; no header can set it.
        waitlist.join(request, app.current_event.request_context.http.source_ip)
        # One answer for an address that was new, already listed or discarded.
        return _json(HTTPStatus.ACCEPTED, {"status": "received"})


def _header(event: Any, name: str) -> str:
    raw = event.headers or {}
    lowered = name.lower()
    for key, value in raw.items():
        if key.lower() == lowered:
            return str(value)
    return ""


def _raw_body_bytes(body: str | None, *, base64_encoded: bool) -> bytes:
    if not body:
        raise ProblemError(ProblemCode.VALIDATION_ERROR, "A JSON request body is required.")
    if len(body) > 512 * 1024:
        raise ProblemError(ProblemCode.VALIDATION_ERROR, "The request body is too large.")
    if base64_encoded:
        try:
            raw = base64.b64decode(body, validate=True)
        except binascii.Error:
            raise ProblemError(
                ProblemCode.VALIDATION_ERROR, "The request body is not valid base64."
            ) from None
        return raw
    return body.encode("utf-8")


def _b2b_routes(  # noqa: PLR0915
    app: APIGatewayHttpResolver,
    b2b: B2BService,
    caller: Callable[[], str],
    request_body: BodyReader,
) -> None:
    """Organizations, Team Mode, 12 month certificates, Stripe billing, and Brand Watch."""

    @app.get("/v1/orgs")
    def list_orgs() -> Response[str]:
        orgs = b2b.list_orgs(caller())
        return _json(HTTPStatus.OK, {"orgs": [_dump(o) for o in orgs]})

    @app.post("/v1/orgs")
    def create_org() -> Response[str]:
        user = caller()
        body = request_body(CreateOrgRequest)
        return _json(
            HTTPStatus.CREATED,
            _dump(b2b.create_org(user, body.name, display_label=body.display_label)),
        )

    @app.post("/v1/orgs/join")
    def join_org() -> Response[str]:
        user = caller()
        body = request_body(JoinOrgRequest)
        return _json(
            HTTPStatus.OK,
            _dump(b2b.join_org(user, body.code, display_label=body.display_label)),
        )

    @app.get("/v1/orgs/<org_id>")
    def get_org(org_id: str) -> Response[str]:
        return _json(HTTPStatus.OK, _dump(b2b.get_org(caller(), parse_org_id(org_id))))

    @app.post("/v1/orgs/<org_id>/invites")
    def create_org_invite(org_id: str) -> Response[str]:
        user = caller()
        parsed_org_id = parse_org_id(org_id)
        body = (
            request_body(CreateInviteRequest) if app.current_event.body else CreateInviteRequest()
        )
        return _json(
            HTTPStatus.CREATED,
            _dump(
                b2b.create_invite(
                    user,
                    parsed_org_id,
                    max_uses=body.max_uses,
                    expires_in_days=body.expires_in_days,
                )
            ),
        )

    @app.get("/v1/orgs/<org_id>/members")
    def list_org_members(org_id: str) -> Response[str]:
        return _json(HTTPStatus.OK, _dump(b2b.list_members(caller(), parse_org_id(org_id))))

    @app.post("/v1/orgs/<org_id>/members/<target_user_id>/remove")
    def remove_org_member(org_id: str, target_user_id: str) -> Response[str]:
        user = caller()
        return _json(
            HTTPStatus.OK,
            _dump(
                b2b.remove_member(user, parse_org_id(org_id), parse_user_id_param(target_user_id))
            ),
        )

    @app.get("/v1/orgs/<org_id>/compliance-report")
    def get_org_compliance_report(org_id: str) -> Response[str]:
        user = caller()
        parsed_org_id = parse_org_id(org_id)
        fmt = app.current_event.get_query_string_value("format")
        if fmt is not None and fmt not in {"json", "csv"}:
            raise ProblemError(
                ProblemCode.VALIDATION_ERROR, "Query parameter format must be json or csv."
            )
        accept = _header(app.current_event, "accept").lower()
        as_csv = fmt == "csv" or (fmt is None and "text/csv" in accept)
        result = b2b.compliance_report(user, parsed_org_id, as_csv=as_csv)
        if as_csv and result.csv_text is not None:
            return Response(
                status_code=HTTPStatus.OK.value,
                content_type="text/csv",
                body=result.csv_text,
                headers={
                    "Content-Disposition": (
                        f'attachment; filename="phishai-compliance-{parsed_org_id}.csv"'
                    )
                },
            )
        return _json(HTTPStatus.OK, _dump(result.report))

    @app.post("/v1/orgs/<org_id>/brand-watch/domains")
    def add_brand_watch_domain(org_id: str) -> Response[str]:
        user = caller()
        parsed_org_id = parse_org_id(org_id)
        body = request_body(AddBrandWatchDomainRequest)
        return _json(
            HTTPStatus.CREATED,
            _dump(b2b.add_brand_watch_domain(user, parsed_org_id, body.domain)),
        )

    @app.get("/v1/orgs/<org_id>/brand-watch/alerts")
    def list_brand_watch_alerts(org_id: str) -> Response[str]:
        return _json(HTTPStatus.OK, _dump(b2b.list_brand_watch(caller(), parse_org_id(org_id))))

    @app.post("/v1/orgs/<org_id>/brand-watch/scan")
    def scan_brand_watch(org_id: str) -> Response[str]:
        return _json(HTTPStatus.OK, _dump(b2b.scan_brand_watch(caller(), parse_org_id(org_id))))

    @app.get("/v1/certificates")
    def list_certificates() -> Response[str]:
        certs = b2b.list_certificates(caller())
        return _json(HTTPStatus.OK, {"certificates": [_dump(c) for c in certs]})

    @app.post("/v1/certificates")
    def issue_certificate() -> Response[str]:
        user = caller()
        body = (
            request_body(IssueCertificateRequest)
            if app.current_event.body
            else IssueCertificateRequest()
        )
        outcome = b2b.issue_certificate(user, recipient_label=body.recipient_label)
        status = HTTPStatus.CREATED if outcome.created else HTTPStatus.OK
        return _json(status, _dump(outcome.certificate))

    @app.get("/v1/certificates/verify/<certificate_id>")
    def verify_certificate(certificate_id: str) -> Response[str]:
        return _json(
            HTTPStatus.OK, _dump(b2b.verify_certificate(parse_certificate_id(certificate_id)))
        )

    @app.post("/v1/billing/checkout-session")
    def create_checkout_session() -> Response[str]:
        user = caller()
        body = request_body(CheckoutSessionRequest)
        session = b2b.create_checkout_session(
            user,
            plan=body.plan,
            org_id=body.org_id,
            success_url=body.success_url,
            cancel_url=body.cancel_url,
        )
        return _json(HTTPStatus.OK, {"sessionId": session.session_id, "url": session.url})

    @app.post("/v1/billing/portal-session")
    def create_portal_session() -> Response[str]:
        user = caller()
        body = request_body(PortalSessionRequest)
        session = b2b.create_portal_session(user, org_id=body.org_id, return_url=body.return_url)
        return _json(HTTPStatus.OK, {"url": session.url})

    @app.post("/v1/billing/webhook")
    def handle_billing_webhook() -> Response[str]:
        event = app.current_event
        raw = _raw_body_bytes(event.body, base64_encoded=event.is_base64_encoded is True)
        sig = _header(event, "stripe-signature") or None
        outcome = b2b.handle_webhook(raw, sig)
        return _json(HTTPStatus.OK, {"received": outcome.received, "duplicate": outcome.duplicate})


def create_app(
    service: TrainingService,
    progression: ProgressionService,
    waitlist: WaitlistService,
    b2b: B2BService | None = None,
) -> APIGatewayHttpResolver:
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

    @app.post("/v1/practice-pool/items/<item_id>/audio")
    def create_pool_item_audio(item_id: str) -> Response[str]:
        user = caller()
        link = service.pool_audio(user, parse_item_id(item_id))
        return _json(HTTPStatus.OK, {"url": link.url, "expiresInSeconds": link.expires_in_seconds})

    @app.get("/v1/me/progress")
    def get_progress() -> Response[str]:
        return _json(HTTPStatus.OK, _dump(service.progress(caller())))

    @app.post("/v1/analyses")
    def analyze_message() -> Response[str]:
        user = caller()
        body = request_body(AnalyzeRequest)
        return _json(HTTPStatus.OK, _dump(service.analyze(user, body.kind, body.content)))

    _progression_routes(app, progression, caller, request_body)
    _waitlist_routes(app, waitlist, request_body)
    if b2b is not None:
        _b2b_routes(app, b2b, caller, request_body)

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
