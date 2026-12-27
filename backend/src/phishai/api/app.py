"""HTTP routes for API Gateway HTTP API (payload v2). CORS is configured on the API, not here."""

import json
from collections.abc import Callable, Mapping
from http import HTTPStatus
from types import MappingProxyType
from typing import Protocol

from aws_lambda_powertools.event_handler import APIGatewayHttpResolver, Response
from aws_lambda_powertools.event_handler.exceptions import NotFoundError
from pydantic import BaseModel

from phishai.api.auth import user_id
from phishai.api.problems import ProblemCode, ProblemError, problem
from phishai.api.requests import (
    NO_OPEN_ROUND,
    AnalyzeRequest,
    AttemptRequest,
    CompleteRoundRequest,
    CorrectionRequest,
    CreateTeamAssignmentRequest,
    CreateTeamInvitationRequest,
    CreateTeamRequest,
    GenerateRequest,
    JoinTeamRequest,
    RenameTeamRequest,
    RequestBody,
    ReviewAnswerRequest,
    SetTeamRoleRequest,
    StartRoundRequest,
    TeamDisplayNameRequest,
    TeamInvitationTokenRequest,
    TransferTeamRequest,
    WaitlistJoinRequest,
    names_interest,
    parse_activity_cursor,
    parse_body,
    parse_item_id,
    parse_records_cursor,
    parse_round_id,
    parse_scenario_id,
    parse_scenario_type,
    parse_team_entity,
)
from phishai.domain.errors import (
    ContentBlockedError,
    CountedNotSavedError,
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
from phishai.domain.teams.errors import (
    AlreadyInTeamError,
    DueDateError,
    InvitationNotValidError,
    NotAManagerError,
    NotInTeamError,
    OwnerMustStayError,
    TeamFullError,
    TeamNameMismatchError,
    TooManyAssignmentsError,
    TooManyInvitationsError,
    TooManyRenamesError,
)
from phishai.observability import error_fields, logger
from phishai.progression_service import (
    OpenRoundBelief,
    OpenRoundMismatchError,
    ProgressionService,
    RecordsCursorError,
)
from phishai.service import TrainingService
from phishai.team_service import NewAssignment, NewInvitation, TeamService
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
    if error.scope is QuotaScope.TEAM:
        return (
            f"The people in your team have together used the team's {subject} limit for"
            " today. It resets at midnight UTC."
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
# Refusals of the team operations. NOT_FOUND is one text whatever was missing: a team, a
# right, or the thing named.
_TEAM_PROBLEMS: Mapping[type[PhishAIError], tuple[ProblemCode, str]] = MappingProxyType(
    {
        NotInTeamError: (ProblemCode.NOT_FOUND, "That is not in a team you can change or see."),
        InvitationNotValidError: (
            ProblemCode.INVITATION_NOT_VALID,
            "This invitation link does not work: it may have expired, been withdrawn or been"
            " used up. Ask whoever sent it for a new one.",
        ),
        AlreadyInTeamError: (
            ProblemCode.ALREADY_IN_TEAM,
            "You are in a team already, and a person is in one team at a time. Nothing was"
            " changed.",
        ),
        TeamFullError: (
            ProblemCode.TEAM_FULL,
            "This team has no free seats. Tell whoever sent you the link; it still works once"
            " there is one.",
        ),
        OwnerMustStayError: (
            ProblemCode.CONFLICT,
            "The owner cannot leave the team: hand it to a manager first, or delete it."
            " Nothing was changed.",
        ),
        NotAManagerError: (
            ProblemCode.CONFLICT,
            "Only a manager can be handed the team: make them a manager first. Nothing was"
            " changed.",
        ),
        TooManyRenamesError: (
            ProblemCode.CONFLICT,
            "You have changed your name as often as you can today. Try again tomorrow."
            " Nothing was changed.",
        ),
        TooManyInvitationsError: (
            ProblemCode.CONFLICT,
            "The team has as many working links as it can have at once: withdraw one first."
            " Nothing was created.",
        ),
        TooManyAssignmentsError: (
            ProblemCode.CONFLICT,
            "The team has as much training running as it can have at once: end one that is"
            " still running first. Nothing was created.",
        ),
        DueDateError: (
            ProblemCode.VALIDATION_ERROR,
            "dueOn: must be from today to a year ahead, in the team's time zone.",
        ),
        TeamNameMismatchError: (
            ProblemCode.VALIDATION_ERROR,
            "name: must be the team's name, exactly. Nothing was deleted.",
        ),
    }
)


def _progression_problem(error: PhishAIError) -> Documented | None:
    """Refusals with a fixed code and detail: the progression, waitlist and team
    operations'."""
    found = (
        _PROGRESSION_PROBLEMS.get(type(error))
        or _WAITLIST_PROBLEMS.get(type(error))
        or _TEAM_PROBLEMS.get(type(error))
    )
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


def _domain_problem(error: PhishAIError) -> Documented | None:
    """The documented problem for an expected failure, or None if it is not one."""
    if (progression := _progression_problem(error)) is not None:
        return progression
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
    """The public waitlist and the interest lists (docs/architecture.md, Waitlist)."""

    @app.post("/v1/waitlist")
    def join_waitlist() -> Response[str]:
        event = app.current_event
        encoded = event.is_base64_encoded is True
        waitlist.require_waitlist_mode(
            names_interest=names_interest(event.body, base64_encoded=encoded)
        )
        body = request_body(WaitlistJoinRequest)
        request = JoinRequest(
            email=body.email,
            consent_version=body.consent_version,
            source=body.source,
            honeypot=body.website,
            interest=body.interest,
        )
        # The address API Gateway saw the connection come from; no header can set it.
        waitlist.join(request, event.request_context.http.source_ip)
        # One answer for an address that was new, already listed or discarded.
        return _json(HTTPStatus.ACCEPTED, {"status": "received"})


def _team_routes(
    app: APIGatewayHttpResolver,
    teams: TeamService,
    caller: Callable[[], str],
    request_body: BodyReader,
) -> None:
    """Teams (docs/architecture.md, Team mode). No path or body names a team: the service
    finds the caller's own, and checks their role in it, on every request."""

    @app.get("/v1/team")
    def get_team() -> Response[str]:
        return _json(HTTPStatus.OK, _dump(teams.mine(caller())))

    @app.post("/v1/team")
    def create_team() -> Response[str]:
        user = caller()
        body = request_body(CreateTeamRequest)
        view = teams.create(
            user,
            name=body.name,
            display_name=body.display_name,
            time_zone=body.time_zone,
            disclosure=body.disclosure_version,
        )
        return _json(HTTPStatus.CREATED, _dump(view))

    @app.post("/v1/team/invitation-preview")
    def preview_team_invitation() -> Response[str]:
        user = caller()
        body = request_body(TeamInvitationTokenRequest)
        return _json(HTTPStatus.OK, _dump(teams.preview(user, body.token)))

    @app.post("/v1/team/join")
    def join_team() -> Response[str]:
        user = caller()
        body = request_body(JoinTeamRequest)
        view = teams.join(user, body.token, body.display_name, body.disclosure_version)
        return _json(HTTPStatus.OK, _dump(view))

    @app.post("/v1/team/leave")
    def leave_team() -> Response[str]:
        return _json(HTTPStatus.OK, _dump(teams.leave(caller())))

    @app.post("/v1/team/display-name")
    def set_team_display_name() -> Response[str]:
        user = caller()
        body = request_body(TeamDisplayNameRequest)
        return _json(HTTPStatus.OK, _dump(teams.rename_me(user, body.display_name)))

    @app.post("/v1/team/name")
    def rename_team() -> Response[str]:
        user = caller()
        body = request_body(RenameTeamRequest)
        return _json(HTTPStatus.OK, _dump(teams.rename(user, body.name)))

    @app.post("/v1/team/transfer")
    def transfer_team() -> Response[str]:
        user = caller()
        body = request_body(TransferTeamRequest)
        return _json(HTTPStatus.OK, _dump(teams.transfer(user, body.member_id)))

    @app.post("/v1/team/deletion")
    def delete_team() -> Response[str]:
        user = caller()
        body = request_body(RenameTeamRequest)
        return _json(HTTPStatus.OK, _dump(teams.delete(user, body.name)))

    _team_manager_routes(app, teams, caller, request_body)


def _team_manager_routes(
    app: APIGatewayHttpResolver,
    teams: TeamService,
    caller: Callable[[], str],
    request_body: BodyReader,
) -> None:
    """What the owner and the managers use: the report, links, training, people, the log."""

    @app.get("/v1/team/report")
    def get_team_report() -> Response[str]:
        return _json(HTTPStatus.OK, _dump(teams.report(caller())))

    @app.get("/v1/team/invitations")
    def list_team_invitations() -> Response[str]:
        return _json(HTTPStatus.OK, _dump(teams.invitations(caller())))

    @app.post("/v1/team/invitations")
    def create_team_invitation() -> Response[str]:
        user = caller()
        body = request_body(CreateTeamInvitationRequest)
        wanted = NewInvitation(body.label, body.expires_in_days, body.max_uses)
        return _json(HTTPStatus.CREATED, _dump(teams.invite(user, wanted)))

    @app.post("/v1/team/invitations/<invitation_id>/revocation")
    def revoke_team_invitation(invitation_id: str) -> Response[str]:
        user = caller()
        invitation_id = parse_team_entity(invitation_id, "invitationId")
        return _json(HTTPStatus.OK, _dump(teams.revoke(user, invitation_id)))

    @app.post("/v1/team/assignments")
    def create_team_assignment() -> Response[str]:
        user = caller()
        body = request_body(CreateTeamAssignmentRequest)
        wanted = NewAssignment(body.rounds, body.due_on, body.repeat)
        return _json(HTTPStatus.CREATED, _dump(teams.assign(user, wanted)))

    @app.post("/v1/team/assignments/<assignment_id>/end")
    def end_team_assignment(assignment_id: str) -> Response[str]:
        user = caller()
        assignment_id = parse_team_entity(assignment_id, "assignmentId")
        return _json(HTTPStatus.OK, _dump(teams.end_assignment(user, assignment_id)))

    @app.post("/v1/team/members/<member_id>/removal")
    def remove_team_member(member_id: str) -> Response[str]:
        user = caller()
        member_id = parse_team_entity(member_id, "memberId")
        return _json(HTTPStatus.OK, _dump(teams.remove(user, member_id)))

    @app.post("/v1/team/members/<member_id>/role")
    def set_team_member_role(member_id: str) -> Response[str]:
        user = caller()
        member_id = parse_team_entity(member_id, "memberId")
        body = request_body(SetTeamRoleRequest)
        return _json(HTTPStatus.OK, _dump(teams.set_role(user, member_id, body.role)))

    @app.get("/v1/team/activity")
    def get_team_activity() -> Response[str]:
        user = caller()
        before = parse_activity_cursor(app.current_event.get_query_string_value("before"))
        return _json(HTTPStatus.OK, _dump(teams.activity(user, before)))


def create_app(
    service: TrainingService,
    progression: ProgressionService,
    waitlist: WaitlistService,
    teams: TeamService | None = None,
) -> APIGatewayHttpResolver:
    """The API. Without `teams` (team mode off) no team route exists: a request for one is
    answered as any other unknown path is."""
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
    if teams is not None:
        _team_routes(app, teams, caller, request_body)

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
