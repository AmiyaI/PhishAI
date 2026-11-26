"""What the service logs, checked against what the privacy page says about its logs.

The privacy page's "Logs and backups" (frontend/src/features/legal/retention.ts,
SERVICE_LOG) says the service's own logs record what it did, never what you sent and
never your email address. This drives every operation of the contract through the real
app (moto, stubbed Bedrock and Polly) and reads every record the service logger writes:

- every operation reaches its success path (state is seeded first and the status is
  asserted), and the cases together send every path, query and body field the contract
  names for it: the field list is read from api/openapi.yaml, so a new field fails
  test_every_field_of_the_contract_is_sent until a case sends it (or NOT_SENT names it
  with the words of SERVICE_LOG that disclose it);
- every free text value sent (body fields, path ids, query values) is distinctive, and no
  record holds it, in any field, message or traceback;
- every field with a fixed list of values (an enum in the contract, plus the hidden field
  filled or not) is sent with each value in turn, each on a fresh table: no record holds
  the value sent as a field value, and the records are the same whatever was sent (the
  baseline is the run with another value), apart from the fields on DISCLOSED, each of
  which SERVICE_LOG names.

Review round three (Codex): the waitlist logged the submitted source tag. Review round
four (Codex): a logged `verdict` passed, because authenticated verdicts were sent with one
value only and most authenticated cases ended at a 404, 409 or 500 before their logging;
test_the_guard_catches_what_codex_injected runs that mutation and others against the
guard itself.
"""

import json
import logging
import re
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from typing import Any

import boto3
import pytest

from phishai.adapters.dynamodb import DynamoRepository
from phishai.domain.demo import load_demo_pool
from phishai.domain.models import Scenario, Verdict
from phishai.domain.progression.items import ItemUse
from phishai.domain.progression.pool import pool_item
from phishai.observability import logger
from phishai.progression_service import ProgressionService
from phishai.service import TrainingService
from tests.api.harness import USER, Api, build_api
from tests.api.test_routes import EMAIL_OUTPUT, VOICE_OUTPUT, _expect_polly
from tests.bedrock_stubs import text_response
from tests.conftest import REGION, TABLE
from tests.contract.openapi import documented_statuses, has_default_response, operations, spec
from tests.pool_templates import demo_template

SERVICE_LOG_SOURCE = (
    Path(__file__).resolve().parents[3] / "frontend" / "src" / "features" / "legal" / "retention.ts"
)

# Log fields whose value can follow a fixed-list value the request chose, each with the
# words of SERVICE_LOG that disclose it. Nothing a visitor types is ever on this list.
DISCLOSED: dict[str, str] = {
    # Admitted, discarded or full: a filled hidden field means the request is not kept.
    "waitlist_outcome": "whether it kept a waitlist request",
}
# Contract fields ("<operationId> <in>:<name>") no case sends, each with the words of
# SERVICE_LOG that say it may be logged. Empty: every field is sent.
NOT_SENT: dict[str, str] = {}

# Distinctive values for everything a request can carry as free text. Ids the server
# issues (a generated scenario's) and the demo's own ids are distinctive as they are.
EMAIL = "zq7mailbox@zq7domain.example"
ROUND = "zq7round-0001"
ZONE = "Zq7area/Zq7zone"  # well formed and unknown: the round starts, in UTC
ITEM_PREFIX = "zq7item-"
ANALYSIS = {
    "verdict": "likely_phishing",
    "confidence": "high",
    "summary": "The message pushes you to pay through a link.",
    "indicators": [{"category": "urgency_or_threat", "evidence": "Pay now", "severity": "medium"}],
    "recommendedActions": ["Do not use the link."],
}
DEMO = {s.id: s for s in load_demo_pool()}
SEEDED = "<seeded>"  # a path id the case's prepare step supplies from the state it made

Sent = dict[str, Any]
Prepare = Callable[[Api, Sent | None], dict[str, str]]


# Preparation: the state each success path needs, made through the same app and store
# before the records are read.


def _nothing(api: Api, body: Sent | None) -> dict[str, str]:
    return {}


def _blocked(api: Api, body: Sent | None) -> dict[str, str]:
    api.bedrock.add_response("converse", text_response({}, "guardrail_intervened"))
    return {}


