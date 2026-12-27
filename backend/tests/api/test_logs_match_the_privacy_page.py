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

import ast
import inspect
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
from phishai.domain.models import Scenario, ScenarioType, Verdict
from phishai.domain.progression import modules as md
from phishai.domain.progression.items import ItemUse
from phishai.domain.progression.learner import LearnerState
from phishai.domain.progression.pool import pool_item
from phishai.observability import logger
from phishai.ports import LearnerWrite
from phishai.progression_service import ProgressionService
from phishai.service import TrainingService
from tests.api.harness import NOW, OTHER_USER, USER, Api, build_api
from tests.api.test_b2b_routes import _stripe_sig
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
EARLIER_ROUND = "zq7round-0000"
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
SEEDED_FIX_IT = "zq7fixit-seeded"  # replaced by the id of the learner's ready fix-it
SEEDED_ORG = "zq7org-seeded"
SEEDED_INVITE = "zq7invite-seeded"
WEBHOOK_SECRET = "whsec_test_example"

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
    """The demo scenarios as the practice pool, under sentinel ids: three copies of each, so
    a second round finds fresh items (voice only: three copies of each call, so every
    served item is a call)."""
    repo = DynamoRepository(api.dynamodb, TABLE, sleep=lambda _: None)
    scenarios = [s for s in DEMO.values() if not voice_only or s.type.value == "voice"]
    for n in range(3):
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


def _wrong(item_id: str) -> str:
    return "legitimate" if _truth(item_id) == "phishing" else "phishing"


def _numbered_review(api: Api, body: Sent | None) -> dict[str, str]:
    """A missed item to review, after `attempt` - 1 wrong reviews of it."""
    item_id = _missed_round(api, body)["itemId"]
    for attempt in range(1, int((body or {}).get("attempt", 1))):
        wrong = {"verdict": _wrong(item_id), "attempt": attempt}
        assert api.call("answerReviewItem", json_body=wrong, itemId=item_id).status == 200
    return {"itemId": item_id}


def _correcting(api: Api, body: Sent | None) -> dict[str, str]:
    """A round in its correction phase with its first item answered wrongly, after
    `attempt` - 1 wrong corrections of it."""
    _pool(api)
    started = api.call(
        "startRound", json_body={"roundId": ROUND, "timeZone": ZONE, "corrections": True}
    )
    assert started.status == 201
    items = [i["scenario"]["id"] for i in started.body["round"]["items"]]
    api.clock[0] += timedelta(seconds=15)
    missed = {"verdict": _wrong(items[0])}
    assert (
        api.call("answerRoundItem", json_body=missed, roundId=ROUND, itemId=items[0]).status == 200
    )
    _play(api, items[1:], correct=True)
    for attempt in range(1, int((body or {}).get("attempt", 1))):
        wrong = {"verdict": _wrong(items[0]), "attempt": attempt}
        corrected = api.call(
            "answerRoundItemCorrection", json_body=wrong, roundId=ROUND, itemId=items[0]
        )
        assert corrected.status == 200
    return {"itemId": items[0]}


def _fix_it(api: Api, *, round_id: str = ROUND) -> str:
    """A completed round whose first item was answered wrongly: its fix-it, to see why."""
    _pool(api)
    started = api.call("startRound", json_body={"roundId": round_id, "timeZone": ZONE})
    assert started.status == 201
    items = [i["scenario"]["id"] for i in started.body["round"]["items"]]
    api.clock[0] += timedelta(seconds=15)
    missed = {"verdict": _wrong(items[0])}
    assert (
        api.call("answerRoundItem", json_body=missed, roundId=round_id, itemId=items[0]).status
        == 200
    )
    for item_id in items[1:]:
        api.clock[0] += timedelta(seconds=15)
        right = {"verdict": _truth(item_id)}
        assert (
            api.call("answerRoundItem", json_body=right, roundId=round_id, itemId=item_id).status
            == 200
        )
    assert api.call("completeRound", roundId=round_id).status == 200
    missed_id: str = items[0]
    return missed_id


def _fix_it_to_see(api: Api, body: Sent | None) -> dict[str, str]:
    return {"itemId": _fix_it(api)}


