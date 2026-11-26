"""What the service logs, checked against what the privacy page says about its logs.

The privacy page's "Logs and backups" (frontend/src/features/legal/retention.ts,
SERVICE_LOG) says the service's own logs record what it did, never what you sent and
never your email address. This drives every operation of the contract through the real
app (moto, stubbed Bedrock) and reads every record the service logger writes:

- every free text value a request carries (body fields and path ids) is a distinctive
  sentinel, and no record holds any of them, in any field or traceback;
- every value from a fixed list (an enum body field, the demo's query) is sent with each
  allowed value in turn, each on a fresh table, and the records must be the same whatever
  was sent, apart from the fields on DISCLOSED, each of which SERVICE_LOG names.

Review round three (Codex): the waitlist logged the submitted source tag
(`waitlist_source`), which "never what you sent" did not allow.
"""

import json
import logging
import re
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import boto3
import pytest

from phishai.domain.analysis import MessageKind
from phishai.domain.models import ScenarioType, Verdict
from phishai.domain.waitlist import ConsentVersion, WaitlistSource
from phishai.observability import logger
from tests.api.harness import USER, Api, build_api
from tests.bedrock_stubs import text_response
from tests.conftest import REGION, TABLE
from tests.contract.openapi import operations

SERVICE_LOG_SOURCE = (
    Path(__file__).resolve().parents[3] / "frontend" / "src" / "features" / "legal" / "retention.ts"
)

# Log fields whose value can follow a fixed-list value the request chose, each with the
# words of SERVICE_LOG that disclose it. Nothing a visitor types is ever on this list.
DISCLOSED: dict[str, str] = {
    # Admitted, discarded or full: a filled hidden field means the request is not kept.
    "waitlist_outcome": "whether it kept a waitlist request",
}

# Distinctive values for everything a request can carry as free text.
EMAIL = "zq7mailbox@zq7domain.example"
SENTINELS = (
    "zq7mailbox",
    "zq7domain",
    "zq7honeypot",
    "zq7content",
    "zq7link",
    "zq7round",
    "zq7scenario",
    "zq7item",
)
ANALYSIS = {
    "verdict": "likely_phishing",
    "confidence": "high",
    "summary": "The message pushes you to pay through a link.",
    "indicators": [{"category": "urgency_or_threat", "evidence": "Pay now", "severity": "medium"}],
    "recommendedActions": ["Do not use the link."],
}


def _blocked(api: Api) -> None:
    api.bedrock.add_response("converse", text_response({}, "guardrail_intervened"))


def _analysis(api: Api) -> None:
    api.bedrock.add_response("converse", text_response(ANALYSIS))


@dataclass(frozen=True)
class Case:
    operation: str
    user: str | None = USER
    body: dict[str, Any] | None = None
    params: dict[str, str] = field(default_factory=dict)
    query: dict[str, str] | None = None
    # Body (or "?name" query) fields that take a value from a fixed list, with every value.
    choices: dict[str, tuple[str, ...]] = field(default_factory=dict)
    prepare: Callable[[Api], None] | None = None
    # A record the request must produce, so the test is known to reach the logging path.
    expects: str | None = None


def _values(enum: type[Any]) -> tuple[str, ...]:
    return tuple(member.value for member in enum)