def _analysis(api: Api, body: Sent | None) -> dict[str, str]:
    api.bedrock.add_response("converse", text_response(ANALYSIS))
    return {}


def _model_answer(api: Api, body: Sent | None) -> dict[str, str]:
    """A valid model reply for the scenario type the body asks for."""
    kind = (body or {}).get("type", "email")
    api.bedrock.add_response(
        "converse", text_response(VOICE_OUTPUT if kind == "voice" else EMAIL_OUTPUT)
    )
    return {}


def _generated(api: Api, kind: str) -> str:
    _model_answer(api, {"type": kind})
    response = api.call("generateScenario", json_body={"type": kind})
    assert response.status == 201
    scenario_id: str = response.body["id"]
    return scenario_id


def _scenario(api: Api, body: Sent | None) -> dict[str, str]:
    return {"scenarioId": _generated(api, "email")}


def _voice_scenario(api: Api, body: Sent | None) -> dict[str, str]:
    scenario_id = _generated(api, "voice")
    _expect_polly(api)
    return {"scenarioId": scenario_id}


def _copy(scenario: Scenario, n: int) -> Scenario:
    return scenario.model_copy(update={"id": f"{ITEM_PREFIX}{scenario.id}-{n}"})


def _truth(item_id: str) -> str:
    original = item_id.removeprefix(ITEM_PREFIX).rsplit("-", 1)[0]
    return DEMO[original].answer.value


def _pool(api: Api, *, voice_only: bool = False) -> None:
    """The demo scenarios as the practice pool, under sentinel ids (voice only: three copies
    of each call, so every served item is a call)."""
    repo = DynamoRepository(api.dynamodb, TABLE, sleep=lambda _: None)
    scenarios = [s for s in DEMO.values() if not voice_only or s.type.value == "voice"]
    for n in range(3 if voice_only else 1):
        for scenario in scenarios:
            copy = _copy(scenario, n)
            repo.add_pool_item(
                ItemUse.PRACTICE,
                copy,
                pool_item(copy, demo_template(scenario, n), ItemUse.PRACTICE),
            )


def _start(api: Api) -> list[str]:
    response = api.call("startRound", json_body={"roundId": ROUND, "timeZone": ZONE})
    assert response.status == 201
    return [i["scenario"]["id"] for i in response.body["round"]["items"]]


def _play(api: Api, items: list[str], *, correct: bool) -> None:
    for item_id in items:
        truth = _truth(item_id)
        verdict = truth if correct else ("legitimate" if truth == "phishing" else "phishing")
        api.clock[0] += timedelta(seconds=15)
        answered = api.call(
            "answerRoundItem", json_body={"verdict": verdict}, roundId=ROUND, itemId=item_id
        )
        assert answered.status == 200


def _seeded_pool(api: Api, body: Sent | None) -> dict[str, str]:
    _pool(api)
    return {}


def _open_round(api: Api, body: Sent | None) -> dict[str, str]:
    _pool(api)
    return {"itemId": _start(api)[0]}


def _answered_round(api: Api, body: Sent | None) -> dict[str, str]:
    _pool(api)
    _play(api, _start(api), correct=True)
    return {}


def _missed_round(api: Api, body: Sent | None) -> dict[str, str]:
    _pool(api)
    _play(api, _start(api), correct=False)
    reviews = api.call("listReviewItems").body["items"]
    assert reviews
    return {"itemId": reviews[0]["scenario"]["id"]}


def _voice_round(api: Api, body: Sent | None) -> dict[str, str]:
    _pool(api, voice_only=True)
    item_id = _start(api)[0]
    _expect_polly(api)
    return {"itemId": item_id}


@dataclass(frozen=True)
class Case:
    operation: str
    status: int  # the status the request must reach, so its own logging path runs
    user: str | None = USER
    body: Sent | None = None
    params: dict[str, str] = field(default_factory=dict)  # SEEDED: from prepare
    query: dict[str, str] | None = None
    # Fields ("body:<name>", "query:<name>") sent with each of these values in turn.
    choices: dict[str, tuple[str, ...]] = field(default_factory=dict)
    prepare: Prepare = _nothing
    # A record the request must produce, so the test is known to reach that logging path.
    expects: str | None = None

    @property
    def succeeds(self) -> bool:
        return 200 <= self.status < 300

    def fields(self) -> set[str]:
        return (
            {f"body:{k}" for k in self.body or {}}
            | {f"query:{k}" for k in self.query or {}}
            | {f"path:{k}" for k in self.params}
        )

    def __str__(self) -> str:
        return f"{self.operation}-{self.status}"