def _fix_it_ready(api: Api, body: Sent | None) -> dict[str, str]:
    """A fix-it seen a day ago, so its check can open."""
    item_id = _fix_it(api, round_id=EARLIER_ROUND)
    assert api.call("acknowledgeFixIt", itemId=item_id).status == 200
    api.clock[0] += timedelta(days=1)
    return {}


def _round_open(api: Api, body: Sent | None) -> dict[str, str]:
    """A round open under EARLIER_ROUND, which the start says it believes is open."""
    _pool(api)
    started = api.call("startRound", json_body={"roundId": EARLIER_ROUND, "timeZone": ZONE})
    assert started.status == 201
    return {}


def _voice_round(api: Api, body: Sent | None) -> dict[str, str]:
    _pool(api, voice_only=True)
    item_id = _start(api)[0]
    _expect_polly(api)
    return {"itemId": item_id}


def _b2b_org(api: Api, body: Sent | None) -> dict[str, str]:
    org_id: str = api.call("createOrg", json_body={"name": "Seeded Privacy Org"}).body["id"]
    return {"orgId": org_id}


def _b2b_invite(api: Api, body: Sent | None) -> dict[str, str]:
    org_id: str = api.call("createOrg", json_body={"name": "Seeded Invite Org"}).body["id"]
    code: str = api.call("createOrgInvite", orgId=org_id).body["code"]
    return {"orgId": org_id, "inviteCode": code}


def _b2b_org_with_member(api: Api, body: Sent | None) -> dict[str, str]:
    seeded = _b2b_invite(api, body)
    resp = api.call("joinOrg", user=OTHER_USER, json_body={"code": seeded["inviteCode"]})
    assert resp.status == 200
    return {"orgId": seeded["orgId"], "userId": OTHER_USER}


def _b2b_business_org(api: Api, body: Sent | None) -> dict[str, str]:
    org_id: str = api.call("createOrg", json_body={"name": "Seeded Watch Org"}).body["id"]
    payload = json.dumps(
        {
            "id": "evt_privacy_upgrade",
            "type": "checkout.session.completed",
            "data": {
                "object": {
                    "customer": "cus_privacy_001",
                    "subscription": "sub_privacy_001",
                    "metadata": {"org_id": org_id, "plan": "business"},
                }
            },
        }
    )
    ts = int(NOW.timestamp())
    api.call(
        "handleBillingWebhook",
        user=None,
        raw_body=payload,
        headers={"Stripe-Signature": _stripe_sig(payload, WEBHOOK_SECRET, ts)},
    )
    return {"orgId": org_id}


def _b2b_watch_ready(api: Api, body: Sent | None) -> dict[str, str]:
    seeded = _b2b_business_org(api, body)
    added = api.call(
        "addBrandWatchDomain", orgId=seeded["orgId"], json_body={"domain": "acme.example"}
    )
    assert added.status == 201
    api.ct_logs.hosts = ("acme-login.example",)
    return seeded


def _b2b_proficient(api: Api, body: Sent | None) -> dict[str, str]:
    records = {
        channel: md.ModuleRecord(
            status=md.ModuleStatus.PROFICIENT,
            first_proficient_at=NOW - timedelta(days=1),
            phishing=tuple(
                md.RecordAnswer(item_id=f"p-{n}", tier=2, correct=True, at=NOW) for n in range(8)
            ),
            genuine=tuple(
                md.RecordAnswer(item_id=f"g-{n}", tier=2, correct=True, at=NOW) for n in range(8)
            ),
            phishing_history=md.History(answered=8, correct=8, harder_correct=4),
            genuine_history=md.History(answered=8, correct=8, harder_correct=4),
        )
        for channel in ScenarioType
    }
    state = LearnerState(version=1, modules=records, modules_migrated=True)
    assert isinstance(api.b2b._store, DynamoRepository)
    api.b2b._store.save_learner(USER, LearnerWrite(state=state, expected_version=0))
    return {}


def _b2b_certificate(api: Api, body: Sent | None) -> dict[str, str]:
    _b2b_proficient(api, body)
    cert_id: str = api.call(
        "issueCertificate", json_body={"recipientLabel": "Private Zq7 Label"}
    ).body["certificateId"]
    return {"certificateId": cert_id}