VERDICTS = _values(Verdict)
CASES = [
    Case(
        "listDemoScenarios",
        user=None,
        query={"type": "email"},
        choices={"?type": _values(ScenarioType)},
    ),
    Case(
        "submitDemoAttempt",
        user=None,
        body={"verdict": "phishing"},
        params={"scenarioId": "demo-email-01"},
        choices={"verdict": VERDICTS},
    ),
    Case(
        "submitDemoAttempt",
        user=None,
        body={"verdict": "phishing"},
        params={"scenarioId": "zq7scenario"},
    ),
    Case(
        "joinWaitlist",
        user=None,
        body={"email": EMAIL, "consentVersion": "2026-11-25", "source": "ads"},
        choices={"source": _values(WaitlistSource), "consentVersion": _values(ConsentVersion)},
        expects="waitlist request",
    ),
    Case(
        "joinWaitlist",
        user=None,
        body={"email": EMAIL, "consentVersion": "2026-11-25", "website": "zq7honeypot"},
        choices={"website": ("", "zq7honeypot")},
        expects="waitlist request",
    ),
    Case(
        "generateScenario",
        body={"type": "email"},
        choices={"type": _values(ScenarioType)},
        prepare=_blocked,
        expects="content blocked by the guardrail",
    ),
    # No model answer queued: the failure path.
    Case("generateScenario", body={"type": "voice"}, expects="upstream model failure"),
    Case("submitAttempt", body={"verdict": "phishing"}, params={"scenarioId": "zq7scenario"}),
    Case("createScenarioAudio", params={"scenarioId": "zq7scenario"}),
    Case("getProgress"),
    Case(
        "analyzeMessage",
        body={"kind": "email", "content": "Pay now zq7content https://zq7link.example/pay"},
        choices={"kind": _values(MessageKind)},
        prepare=_analysis,
        expects="bedrock converse",
    ),
    Case(
        "analyzeMessage",
        body={"kind": "url", "content": "https://zq7link.example/zq7content"},
        expects="upstream model failure",
    ),
    Case(
        "startRound",
        body={"roundId": "zq7round-0001", "timeZone": "America/New_York"},
        choices={"timeZone": ("America/New_York", "Asia/Kolkata", "UTC")},
    ),
    Case("getCurrentRound"),
    Case(
        "answerRoundItem",
        body={"verdict": "phishing"},
        params={"roundId": "zq7round-0001", "itemId": "zq7item-0001"},
    ),
    Case("completeRound", params={"roundId": "zq7round-0001"}),
    Case("addPracticePoolItem"),
    Case("createPoolItemAudio", params={"itemId": "zq7item-0001"}),
    Case("getProgression"),
    Case("listReviewItems"),
    Case("answerReviewItem", body={"verdict": "phishing"}, params={"itemId": "zq7item-0001"}),
]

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


def _logs_of(
    case: Case, body: dict[str, Any] | None, query: dict[str, str] | None
) -> list[logging.LogRecord]:
    handler = _Records()
    underlying = logging.getLogger(logger.name)
    with _world() as api:
        if case.prepare:
            case.prepare(api)
        underlying.addHandler(handler)
        try:
            api.call(
                case.operation,
                user=case.user,
                json_body=body,
                query=query,
                **case.params,  # type: ignore[arg-type]
            )
        finally:
            underlying.removeHandler(handler)
    return handler.records


def _with(case: Case, name: str, value: str) -> tuple[dict[str, Any] | None, dict[str, str] | None]:
    if name.startswith("?"):
        return case.body, {**(case.query or {}), name[1:]: value}
    return {**(case.body or {}), name: value}, case.query


def test_every_operation_of_the_contract_is_driven() -> None:
    assert {c.operation for c in CASES} == set(operations())


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.operation)
def test_no_log_record_holds_anything_the_request_typed(case: Case) -> None:
    records = _logs_of(case, case.body, case.query)
    if case.expects:
        assert case.expects in [r.getMessage() for r in records]
    for record in records:
        text = _text(record)
        for sentinel in SENTINELS:
            assert sentinel not in text, (case.operation, sentinel, record.getMessage())


def _comparable(records: list[logging.LogRecord]) -> list[tuple[str, str, dict[str, Any]]]:
    return [
        (
            r.levelname,
            r.getMessage(),
            {k: v for k, v in _fields(r).items() if k not in DISCLOSED},
        )
        for r in records
    ]


@pytest.mark.parametrize(
    ("case", "name"),
    [(c, n) for c in CASES for n in c.choices],
    ids=lambda v: v if isinstance(v, str) else v.operation,
)
def test_no_log_record_follows_a_chosen_value_except_what_the_page_names(
    case: Case, name: str
) -> None:
    seen = []
    for value in case.choices[name]:
        body, query = _with(case, name, value)
        records = _logs_of(case, body, query)
        seen.append(_comparable(records))
        for record in records:
            for key, logged in _fields(record).items():
                if key not in DISCLOSED and value and isinstance(logged, str):
                    assert logged != value, (case.operation, name, key)
    assert all(s == seen[0] for s in seen), (case.operation, name)


def test_the_privacy_page_names_every_disclosed_field() -> None:
    """Each allow-listed field is in SERVICE_LOG's own words, and the page still says the
    logs never hold what was sent or the email address."""
    found = re.search(r"export const SERVICE_LOG =\s*'([^']*)'", SERVICE_LOG_SOURCE.read_text())
    assert found, "SERVICE_LOG not found"
    text = found.group(1)
    for words in DISCLOSED.values():
        assert words in text
    assert "never what you sent" in text
    assert "never your email address" in text