VERDICTS = tuple(v.value for v in Verdict)
VERDICT = {"body:verdict": VERDICTS}
CASES = [
    Case(
        "listDemoScenarios",
        200,
        user=None,
        query={"type": "email"},
        choices={"query:type": ("email", "voice", "web")},
    ),
    Case(
        "submitDemoAttempt",
        200,
        user=None,
        body={"verdict": "phishing"},
        params={"scenarioId": "demo-email-01"},
        choices=VERDICT,
    ),
    Case(
        "submitDemoAttempt",
        404,
        user=None,
        body={"verdict": "phishing"},
        params={"scenarioId": "zq7scenario"},
    ),
    Case(
        "joinWaitlist",
        202,
        user=None,
        body={"email": EMAIL, "consentVersion": "2026-11-25", "source": "ads"},
        choices={
            "body:source": ("direct", "search", "social", "ads", "email", "referral", "other"),
            "body:consentVersion": ("2026-11-25",),
        },
        expects="waitlist request",
    ),
    Case(
        "joinWaitlist",
        202,
        user=None,
        body={"email": EMAIL, "consentVersion": "2026-11-25", "website": "zq7honeypot"},
        choices={"body:website": ("", "zq7honeypot")},
        expects="waitlist request",
    ),
    Case(
        "generateScenario",
        201,
        body={"type": "email"},
        choices={"body:type": ("email", "voice")},
        prepare=_model_answer,
        expects="bedrock converse",
    ),
    Case(
        "generateScenario",
        422,
        body={"type": "web"},
        choices={"body:type": ("email", "voice", "web")},
        prepare=_blocked,
        expects="content blocked by the guardrail",
    ),
    # No model answer queued: the unexpected failure path (a 500, the default response).
    Case("generateScenario", 500, body={"type": "voice"}, expects="upstream model failure"),
    Case(
        "submitAttempt",
        200,
        body={"verdict": "phishing"},
        params={"scenarioId": SEEDED},
        choices=VERDICT,
        prepare=_scenario,
    ),
    Case("submitAttempt", 404, body={"verdict": "phishing"}, params={"scenarioId": "zq7scenario"}),
    Case("createScenarioAudio", 200, params={"scenarioId": SEEDED}, prepare=_voice_scenario),
    Case("getProgress", 200, prepare=_scenario),
    Case(
        "analyzeMessage",
        200,
        body={"kind": "email", "content": "Pay now zq7content https://zq7link.example/pay"},
        choices={"body:kind": ("email", "sms", "url")},
        prepare=_analysis,
        expects="bedrock converse",
    ),
    Case(
        "analyzeMessage",
        500,
        body={"kind": "url", "content": "https://zq7link.example/zq7content"},
        expects="upstream model failure",
    ),
    Case("startRound", 201, body={"roundId": ROUND, "timeZone": ZONE}, prepare=_seeded_pool),
    Case("getCurrentRound", 200, prepare=_open_round),
    Case(
        "answerRoundItem",
        200,
        body={"verdict": "phishing"},
        params={"roundId": ROUND, "itemId": SEEDED},
        choices=VERDICT,
        prepare=_open_round,
    ),
    Case("completeRound", 200, params={"roundId": ROUND}, prepare=_answered_round),
    Case("addPracticePoolItem", 201, prepare=_model_answer, expects="bedrock converse"),
    Case("createPoolItemAudio", 200, params={"itemId": SEEDED}, prepare=_voice_round),
    Case("getProgression", 200, prepare=_answered_round),
    Case("listReviewItems", 200, prepare=_missed_round),
    Case(
        "answerReviewItem",
        200,
        body={"verdict": "phishing"},
        params={"itemId": SEEDED},
        choices=VERDICT,
        prepare=_missed_round,
    ),
]


# What the contract says each operation accepts.