def _b2b_webhook(api: Api, body: Sent | None) -> dict[str, str]:
    payload = json.dumps(
        {
            "id": "evt_zq7privacy_001",
            "type": "checkout.session.completed",
            "data": {"object": {}},
        }
    )
    ts = int(NOW.timestamp())
    return {
        "__raw_body__": payload,
        "__sig__": _stripe_sig(payload, WEBHOOK_SECRET, ts),
    }


@dataclass(frozen=True)
class Case:
    operation: str
    status: int  # the status the request must reach, so its own logging path runs
    user: str | None = USER
    body: Sent | None = None
    params: dict[str, str] = field(default_factory=dict)  # SEEDED: from prepare
    query: dict[str, str] | None = None
    # Fields ("body:<name>", "query:<name>") sent with each of these values in turn.
    choices: dict[str, tuple[Any, ...]] = field(default_factory=dict)
    prepare: Prepare = _nothing
    # A record the request must produce, so the test is known to reach that logging path.
    expects: str | None = None
    raw_webhook: bool = False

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
FLAG = (False, True)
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
    Case(
        "startRound",
        201,
        body={
            "roundId": ROUND,
            "timeZone": ZONE,
            "corrections": False,
            "ifOpenRound": EARLIER_ROUND,
        },
        choices={"body:corrections": FLAG},
        prepare=_round_open,
    ),
    Case(
        "startRound",
        201,
        body={"roundId": ROUND, "timeZone": ZONE, "fixItCheck": True, "fixItId": SEEDED_FIX_IT},
        choices={"body:fixItCheck": FLAG},
        prepare=_fix_it_ready,
    ),
    Case("getCurrentRound", 200, prepare=_open_round),
    Case(
        "answerRoundItem",
        200,
        body={"verdict": "phishing"},
        params={"roundId": ROUND, "itemId": SEEDED},
        choices=VERDICT,
        prepare=_open_round,
    ),
    Case(
        "completeRound",
        200,
        body={"corrections": False},
        params={"roundId": ROUND},
        choices={"body:corrections": FLAG},
        prepare=_answered_round,
    ),
    Case(
        "answerRoundItemCorrection",
        200,
        body={"verdict": "phishing", "attempt": 1},
        params={"roundId": ROUND, "itemId": SEEDED},
        choices={**VERDICT, "body:attempt": (1, 2)},
        prepare=_correcting,
    ),
    Case("getFixIts", 200, prepare=_fix_it_to_see),
    Case("acknowledgeFixIt", 200, params={"itemId": SEEDED}, prepare=_fix_it_to_see),
    Case(
        "getLearnerRecords",
        200,
        query={"cursor": "0.0"},
        choices={"query:cursor": ("0.0", "1.0")},
        prepare=_answered_round,
    ),
    Case("addPracticePoolItem", 201, prepare=_model_answer, expects="bedrock converse"),
    Case("createPoolItemAudio", 200, params={"itemId": SEEDED}, prepare=_voice_round),
    Case("getProgression", 200, prepare=_answered_round),
    Case("listReviewItems", 200, prepare=_missed_round),
    Case(
        "answerReviewItem",
        200,
        body={"verdict": "phishing", "attempt": 1},
        params={"itemId": SEEDED},
        choices={**VERDICT, "body:attempt": (1, 2)},
        prepare=_numbered_review,
    ),
    Case("listOrgs", 200, prepare=_b2b_org),
    Case(
        "createOrg",
        201,
        body={"name": "Zq7 Organization", "displayLabel": "Zq7 Owner Label"},
    ),
    Case("getOrg", 200, params={"orgId": SEEDED}, prepare=_b2b_org),
    Case(
        "createOrgInvite",
        201,
        params={"orgId": SEEDED},
        body={"maxUses": 1, "expiresInDays": 1},
        choices={"body:maxUses": (1, 10), "body:expiresInDays": (1, 7)},
        prepare=_b2b_org,
    ),
    Case(
        "joinOrg",
        200,
        user=OTHER_USER,
        body={"code": SEEDED_INVITE, "displayLabel": "Zq7 Member Label"},
        prepare=_b2b_invite,
    ),
    Case("listOrgMembers", 200, params={"orgId": SEEDED}, prepare=_b2b_org),
    Case(
        "removeOrgMember",
        200,
        params={"orgId": SEEDED, "userId": SEEDED},
        prepare=_b2b_org_with_member,
    ),
    Case(
        "getOrgComplianceReport",
        200,
        params={"orgId": SEEDED},
        query={"format": "json"},
        choices={"query:format": ("json", "csv")},
        prepare=_b2b_org,
    ),
    Case("listBrandWatchAlerts", 200, params={"orgId": SEEDED}, prepare=_b2b_business_org),
    Case(
        "addBrandWatchDomain",
        201,
        params={"orgId": SEEDED},
        body={"domain": "zq7brand.example"},
        prepare=_b2b_business_org,
    ),
    Case("scanBrandWatch", 200, params={"orgId": SEEDED}, prepare=_b2b_watch_ready),
    Case("listCertificates", 200, prepare=_b2b_certificate),
    Case(
        "issueCertificate",
        201,
        body={"recipientLabel": "Zq7 Learner Name"},
        prepare=_b2b_proficient,
    ),
    Case(
        "verifyCertificate",
        200,
        user=None,
        params={"certificateId": SEEDED},
        prepare=_b2b_certificate,
    ),
    Case(
        "createCheckoutSession",
        200,
        body={
            "plan": "pro",
            "orgId": SEEDED_ORG,
            "successUrl": "https://zq7host.example/success",
            "cancelUrl": "https://zq7host.example/cancel",
        },
        choices={"body:plan": ("pro", "team", "business")},
        prepare=_b2b_business_org,
    ),
    Case(
        "createPortalSession",
        200,
        body={
            "orgId": SEEDED_ORG,
            "returnUrl": "https://zq7host.example/billing",
        },
        prepare=_b2b_business_org,
    ),
    Case(
        "handleBillingWebhook",
        200,
        user=None,
        prepare=_b2b_webhook,
        raw_webhook=True,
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


NUMBER = "number"


def _kind(schema: dict[str, Any], where: tuple[str, str]) -> tuple[Any, ...] | str | None:
    resolved = _resolve(schema)
    if "enum" in resolved:
        return tuple(resolved["enum"])
    if resolved.get("type") == "boolean":
        return FLAG
    if resolved.get("type") == "integer":
        return NUMBER
    # A nested field would need its own coverage here; none exists yet.
    assert resolved.get("type") == "string", (where, resolved.get("type"))
    return None


def contract_fields(operation: str) -> dict[str, tuple[Any, ...] | str | None]:
    """Every field the operation takes ("path:<name>", "query:<name>", "body:<name>"): its
    allowed values when the contract fixes them (an enum, a boolean), NUMBER for an integer,
    else None (free text)."""
    method, path = operations()[operation]
    item = spec()["paths"][path]
    found: dict[str, tuple[Any, ...] | str | None] = {}
    for parameter in [*item.get("parameters", []), *item[method.lower()].get("parameters", [])]:
        resolved = _resolve(parameter)
        name = f"{resolved['in']}:{resolved['name']}"
        found[name] = _kind(resolved["schema"], (operation, name))
    body = item[method.lower()].get("requestBody", {}).get("content", {}).get("application/json")
    if body:
        schema = _resolve(body["schema"])
        assert schema.get("type") == "object", (operation, "a body that is not an object")
        for name, prop in schema.get("properties", {}).items():
            found[f"body:{name}"] = _kind(prop, (operation, name))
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
        if body and body.get("fixItId") == SEEDED_FIX_IT:
            body = {**body, "fixItId": api.call("getFixIts").body["items"][0]["id"]}
        if body and body.get("orgId") == SEEDED_ORG:
            body = {**body, "orgId": prepared["orgId"]}
        if body and body.get("code") == SEEDED_INVITE:
            body = {**body, "code": prepared["inviteCode"]}
        underlying.addHandler(handler)
        try:
            if case.raw_webhook:
                response = api.call(
                    case.operation,
                    user=case.user,
                    raw_body=prepared["__raw_body__"],
                    headers={"Stripe-Signature": prepared["__sig__"]},
                )
            else:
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
    # Free text is a string the contract does not fix, sent with one value: a varied one is
    # checked against its baseline instead (an empty hidden field sends nothing).
    kinds = contract_fields(case.operation)
    sent = [
        *((f"body:{k}", v) for k, v in (body or {}).items()),
        *((f"query:{k}", v) for k, v in (query or {}).items()),
        *((f"path:{k}", v) for k, v in params.items()),
    ]
    free = [v for k, v in sent if kinds[k] is None and k not in case.choices and v]
    return Run(handler.records, free)


def _with(case: Case, name: str, value: Any) -> tuple[Sent | None, dict[str, str] | None]:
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
        assert isinstance(value, str), (str(case), value)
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
                # A string is compared directly; any other value (a flag, a number) only
                # through the baseline, since counts and flags of the service's own repeat
                # small values.
                if (
                    key not in DISCLOSED
                    and isinstance(value, str)
                    and value
                    and isinstance(logged, str)
                ):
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
    cases. A fixed-choice field (an enum, a boolean) is sent with each of its values across
    the cases, a number with at least two values, each varied in a successful case, so
    there is a baseline to compare with; a string is sent with a distinctive value (eight
    characters or more), or varied when its form cannot be (a cursor). A new field fails
    here until a case sends it or NOT_SENT names it with SERVICE_LOG's words."""
    for operation in operations():
        fields = contract_fields(operation)
        cases = [c for c in CASES if c.operation == operation]
        sent = set().union(*(c.fields() for c in cases if c.succeeds))
        unsent = {f for f in fields if f"{operation} {f}" in NOT_SENT}
        assert sent | unsent == set(fields), (operation, set(fields) - sent - unsent)
        for name, kind in fields.items():
            if name.startswith("path:"):
                assert kind is None, (operation, name, "a path field that is not free text")
            if kind is None or name in unsent:
                continue
            varied = [c.choices[name] for c in cases if name in c.choices]
            assert any(c.succeeds for c in cases if name in c.choices), (operation, name)
            if kind == NUMBER:
                assert all(len(set(v)) >= 2 for v in varied), (operation, name)
            else:
                assert set().union(*map(set, varied)) == set(kind), (operation, name)
        for case in cases:
            for name, values in case.choices.items():
                assert name in fields, (str(case), name)
                assert name in case.fields(), (str(case), name)
                kind = fields[name]
                if isinstance(kind, tuple):
                    assert set(values) <= set(kind), (str(case), name)
                one_allowed = isinstance(kind, tuple) and len(kind) == 1
                assert len(values) >= 2 or one_allowed, (str(case), name, "no baseline")
            if case.succeeds:
                for name in case.fields():
                    value = {**(case.body or {}), **(case.query or {}), **case.params}.get(
                        name.split(":", 1)[1]
                    )
                    if fields[name] is None and name not in case.choices and value != SEEDED:
                        assert isinstance(value, str), (str(case), name)
                        assert len(value) >= 8, (str(case), name, "not distinctive")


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
# guard must fail on every one, or it proves nothing about the code it passes. Each
# mutation wraps the real method with its own signature, forwarding every argument (round
# five: a wrapper without PR 23's `attempt` made the route fail with 500 before its logging
# ran, and the status check's failure passed for the guard's), and the test first proves
# that every request still reaches its success status and that the injected record is
# written, then that the guard fails on the comparison meant to catch it.


def _inject(
    monkeypatch: pytest.MonkeyPatch,
    owner: type,
    method: str,
    log: Callable[[dict[str, Any]], None],
) -> None:
    """Replace owner.method with one that logs from its bound arguments, then runs the
    original with exactly the arguments it was given."""
    original = getattr(owner, method)
    signature = inspect.signature(original)

    def wrapper(self: Any, *args: Any, **kwargs: Any) -> Any:
        log(signature.bind(self, *args, **kwargs).arguments)
        return original(self, *args, **kwargs)

    monkeypatch.setattr(owner, method, wrapper)


def _leak_verdict(monkeypatch: pytest.MonkeyPatch) -> None:
    """Codex's mutation (review round four): the submitted verdict in TrainingService.submit."""
    _inject(
        monkeypatch,
        TrainingService,
        "submit",
        lambda a: logger.info("attempt graded", extra={"verdict": a["verdict"].value}),
    )


def _leak_verdict_in_the_message(monkeypatch: pytest.MonkeyPatch) -> None:
    _inject(
        monkeypatch,
        ProgressionService,
        "answer",
        lambda a: logger.info(f"round answer {a['verdict']}"),
    )


def _leak_verdict_as_a_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    _inject(
        monkeypatch,
        ProgressionService,
        "review",
        lambda a: logger.info("review", extra={"said_phishing": a["verdict"] is Verdict.PHISHING}),
    )


def _leak_scenario_id(monkeypatch: pytest.MonkeyPatch) -> None:
    _inject(
        monkeypatch,
        TrainingService,
        "submit",
        lambda a: logger.info("attempt", extra={"scenario": a["scenario_id"]}),
    )


def _leak_round_item(monkeypatch: pytest.MonkeyPatch) -> None:
    _inject(
        monkeypatch,
        ProgressionService,
        "pool_clip",
        lambda a: logger.warning("pool audio", extra={"item": a["item_id"]}),
    )


def _case(operation: str) -> Case:
    return next(c for c in CASES if c.operation == operation and c.succeeds)


@dataclass(frozen=True)
class Mutation:
    inject: Callable[[pytest.MonkeyPatch], None]
    operation: str
    marker: str  # the start of the message the injected logging writes
    choice: str | None  # the field the guard varies, or None for the free text guard
    # The assertion's arguments that mean the intended comparison failed.
    caught: Callable[[Case, tuple[Any, ...]], bool]

    def __str__(self) -> str:
        return self.inject.__name__


def _baseline_differs(case: Case, args: tuple[Any, ...]) -> bool:
    # assert_no_record_follows_the_choice's last assertion: the records follow the value.
    return args == (str(case), "body:verdict")


MUTATIONS = [
    Mutation(
        _leak_verdict,
        "submitAttempt",
        "attempt graded",
        "body:verdict",
        # A logged string equal to the value sent, in the field the mutation added.
        lambda case, args: args == (str(case), "body:verdict", "verdict"),
    ),
    Mutation(
        _leak_verdict_in_the_message,
        "answerRoundItem",
        "round answer",
        "body:verdict",
        _baseline_differs,
    ),
    Mutation(
        _leak_verdict_as_a_flag, "answerReviewItem", "review", "body:verdict", _baseline_differs
    ),
    Mutation(
        _leak_scenario_id,
        "submitAttempt",
        "attempt",
        None,
        lambda case, args: len(args) == 3 and args[0] == str(case) and args[2] == "attempt",
    ),
    Mutation(
        _leak_round_item,
        "createPoolItemAudio",
        "pool audio",
        None,
        lambda case, args: len(args) == 3 and args[0] == str(case) and args[2] == "pool audio",
    ),
]


def _reaches_success_and_logs(mutation: Mutation, case: Case) -> None:
    """Every request the guard will make, under the mutation: it reaches the case's success
    status (_run asserts it) and the injected record is among its records."""
    if mutation.choice is None:
        sent = [(case.body, case.query)]
    else:
        sent = [_with(case, mutation.choice, v) for v in case.choices[mutation.choice]]
    for body, query in sent:
        messages = [r.getMessage() for r in _run(case, body, query).records]
        assert any(m.startswith(mutation.marker) for m in messages), (str(case), messages)


@pytest.mark.parametrize("mutation", MUTATIONS, ids=str)
def test_the_guard_catches_what_codex_injected(
    monkeypatch: pytest.MonkeyPatch, mutation: Mutation
) -> None:
    case = _case(mutation.operation)
    mutation.inject(monkeypatch)
    _reaches_success_and_logs(mutation, case)
    choice = mutation.choice
    check: Callable[[], None] = (
        (lambda: assert_nothing_typed_is_logged(case))
        if choice is None
        else (lambda: assert_no_record_follows_the_choice(case, choice))
    )
    with pytest.raises(AssertionError) as failed:
        check()
    # Pytest's rewriting appends its explanation after the assertion's own message, the
    # tuple each guard assertion names; anything else (a status check, a bare assert) fails.
    message = str(failed.value).split("\n", 1)[0]
    try:
        named = ast.literal_eval(message)
    except ValueError, SyntaxError:
        pytest.fail(f"not the guard's comparison: {message}")
    assert isinstance(named, tuple), message
    assert mutation.caught(case, named), message