def _resolve(node: dict[str, Any]) -> dict[str, Any]:
    while "$ref" in node:
        target: Any = spec()
        for token in node["$ref"].removeprefix("#/").split("/"):
            target = target[token]
        node = target
    return node


def contract_fields(operation: str) -> dict[str, tuple[str, ...] | None]:
    """Every field the operation takes ("path:<name>", "query:<name>", "body:<name>"), with
    its allowed values when the contract fixes them, else None (free text)."""
    method, path = operations()[operation]
    item = spec()["paths"][path]
    found: dict[str, tuple[str, ...] | None] = {}
    for parameter in [*item.get("parameters", []), *item[method.lower()].get("parameters", [])]:
        resolved = _resolve(parameter)
        enum = _resolve(resolved["schema"]).get("enum")
        found[f"{resolved['in']}:{resolved['name']}"] = tuple(enum) if enum else None
    body = item[method.lower()].get("requestBody", {}).get("content", {}).get("application/json")
    if body:
        schema = _resolve(body["schema"])
        assert schema.get("type") == "object", (operation, "a body that is not an object")
        for name, prop in schema.get("properties", {}).items():
            resolved = _resolve(prop)
            # A nested field would need its own coverage here; none exists yet.
            assert resolved.get("type") not in {"object", "array"}, (operation, name)
            enum = resolved.get("enum")
            found[f"body:{name}"] = tuple(enum) if enum else None
    return found


# Running a case and reading its records.

_STANDARD = set(logging.makeLogRecord({}).__dict__) | {"message", "asctime"}


class _Records(logging.Handler):
    def __init__(self) -> None:
        super().__init__(level=logging.DEBUG)
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)


def _fields(record: logging.LogRecord) -> dict[str, Any]:
    return {k: v for k, v in record.__dict__.items() if k not in _STANDARD}


def _text(record: logging.LogRecord) -> str:
    trace = logging.Formatter().formatException(record.exc_info) if record.exc_info else ""
    fields = json.dumps(_fields(record), default=str, sort_keys=True)
    return f"{record.getMessage()} {fields} {trace} {record.stack_info or ''}".lower()


@contextmanager
def _world() -> Iterator[Api]:
    """A fresh app on a fresh table, so every value is sent to the same state."""
    from moto import mock_aws  # noqa: PLC0415 - one mock per world

    with mock_aws():
        client = boto3.client("dynamodb", region_name=REGION)
        client.create_table(
            TableName=TABLE,
            BillingMode="PAY_PER_REQUEST",
            AttributeDefinitions=[
                {"AttributeName": "pk", "AttributeType": "S"},
                {"AttributeName": "sk", "AttributeType": "S"},
            ],
            KeySchema=[
                {"AttributeName": "pk", "KeyType": "HASH"},
                {"AttributeName": "sk", "KeyType": "RANGE"},
            ],
        )
        yield build_api(client)


@dataclass(frozen=True)
class Run:
    records: list[logging.LogRecord]
    # Every free text value the request carried: body, query and path values the contract
    # gives no fixed list of values for.
    free_text: list[str]


def _run(case: Case, body: Sent | None, query: dict[str, str] | None) -> Run:
    handler = _Records()
    underlying = logging.getLogger(logger.name)
    with _world() as api:
        prepared = case.prepare(api, body)
        params = {k: prepared[k] if v == SEEDED else v for k, v in case.params.items()}
        underlying.addHandler(handler)
        try:
            response = api.call(
                case.operation,
                user=case.user,
                json_body=body,
                query=query,
                **params,  # type: ignore[arg-type]
            )
        finally:
            underlying.removeHandler(handler)
    assert response.status == case.status, (str(case), response.body)
    if case.expects:
        assert case.expects in [r.getMessage() for r in handler.records], str(case)
    # Free text is what the contract does not fix (an empty hidden field sends nothing).
    fixed = {k for k, allowed in contract_fields(case.operation).items() if allowed}
    sent = [
        *((f"body:{k}", v) for k, v in (body or {}).items()),
        *((f"query:{k}", v) for k, v in (query or {}).items()),
        *((f"path:{k}", v) for k, v in params.items()),
    ]
    return Run(handler.records, [v for k, v in sent if k not in fixed and v])


def _with(case: Case, name: str, value: str) -> tuple[Sent | None, dict[str, str] | None]:
    where, key = name.split(":", 1)
    if where == "query":
        return case.body, {**(case.query or {}), key: value}
    return {**(case.body or {}), key: value}, case.query


def _comparable(records: list[logging.LogRecord]) -> list[tuple[str, str, dict[str, Any]]]:
    return [
        (
            r.levelname,
            r.getMessage(),
            {k: v for k, v in _fields(r).items() if k not in DISCLOSED},
        )
        for r in records
    ]


def assert_nothing_typed_is_logged(case: Case) -> None:
    run = _run(case, case.body, case.query)
    for value in run.free_text:
        # Short values could match by accident; every free text value sent is distinctive.
        assert len(value) >= 8, (str(case), value)
        needles = {value.lower(), *re.findall(r"zq7[a-z0-9]*", value.lower())}
        for record in run.records:
            text = _text(record)
            for needle in needles:
                assert needle not in text, (str(case), needle, record.getMessage())


def assert_no_record_follows_the_choice(case: Case, name: str) -> None:
    """Each value of `name` in turn, each on a fresh table: no field holds the value sent,
    and the records are those of the first value (the baseline), apart from DISCLOSED."""
    seen = []
    for value in case.choices[name]:
        body, query = _with(case, name, value)
        records = _run(case, body, query).records
        seen.append(_comparable(records))
        for record in records:
            for key, logged in _fields(record).items():
                if key not in DISCLOSED and value and isinstance(logged, str):
                    assert value not in {logged, logged.lower()}, (str(case), name, key)
    assert all(s == seen[0] for s in seen), (str(case), name)


# The guard's completeness, from the contract.


def test_every_operation_of_the_contract_reaches_its_success_path() -> None:
    assert {c.operation for c in CASES} == set(operations())
    for operation in operations():
        succeeding = {c.status for c in CASES if c.operation == operation and c.succeeds}
        assert succeeding, (operation, "no case reaches a success status")
        assert succeeding <= documented_statuses(operation), operation
    for case in CASES:
        documented = case.status in documented_statuses(case.operation)
        assert documented or has_default_response(case.operation), str(case)


def test_every_field_of_the_contract_is_sent() -> None:
    """Every field the contract names for an operation is sent by one of its successful
    cases, every fixed-choice field with each of its values (across its cases, one of them
    successful) and with at least two in every case that varies it, so there is a baseline
    to compare with (unless the contract allows only one). A new
    field fails here until a case sends it or NOT_SENT names it with SERVICE_LOG's words."""
    for operation in operations():
        fields = contract_fields(operation)
        cases = [c for c in CASES if c.operation == operation]
        sent = set().union(*(c.fields() for c in cases if c.succeeds))
        unsent = {f for f in fields if f"{operation} {f}" in NOT_SENT}
        assert sent | unsent == set(fields), (operation, set(fields) - sent - unsent)
        for name, allowed in fields.items():
            if allowed is None or name.startswith("path:"):
                if name.startswith("path:"):
                    assert allowed is None, (operation, name, "a fixed-choice path field")
                continue
            varied = [c.choices[name] for c in cases if name in c.choices]
            assert varied, (operation, name, "a fixed-choice field sent with one value only")
            assert set().union(*map(set, varied)) == set(allowed), (operation, name)
            assert any(c.succeeds for c in cases if name in c.choices), (operation, name)
        for case in cases:
            for name, values in case.choices.items():
                assert name in fields, (str(case), name)
                assert name in case.fields(), (str(case), name)
                allowed = fields[name]
                if allowed is not None:
                    assert set(values) <= set(allowed), (str(case), name)
                multiple = len(values) >= 2 or len(allowed or ()) == 1
                assert multiple, (str(case), name, "no baseline to compare with")


def test_the_privacy_page_names_every_disclosed_field() -> None:
    """Each allow-listed field is in SERVICE_LOG's own words, and the page still says the
    logs never hold what was sent or the email address."""
    found = re.search(r"export const SERVICE_LOG =\s*'([^']*)'", SERVICE_LOG_SOURCE.read_text())
    assert found, "SERVICE_LOG not found"
    text = found.group(1)
    for words in [*DISCLOSED.values(), *NOT_SENT.values()]:
        assert words in text
    assert "never what you sent" in text
    assert "never your email address" in text


# The guard itself.


@pytest.mark.parametrize("case", CASES, ids=str)
def test_no_log_record_holds_anything_the_request_typed(case: Case) -> None:
    assert_nothing_typed_is_logged(case)


@pytest.mark.parametrize(
    ("case", "name"),
    [(c, n) for c in CASES for n in c.choices],
    ids=lambda v: v if isinstance(v, str) else str(v),
)
def test_no_log_record_follows_a_chosen_value_except_what_the_page_names(
    case: Case, name: str
) -> None:
    assert_no_record_follows_the_choice(case, name)


# Mutations: each logs something a request sent, the way a careless change would. The
# guard must fail on every one, or it proves nothing about the code it passes.


def _leak_verdict(monkeypatch: pytest.MonkeyPatch) -> None:
    """Codex's mutation (review round four): the submitted verdict in TrainingService.submit."""
    original = TrainingService.submit

    def submit(self: TrainingService, user_id: str, scenario_id: str, verdict: Verdict) -> Any:
        logger.info("attempt graded", extra={"verdict": verdict.value})
        return original(self, user_id, scenario_id, verdict)

    monkeypatch.setattr(TrainingService, "submit", submit)


def _leak_verdict_in_the_message(monkeypatch: pytest.MonkeyPatch) -> None:
    original = ProgressionService.answer

    def answer(
        self: ProgressionService, user_id: str, round_id: str, item_id: str, verdict: Verdict
    ) -> Any:
        logger.info(f"round answer {verdict}")
        return original(self, user_id, round_id, item_id, verdict)

    monkeypatch.setattr(ProgressionService, "answer", answer)


def _leak_verdict_as_a_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    original = ProgressionService.review

    def review(self: ProgressionService, user_id: str, item_id: str, verdict: Verdict) -> Any:
        logger.info("review", extra={"said_phishing": verdict is Verdict.PHISHING})
        return original(self, user_id, item_id, verdict)

    monkeypatch.setattr(ProgressionService, "review", review)


def _leak_scenario_id(monkeypatch: pytest.MonkeyPatch) -> None:
    original = TrainingService.submit

    def submit(self: TrainingService, user_id: str, scenario_id: str, verdict: Verdict) -> Any:
        logger.info("attempt", extra={"scenario": scenario_id})
        return original(self, user_id, scenario_id, verdict)

    monkeypatch.setattr(TrainingService, "submit", submit)


def _leak_round_item(monkeypatch: pytest.MonkeyPatch) -> None:
    original = ProgressionService.pool_clip

    def pool_clip(self: ProgressionService, user_id: str, item_id: str) -> Any:
        logger.warning("pool audio", extra={"item": item_id})
        return original(self, user_id, item_id)

    monkeypatch.setattr(ProgressionService, "pool_clip", pool_clip)


def _case(operation: str) -> Case:
    return next(c for c in CASES if c.operation == operation and c.succeeds)


@pytest.mark.parametrize(
    ("mutate", "check"),
    [
        (
            _leak_verdict,
            lambda: assert_no_record_follows_the_choice(_case("submitAttempt"), "body:verdict"),
        ),
        (
            _leak_verdict_in_the_message,
            lambda: assert_no_record_follows_the_choice(_case("answerRoundItem"), "body:verdict"),
        ),
        (
            _leak_verdict_as_a_flag,
            lambda: assert_no_record_follows_the_choice(_case("answerReviewItem"), "body:verdict"),
        ),
        (_leak_scenario_id, lambda: assert_nothing_typed_is_logged(_case("submitAttempt"))),
        (_leak_round_item, lambda: assert_nothing_typed_is_logged(_case("createPoolItemAudio"))),
    ],
    ids=lambda v: getattr(v, "__name__", "check"),
)
def test_the_guard_catches_what_codex_injected(
    monkeypatch: pytest.MonkeyPatch,
    mutate: Callable[[pytest.MonkeyPatch], None],
    check: Callable[[], None],
) -> None:
    mutate(monkeypatch)
    with pytest.raises(AssertionError):
        check()
