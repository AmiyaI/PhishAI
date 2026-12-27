"""The journey that writes api/compatibility/stored-items.json: what this release stores,
item by item, for the raw-items probe (tests/stored_items.py, docs/architecture.md, Stored
records).

A deterministic play (fixed clock, ids, seeds and waitlist revisions) through the real
app on moto (tests/api/harness.py: the HTTP routes, the services, the DynamoDB adapter),
plus the adapter and owner-script paths no route reaches: two learners' rounds with
corrections, completion, reviews wrong then right, a fix-it seen and its check the next
day, several days, a round left to expire and settled, an analysis award; attempts and
the profile; a generated scenario stored; audio claims, one taken over; the practice pool
seeded, fills reserved, released and published, items parked and adopted, the backfill's
judgement; a waitlist join, its repeat, a hidden-field join, and the owner's purge; and,
with team mode on and by accounts of their own, a team from its creation to a member
leaving, and another team deleted.

Then the boundary step: for every numeric and length limit in this release's stored-schema
snapshot, and for every field a custom validator of ours checks, a stored record holding a
value at that limit (found by asking this release's own models what they accept), written
through the adapter's own write paths. So a release that widens a limit, by a constant, a
`functools.partial` or a closure, writes a value the release before it can be shown to
refuse. A limit the release's acknowledgement declares read-only (reads_only) is written
at the bound it declares, the release before's: the boundary witnesses are what this
release can emit, and reads_only_problems checks its writers keep to it.

Last, what this release's own read paths and conditional writes make of the items it
stored (tests/stored_items.py, observe): the fixture's `expected`, which the release a
rollback returns to must reproduce.

`journey(dynamodb)` returns the fixture and what the journey covered; `main` writes it
standalone (its own moto), which is how the reproductions run it from a changed copy of the
source.
"""

import ast
import contextlib
import copy
import importlib.util
import inspect
import json
import math
import os
import sys
import textwrap
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import FrameType, ModuleType
from typing import Any

import boto3
from moto import mock_aws
from pydantic import BaseModel, ValidationError

from phishai.adapters import dynamodb as adapter
from phishai.adapters.dynamodb import DynamoRepository
from phishai.adapters.teams import DynamoTeamStore
from phishai.domain import persisted
from phishai.domain.demo import load_demo_pool
from phishai.domain.grading import Attempt
from phishai.domain.models import Scenario, ScenarioType, Verdict
from phishai.domain.profile import LearnerProfile
from phishai.domain.progression import learner as ln
from phishai.domain.progression import pool
from phishai.domain.progression.items import ItemUse, PoolItem, Revisit, tier_for_difficulty
from phishai.domain.progression.pool import Reservation, pool_item
from phishai.domain.progression.records import AnswerEntry, ModuleEvent
from phishai.domain.quota import QuotaKind
from phishai.domain.teams.model import (
    MemberProgress,
    TeamActivityEntry,
    TeamActivityKind,
    TeamState,
)
from phishai.ports import LearnerWrite, TeamCredit, TeamWrite
from tests import stored_items as si
from tests import stored_schema
from tests.api.harness import NOW, OTHER_USER, USER, Api, build_api
from tests.conftest import REGION, TABLE
from tests.pool_templates import demo_template

type Json = Any

PRACTICE = ItemUse.PRACTICE
BOUNDARY_POOL = ItemUse.ASSESSMENT  # boundary reservations, apart from what rounds serve
SCENARIOS = {s.id: s for s in load_demo_pool()}
ZONE = "America/New_York"
ROUNDS = [f"0d5e1a2b-0000-4000-8000-{n:012d}" for n in range(1, 20)]
REVISIT_USER = "8d1f6a2e-0000-4000-8000-0000000000a3"
TEAM_USERS = [f"8d1f6a2e-0000-4000-8000-0000000000b{n}" for n in range(1, 6)]
GENERATED = [f"5c0ffee0-0000-4000-8000-a{n:011d}" for n in range(1, 5)]
SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
DESCRIPTION = (
    "Every DynamoDB item this release's journey stores (tests/stored_items_journey.py),"
    " each attribute as DynamoDB holds it (typed values; binary in base64, sets sorted):"
    " the raw-items probe's input. The release gate tolerant-readers-before-new-stored-fields"
    " loads it into moto and has the release a rollback returns to read every item through"
    " its own adapter and services, compute the journey's views and rewrite each kind of"
    " document, leaving the raw items unchanged but for what each rewrite legitimately"
    " changes (tests/stored_items.py, read_back, from that release's tree). Generated and"
    " checked current by backend/tests/adapters/test_stored_items.py (UPDATE_FIXTURES=1"
    " rewrites it); never edit it by hand (docs/architecture.md, Stored records)."
)
CAP = 1024  # the longest text or list, and 2**53 the largest number, a search tries

# Limits no stored record can hold at the bound, each with the reason (reviewed: the
# coverage test fails when the set of limits not written differs from this one).
UNREPRESENTABLE: Mapping[str, str] = {
    "LearnerState/version minimum 0": "version 0 means never stored: a stored state is 1 on",
    "LearnerProfile/version minimum 0": "version 0 means never stored: a stored profile is 1 on",
    "TeamState/version minimum 0": "version 0 means never stored: a stored team is 1 on",
    "TeamState/activityCount minimum 0": "a team is stored with the entry that created it",
    "MemberProgress/version minimum 0": "version 0 means never stored: a stored part is 1 on",
}

# A limit widened for reading only (docs/architecture.md, Stored records, Two-step
# changes): the reading release accepts the wider bound and writes none beyond the old one.
# Its acknowledgement in api/release-gates.json declares it, by the limit's key and the
# bound the release before accepts ("readsOnly": {"PoolItem/tier maximum": 3}); the gate
# checks that bound against that release's snapshot, the boundary step writes at it, and
# reads_only_problems checks that this release's own writers keep to it.
GATES = Path(__file__).resolve().parents[2] / "api" / "release-gates.json"


def reads_only() -> dict[str, Any]:
    """The read-only limits the acknowledgement of this release's snapshot declares (an
    entry whose `to` is this snapshot's fingerprint), by key: the bound writers keep to."""
    if not GATES.is_file():
        return {}
    current = stored_schema.fingerprint(stored_schema.snapshot())
    found: dict[str, Any] = {}
    for gate in json.loads(GATES.read_text())["gates"]:
        for entry in gate.get("schemaChanges", ()):
            if entry.get("to") == current:
                found |= entry.get("readsOnly") or {}
    return found


def _largest_tier_written() -> int:
    """The largest tier any writer of this release produces: a scenario's difficulty
    folded into its tier (pool.pool_item), and the tiers fills are planned in (pool.TIERS).
    Every other tier stored is copied from one of these."""
    folded = []
    for difficulty in range(-100, 101):
        with contextlib.suppress(ValueError):
            folded.append(tier_for_difficulty(difficulty))
    return max(*folded, *pool.TIERS)


# What this release's writers produce at most (or least) for a limit, by the field and the
# keyword: what a read-only declaration is checked against. A limit with no entry cannot be
# declared read-only until one is added from the code that writes it.
WRITER_CAPS: Mapping[tuple[str, str], Callable[[], int]] = {
    ("tier", "maximum"): _largest_tier_written,
}
_UPPER = frozenset({"maximum", "maxLength", "maxItems"})
_LOWER = frozenset({"minimum", "minLength", "minItems"})


def reads_only_problems(declared: Mapping[str, Any]) -> list[str]:
    """What is wrong with read-only declarations: a limit whose writers are not known, or
    whose writers produce a value beyond the declared bound."""
    found: list[str] = []
    for key, bound in sorted(declared.items()):
        place, _, keyword = key.rpartition(" ")
        alias = place.partition("/")[2]
        cap = WRITER_CAPS.get((alias, keyword))
        if cap is None or keyword not in _UPPER | _LOWER:
            found.append(
                f"{key}: declared read-only, but nothing says what this release's writers"
                " produce there (tests/stored_items_journey.py, WRITER_CAPS)"
            )
            continue
        written = cap()
        if (written > bound) if keyword in _UPPER else (written < bound):
            found.append(
                f"{key}: declared read-only at {bound}, but this release's writers produce"
                f" {written}: this is the writing release, so the declaration goes"
            )
    return found


# Which adapter methods write, and which the journey ran.

_WRITES = frozenset(
    {"put_item", "update_item", "delete_item", "transact_write_items", "batch_write_item"}
)


def write_methods() -> frozenset[str]:
    """The adapters' public methods that write to the table, directly or through their
    private helpers, read from their source."""
    return _write_methods_of(DynamoRepository) | _write_methods_of(DynamoTeamStore)


def _write_methods_of(adapter_class: type) -> frozenset[str]:
    tree = ast.parse(textwrap.dedent(inspect.getsource(adapter_class)))
    (cls,) = [n for n in tree.body if isinstance(n, ast.ClassDef)]
    direct: dict[str, bool] = {}
    calls: dict[str, set[str]] = {}
    for method in cls.body:
        if not isinstance(method, ast.FunctionDef):
            continue
        direct[method.name] = False
        calls[method.name] = set()
        for node in ast.walk(method):
            if not isinstance(node, ast.Attribute):
                continue
            owner = node.value
            if (
                node.attr in _WRITES
                and isinstance(owner, ast.Attribute)
                and owner.attr == "_client"
            ):
                direct[method.name] = True
            if isinstance(owner, ast.Name) and owner.id == "self":
                calls[method.name].add(node.attr)
    writes = {m for m, d in direct.items() if d}
    while True:
        more = {m for m, inner in calls.items() if inner & writes} - writes
        if not more:
            break
        writes |= more
    return frozenset(m for m in writes if not m.startswith("_"))


type Written = tuple[str, str, str, str]  # an item's keys, an attribute, its DynamoDB type


def _written_keys(name: str, kwargs: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    if name == "put_item":
        return [kwargs["Item"]]
    if name in {"update_item", "delete_item"}:
        return [kwargs["Key"]]
    if name == "transact_write_items":
        return [
            op.get("Item") or op["Key"]
            for item in kwargs["TransactItems"]
            for op in item.values()
            if isinstance(op, Mapping)
        ]
    raise AssertionError(f"the journey records no attributes for {name}")


class _Recording:
    """The table client, recording which public adapter method each write ran under, and
    each attribute every write left on the items it wrote (so an attribute a later write
    removes, such as an emptied set, is in the layout inventory too)."""

    def __init__(
        self,
        client: Any,
        repo: DynamoRepository | DynamoTeamStore,
        seen: set[str],
        written: set[Written],
    ) -> None:
        self._inner = client
        self._repo = repo
        self._seen = seen
        self._written = written

    def _record(self, name: str, kwargs: Mapping[str, Any]) -> None:
        for key in _written_keys(name, kwargs):
            got = self._inner.get_item(
                TableName=kwargs.get("TableName", TABLE),
                Key={k: key[k] for k in (adapter.PARTITION_KEY, adapter.SORT_KEY)},
                ConsistentRead=True,
            )
            item = got.get("Item", {})
            pk, sk = (key[k]["S"] for k in (adapter.PARTITION_KEY, adapter.SORT_KEY))
            self._written |= {(pk, sk, a, next(iter(v))) for a, v in item.items()}

    def __getattr__(self, name: str) -> Any:
        target = getattr(self._inner, name)
        if name not in _WRITES:
            return target

        def recorded(*args: Any, **kwargs: Any) -> Any:
            frame: FrameType | None = sys._getframe(1)
            outermost = None
            while frame is not None:
                if frame.f_locals.get("self") is self._repo and not frame.f_code.co_name.startswith(
                    "_"
                ):
                    outermost = frame.f_code.co_name
                frame = frame.f_back
            if outermost is not None:
                self._seen.add(outermost)
            result = target(*args, **kwargs)
            self._record(name, kwargs)
            return result

        return recorded


# The play.


def _ok(response: Any, *statuses: int) -> Any:
    assert response.status in statuses, (response.status, response.body)
    return response


def _truth(item_id: str) -> str:
    return SCENARIOS[item_id.split("-c", maxsplit=1)[0]].answer.value


def _wrong(item_id: str) -> str:
    return "legitimate" if _truth(item_id) == "phishing" else "phishing"


def _ids(started: Any) -> list[str]:
    return [i["scenario"]["id"] for i in started.body["round"]["items"]]


def _answer(api: Api, round_id: str, item_id: str, verdict: str, user: str = USER) -> Any:
    api.clock[0] += timedelta(seconds=15)
    return _ok(
        api.call(
            "answerRoundItem",
            user=user,
            json_body={"verdict": verdict},
            roundId=round_id,
            itemId=item_id,
        ),
        200,
    )


def _start(api: Api, round_id: str, user: str = USER, **extra: object) -> Any:
    return _ok(
        api.call(
            "startRound", user=user, json_body={"roundId": round_id, "timeZone": ZONE, **extra}
        ),
        201,
    )


def _seed_pool(repo: DynamoRepository) -> None:
    for n in (0, 1, 2):
        for scenario in SCENARIOS.values():
            copy_ = (
                scenario if n == 0 else scenario.model_copy(update={"id": f"{scenario.id}-c{n}"})
            )
            repo.add_pool_item(
                PRACTICE, copy_, pool_item(copy_, demo_template(scenario, n), PRACTICE)
            )


def _learner_a(api: Api) -> None:
    # A round with corrections: one miss, corrected wrongly then rightly, completed.
    ids = _ids(_start(api, ROUNDS[0], corrections=True))
    missed = ids[0]
    _answer(api, ROUNDS[0], missed, _wrong(missed))
    for item_id in ids[1:]:
        _answer(api, ROUNDS[0], item_id, _truth(item_id))
    for attempt, verdict in ((1, _wrong(missed)), (2, _truth(missed))):
        body = {"verdict": verdict, "attempt": attempt}
        _ok(
            api.call("answerRoundItemCorrection", json_body=body, roundId=ROUNDS[0], itemId=missed),
            200,
        )
    _ok(api.call("completeRound", roundId=ROUNDS[0], json_body={"corrections": True}), 200)
    # Its review, wrong then right; the fix-it seen.
    _ok(api.call("listReviewItems"), 200)
    for attempt, verdict in ((1, _wrong(missed)), (2, _truth(missed))):
        _ok(
            api.call(
                "answerReviewItem",
                json_body={"verdict": verdict, "attempt": attempt},
                itemId=missed,
            ),
            200,
        )
    _ok(api.call("acknowledgeFixIt", itemId=missed), 200)
    api.progression.record_analysis(USER)
    # The next day: the fix-it's check.
    api.clock[0] += timedelta(days=1)
    check = _ids(_start(api, ROUNDS[1], fixItCheck=True))
    for item_id in check:
        _answer(api, ROUNDS[1], item_id, _truth(item_id))
    _ok(api.call("completeRound", roundId=ROUNDS[1]), 200)
    # Day three: a round left to expire, settled when the next one starts; that one stays open.
    api.clock[0] += timedelta(days=1)
    third = _ids(_start(api, ROUNDS[2]))
    _answer(api, ROUNDS[2], third[0], _wrong(third[0]))
    _answer(api, ROUNDS[2], third[1], _truth(third[1]))
    api.clock[0] += timedelta(minutes=31)
    fourth = _ids(_start(api, ROUNDS[3], corrections=True))
    _answer(api, ROUNDS[3], fourth[0], _truth(fourth[0]))


def _pooled(scenario: Scenario, copy: int) -> PoolItem:
    """The pool descriptor of the demo scenario's copy (as _seed_pool stores it), under the
    template of the scenario's second copy whichever copy it is: two items of one premise."""
    copy_ = scenario if copy == 0 else scenario.model_copy(update={"id": f"{scenario.id}-c{copy}"})
    return pool_item(copy_, demo_template(scenario, 1), PRACTICE)


def _revisit_learner(repo: DynamoRepository) -> None:
    """What the release that serves spaced revisits writes, which this release writes none
    of (nothing marks an item as a revisit yet): a learner who met six premises, then three
    weeks later is served other items of them as a round of revisits, misses one and has the
    round closed. Written through the adapter from the domain's own events, as the service
    writes them, so the release before is shown every shape a revisit leaves: `revisit` on
    served items, in the closed round and in the answer log, `revisit` in a module's record
    and `newRun` in its history."""
    scenarios = list(SCENARIOS.values())[:6]
    first = [_pooled(s, 0) for s in scenarios]
    again = [_pooled(s, 1) for s in scenarios]
    state = ln.LearnerState(time_zone=ZONE)
    version = 0
    clock = NOW

    def save(pending: ln.LearnerState, *, served: Sequence[PoolItem], served_from: int) -> None:
        nonlocal state, version
        answers_from, events_from = pending.answer_log_count, pending.module_event_count
        stored, outbox = pending.drained()
        stored = stored.model_copy(update={"version": version + 1})
        record = closed[0] if closed else None
        repo.save_learner(
            REVISIT_USER,
            LearnerWrite(
                state=stored,
                expected_version=version,
                served=tuple(served),
                served_from=served_from,
                served_on=clock.date() if served else None,
                closed=record,
                closed_expires_at=(
                    record.summary.closed_at + timedelta(days=1) if record is not None else None
                ),
                answers=outbox.answers,
                answers_from=answers_from,
                events=outbox.events,
                events_from=events_from,
            ),
        )
        state, version = stored, version + 1

    # Day one: six new items, all right, the round closed (its record holds six answers).
    closed: list[Any] = []
    state, _ = ln.start(state, ln.serve(first, set(), set()), round_id=ROUNDS[5], now=clock)
    for n, item in enumerate(first):
        state, _ = ln.answer(
            state,
            round_id=ROUNDS[5],
            item_id=item.id,
            verdict=item.answer,
            now=clock + timedelta(seconds=15 * (n + 1)),
        )
    state, record = ln.close_open_round(state, clock + timedelta(minutes=5))
    closed.append(record)
    save(state, served=first, served_from=0)
    # Three weeks on: other items of those premises, as revisits; the first one missed.
    clock = NOW + timedelta(days=22)
    closed.clear()
    seen_ids = {i.id for i in first}
    seen_templates = {i.template_id for i in first}
    marks = {
        i.id: Revisit(last_seen_on=NOW.date(), days_since_seen=(clock.date() - NOW.date()).days)
        for i in again
    }
    served_from = state.served_count
    state, _ = ln.start(
        state,
        ln.serve(again, seen_ids, seen_templates, revisits=marks),
        round_id=ROUNDS[6],
        now=clock,
    )
    for n, item in enumerate(again):
        verdict = (
            item.answer
            if n
            else (Verdict.LEGITIMATE if item.answer is Verdict.PHISHING else Verdict.PHISHING)
        )
        state, _ = ln.answer(
            state,
            round_id=ROUNDS[6],
            item_id=item.id,
            verdict=verdict,
            now=clock + timedelta(seconds=15 * (n + 1)),
        )
    state, record = ln.close_open_round(state, clock + timedelta(minutes=5))
    closed.append(record)
    save(state, served=again, served_from=served_from)


def _learner_b(api: Api) -> None:
    ids = _ids(_start(api, ROUNDS[4], user=OTHER_USER))
    for item_id in ids:
        _answer(api, ROUNDS[4], item_id, _wrong(item_id), user=OTHER_USER)
    _ok(api.call("completeRound", user=OTHER_USER, roundId=ROUNDS[4]), 200)


def _team(api: Api) -> None:
    """A team from October into November: an owner, a manager and two members who join by
    a link; training assigned, one assignment ended and one link withdrawn; rounds that
    count; someone who practised in a month now over and leaves (the month's figure kept,
    their part erased), someone removed and someone renamed; a second team, deleted; and a
    third whose deletion was cut short, so its owner's visit erases what it left."""
    owner, manager, member, leaver, other = TEAM_USERS
    person = {"disclosureVersion": "2026-12-27"}
    team = {"name": "Harbour Dental", "displayName": "Rosa", "timeZone": ZONE, **person}
    _ok(api.call("createTeam", user=owner, json_body=team), 201)
    links = []
    for label in ("Front desk", None):
        wanted = {"expiresInDays": 30, "maxUses": 10} | ({"label": label} if label else {})
        links.append(_ok(api.call("createTeamInvitation", user=owner, json_body=wanted), 201).body)
    for user, name in ((manager, "Max"), (member, "Mia"), (leaver, "Lee"), (other, "Ola")):
        body = {"token": links[0]["token"], "displayName": name, **person}
        _ok(api.call("joinTeam", user=user, json_body=body), 200)
    unused = links[1]["invitation"]["id"]
    _ok(api.call("revokeTeamInvitation", user=owner, invitationId=unused), 200)
    people = {
        m["name"]: m["id"] for m in _ok(api.call("getTeamReport", user=owner), 200).body["members"]
    }
    _ok(
        api.call(
            "setTeamMemberRole",
            user=owner,
            json_body={"role": "manager"},
            memberId=people["Max"],
        ),
        200,
    )
    for rounds, repeat in ((1, "monthly"), (2, "once")):
        due = (api.clock[0].date() + timedelta(days=7)).isoformat()
        wanted_training = {"rounds": rounds, "dueOn": due, "repeat": repeat}
        made = _ok(api.call("createTeamAssignment", user=manager, json_body=wanted_training), 201)
    last = made.body["training"][-1]["assignmentId"]
    _ok(api.call("endTeamAssignment", user=manager, assignmentId=last), 200)
    for n, user in enumerate((member, leaver)):
        ids = _ids(_start(api, ROUNDS[7 + n], user=user))
        for item_id in ids:
            _answer(api, ROUNDS[7 + n], item_id, _truth(item_id), user=user)
        _ok(api.call("completeRound", user=user, roundId=ROUNDS[7 + n]), 200)
    api.clock[0] += timedelta(days=22)  # November: October's figure can be worked out
    _ok(api.call("leaveTeam", user=leaver), 200)
    _ok(api.call("removeTeamMember", user=owner, memberId=people["Ola"]), 200)
    # Used under the team's own share of the day too.
    quota = api.progression._quota
    quota.consume(member, QuotaKind.POOL)
    _ok(api.call("createTeam", user=leaver, json_body=team | {"name": "Second"}), 201)
    _ok(api.call("deleteTeam", user=leaver, json_body={"name": "Second"}), 200)
    renamed = {"displayName": "Mia Long"}
    _ok(api.call("setTeamDisplayName", user=member, json_body=renamed), 200)
    _ok(api.call("createTeam", user=leaver, json_body=team | {"name": "Third"}), 201)
    store = api.progression._teams
    assert isinstance(store, DynamoTeamStore)
    pointer = store.get_team_pointer(leaver)
    third = store.get_team(pointer.team_id) if pointer else None
    assert third is not None
    store.close_team(third, api.clock[0])
    assert _ok(api.call("getTeam", user=leaver), 200).body == {}


def _attempts(api: Api, repo: DynamoRepository) -> None:
    for n, scenario in enumerate(list(SCENARIOS.values())[:2]):
        generated = scenario.model_copy(update={"id": GENERATED[n]})
        repo.put_scenario(USER, generated, api.clock[0] + timedelta(days=90))
        body = {"verdict": scenario.answer.value if n == 0 else _wrong(scenario.id)}
        _ok(api.call("submitAttempt", scenarioId=generated.id, json_body=body), 200)


def _claims(api: Api, repo: DynamoRepository) -> None:
    now = api.clock[0]
    assert repo.claim_audio(USER, GENERATED[0], "audio-first", now, now + timedelta(seconds=30))
    later = now + timedelta(minutes=1)
    assert repo.claim_audio(
        USER, GENERATED[0], "audio-second", later, later + timedelta(seconds=30)
    )
    repo.release_audio_claim(USER, GENERATED[0], "audio-second", later)
    voice = next(s.id for s in SCENARIOS.values() if s.type is ScenarioType.VOICE)
    assert repo.claim_pool_audio(
        PRACTICE, voice, "pool-audio", later, later + timedelta(seconds=30)
    )
    repo.release_pool_audio_claim(PRACTICE, voice, "pool-audio", later)


def _reservation(token: str, template: str, expires: datetime, tier: int = 1) -> Reservation:
    return Reservation(
        template_id=template,
        verdict=Verdict.PHISHING,
        channel=ScenarioType.EMAIL,
        tier=tier,
        token=token,
        expires_at=expires,
    )


def _pool_writes(api: Api, repo: DynamoRepository) -> None:
    now = api.clock[0]
    later = now + timedelta(days=30)  # still live when the probe reads the index
    assert repo.reserve_fill(
        PRACTICE,
        _reservation("released", "tpl-released", later),
        repo.get_pool(PRACTICE).revision,
        now,
    )
    repo.release_fill(PRACTICE, "released", now)
    assert repo.reserve_fill(
        PRACTICE, _reservation("kept", "tpl-kept", later, 2), repo.get_pool(PRACTICE).revision, now
    )
    assert repo.reserve_fill(
        PRACTICE,
        _reservation("published", "tpl-published", later),
        repo.get_pool(PRACTICE).revision,
        now,
    )
    first = next(iter(SCENARIOS.values()))
    published = first.model_copy(update={"id": f"{first.id}-c7"})
    repo.add_pool_item(
        PRACTICE, published, pool_item(published, "tpl-published", PRACTICE), "published"
    )
    # Parked (the index busy), then adopted; then parked and indexed unjudged, judged by
    # the backfill, which adopts the parked one.
    parked = [s.model_copy(update={"id": f"{s.id}-c8"}) for s in list(SCENARIOS.values())[1:4]]
    publish = repo._publish
    repo._publish = lambda *_args: None  # type: ignore[method-assign]
    try:
        for scenario in parked[:2]:
            repo.add_pool_item(
                PRACTICE, scenario, pool_item(scenario, f"tpl-parked-{scenario.id}", PRACTICE)
            )
        repo.add_pool_item(
            PRACTICE,
            parked[2],
            pool_item(parked[2], f"tpl-parked-{parked[2].id}", PRACTICE).model_copy(
                update={"checked": None}
            ),
        )
    finally:
        repo._publish = publish  # type: ignore[method-assign]
    unjudged = list(SCENARIOS.values())[4].model_copy(update={"id": f"{list(SCENARIOS)[4]}-c9"})
    repo.add_pool_item(
        PRACTICE,
        unjudged,
        pool_item(unjudged, "tpl-unjudged", PRACTICE).model_copy(update={"checked": None}),
    )
    # adopt_parked adopts the judged two; the backfill judges the rest and adopts the third.
    with _only_parked(repo, judged=True):
        assert repo.adopt_parked(PRACTICE) == 2
    done = repo.revalidate_pool(PRACTICE)
    assert done.adopted == 1, done
    assert done.checked >= 2, done


@contextlib.contextmanager
def _only_parked(repo: DynamoRepository, *, judged: bool) -> Iterator[None]:
    """adopt_parked restricted to the parked descriptors already judged (or not)."""
    listed = repo._parked_listed

    def only(use: ItemUse) -> list[tuple[str, PoolItem]]:
        return [(t, i) for t, i in listed(use) if (i.checked is not None) is judged]

    repo._parked_listed = only  # type: ignore[method-assign]
    try:
        yield
    finally:
        repo._parked_listed = listed  # type: ignore[method-assign]


def _waitlist(api: Api, dynamodb: Any) -> None:
    def join(email: str, ip: str, **extra: object) -> None:
        body: dict[str, object] = {"email": email, "consentVersion": "2026-11-25", **extra}
        _ok(api.call("joinWaitlist", user=None, json_body=body, source_ip=ip), 202)

    join("first@example.com", "203.0.113.7", source="ads")
    join("first@example.com", "203.0.113.7")  # a repeat: keeps the first join
    join("third@example.com", "198.51.100.9", website="filled")  # the hidden field: nothing stored
    join("purged@example.com", "2001:db8:5::1")  # the list's fourth join: it is full
    # The interest lists: the same items in partitions of their own, the same address on both.
    interest = {"consentVersion": "2026-12-27"}
    join("first@example.com", "198.51.100.20", interest="teams", source="search", **interest)
    join("first@example.com", "198.51.100.21", interest="brand_watch", **interest)
    script = _waitlist_script()
    exported = [
        e for e in script.entries(dynamodb, TABLE, api.clock[0]) if e.email == "purged@example.com"
    ]
    result = script.purge(
        dynamodb, TABLE, [script.Exported(email=e.email, revision=e.revision) for e in exported]
    )
    assert result.deleted == 1


def _waitlist_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "phishai_waitlist_journey", SCRIPTS / "waitlist.py"
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


# The boundary step.


_BOUNDS = (
    "maxLength",
    "minLength",
    "maxItems",
    "minItems",
    "maximum",
    "minimum",
    "exclusiveMaximum",
    "exclusiveMinimum",
)


@dataclass(frozen=True)
class Limit:
    """One limit of the snapshot: the definition, the stored field, where in its value
    (the value itself, a list's items, a map's values), the keyword and its bound."""

    definition: str
    model: type[BaseModel]
    alias: str
    position: tuple[str, ...]
    keyword: str
    bound: Any
    kind: str  # the JSON type at that position
    # The bound this release's writers keep to, when narrower than the one it accepts: a
    # limit widened for reading only (reads_only); None, the accepted bound.
    writes: Any = None

    @property
    def key(self) -> str:
        """The limit without its bound, as an acknowledgement's readsOnly names it."""
        at = "".join(f"/{p}" for p in self.position)
        return f"{self.definition}/{self.alias}{at} {self.keyword}"

    @property
    def name(self) -> str:
        bound = self.bound if self.keyword != "search" else "the longest accepted"
        return f"{self.key} {bound}"


def _limits_in(
    schema: Mapping[str, Any], position: tuple[str, ...]
) -> Iterator[tuple[tuple[str, ...], str, Any, str]]:
    kind = str(schema.get("type", ""))
    for keyword in _BOUNDS:
        if keyword in schema:
            yield position, keyword, schema[keyword], kind
    for alternative in schema.get("anyOf", ()):
        yield from _limits_in(alternative, position)
    if isinstance(schema.get("items"), Mapping):
        yield from _limits_in(schema["items"], (*position, "item"))
    if isinstance(schema.get("additionalProperties"), Mapping):
        yield from _limits_in(schema["additionalProperties"], (*position, "value"))


def limits() -> list[Limit]:
    """Every numeric and length limit of the snapshot, and (keyword "search") every text,
    number or list field a custom validator of ours checks, whose limit only asking the
    model shows."""
    snapshot = stored_schema.snapshot()["definitions"]
    found: list[Limit] = []
    for model, name in sorted(stored_schema.definition_names().items(), key=lambda p: p[1]):
        definition = snapshot.get(name, {})
        checked = _checked_fields(model)
        for alias, schema in definition.get("properties", {}).items():
            for position, keyword, bound, kind in _limits_in(schema, ()):
                found.append(Limit(name, model, alias, position, keyword, bound, kind))
            if alias in checked:
                # A time is checked for its zone, not its length: not searched.
                every = (schema, *schema.get("anyOf", ()))
                kinds = {s.get("type") for s in every if "format" not in s} & {
                    "string",
                    "integer",
                    "array",
                }
                for kind in sorted(kinds):
                    found.append(Limit(name, model, alias, (), "search", None, kind))
    return found


def _checked_fields(model: type[BaseModel]) -> set[str]:
    """Stored names of the fields a custom validator of ours checks: a functional validator
    in the field's annotation, or a field validator naming it."""
    names: set[str] = set()
    for python_name, info in model.model_fields.items():
        alias = info.alias or python_name
        if any(k.startswith(f"field.{python_name}") for k in stored_schema.code(model)):
            names.add(alias)
    for decorator in model.__pydantic_decorators__.field_validators.values():
        for python_name in decorator.info.fields:
            declared = model.model_fields.get(python_name)
            if declared is not None:
                names.add(declared.alias or python_name)
    return names


# Where a model occurs in what the journey stored, and how a record of each root is written.

ROOTS: tuple[type[BaseModel], ...] = (
    TeamState,
    MemberProgress,
    TeamActivityEntry,
    ln.LearnerState,
    ln.ClosedRecord,
    AnswerEntry,
    ModuleEvent,
    Attempt,
    Reservation,
    LearnerProfile,
    Scenario,
)
_JSON_ROOTS = (
    ln.LearnerState,
    ln.ClosedRecord,
    AnswerEntry,
    ModuleEvent,
    Reservation,
    TeamState,
    MemberProgress,
    TeamActivityEntry,
)


@dataclass(frozen=True)
class Occurrence:
    root: type[BaseModel]
    document: Json  # the root's stored document
    path: tuple[str | int, ...]  # from it to the model's node


def _stored(model: BaseModel) -> Json:
    if isinstance(model, _JSON_ROOTS):
        return json.loads(persisted.storage_json(model))
    return persisted.storage_document(model, exclude_none=True)


def _nodes(
    value: object, document: Json, path: tuple[str | int, ...] = ()
) -> Iterator[tuple[type[BaseModel], tuple[str | int, ...]]]:
    if isinstance(value, BaseModel) and isinstance(document, dict):
        yield type(value), path
        for name, info in type(value).model_fields.items():
            alias = info.alias or name
            if not info.exclude and alias in document:
                yield from _nodes(getattr(value, name), document[alias], (*path, alias))
    elif isinstance(value, Mapping) and isinstance(document, dict):
        # In key order: a map's order can follow a set's, which differs between processes.
        keyed = {str(getattr(key, "value", key)): inner for key, inner in value.items()}
        for text in sorted(keyed):
            if text in document:
                yield from _nodes(keyed[text], document[text], (*path, text))
    elif isinstance(value, tuple | list) and isinstance(document, list):
        for n, (inner, part) in enumerate(zip(value, document, strict=False)):
            yield from _nodes(inner, part, (*path, n))


def occurrences(items: Sequence[Mapping[str, Any]]) -> dict[type[BaseModel], list[Occurrence]]:
    """Where each model occurs in the stored records, roots in ROOTS order."""
    found: dict[type[BaseModel], list[Occurrence]] = {}
    roots: list[BaseModel] = []
    for document in si.documents(items):
        read = si.read(document)
        roots += list(read) if isinstance(read, tuple) else [read]
    for root_type in ROOTS:
        for root in roots:
            if type(root) is not root_type:
                continue
            stored = _stored(root)
            for model, path in _nodes(root, stored):
                found.setdefault(model, []).append(Occurrence(root_type, stored, path))
    return found


def _at(document: Json, path: Sequence[str | int]) -> Json:
    for step in path:
        document = document[step]
    return document


def _value(current: Json, limit: Limit, bound: Any) -> Json:
    """`current` with the part at the limit's position set to the bound, or raise
    LookupError when this occurrence holds nothing there to set."""
    if limit.position:
        head, *rest = limit.position
        inner = Limit(
            limit.definition,
            limit.model,
            limit.alias,
            tuple(rest),
            limit.keyword,
            limit.bound,
            limit.kind,
        )
        if head == "item" and isinstance(current, list) and current:
            return [_value(current[0], inner, bound), *current[1:]]
        if head == "value" and isinstance(current, dict) and current:
            first = sorted(current)[0]
            return current | {first: _value(current[first], inner, bound)}
        raise LookupError
    if current is None and limit.kind == "string":
        current = ""  # a nullable text the journey left null: set, at the bound
    if current is None and limit.kind in {"integer", "number"}:
        return bound
    if limit.kind == "string" and isinstance(current, str):
        return _resized_text(current, int(bound))
    if limit.kind == "array" and isinstance(current, list):
        return _resized_list(current, int(bound))
    if (
        limit.kind in {"integer", "number"}
        and isinstance(current, int | float)
        and not isinstance(current, bool)
    ):
        return bound
    raise LookupError


def _resized_text(text: str, length: int) -> str:
    if len(text) >= length:
        return text[:length]
    return text + (text[-1:] or "x") * (length - len(text))


def _resized_list(values: list[Json], length: int) -> list[Json]:
    if len(values) >= length:
        return values[:length]
    if not values:
        raise LookupError
    grown = list(values)
    for n in range(len(values), length):
        grown.append(_distinct(copy.deepcopy(values[n % len(values)]), n))
    return grown


def _distinct(value: Json, n: int) -> Json:
    """A copy of a list element told apart from the original by its ids."""
    if isinstance(value, dict):
        return {
            k: (f"{v}-b{n}" if isinstance(v, str) and (k == "id" or k.endswith("Id")) else v)
            for k, v in value.items()
        }
    return value


def _bound_value(limit: Limit) -> Any:
    bound = limit.bound if limit.writes is None else limit.writes
    if limit.keyword == "exclusiveMaximum":
        return bound - 1 if limit.kind == "integer" else math.nextafter(bound, -math.inf)
    if limit.keyword == "exclusiveMinimum":
        return bound + 1 if limit.kind == "integer" else math.nextafter(bound, math.inf)
    return bound


def _validate_node(model: type[BaseModel], node: Json) -> bool:
    try:
        persisted.read_document(model, node)
    except ValidationError, ValueError, TypeError:
        return False
    return True


def _searched(limit: Limit, current: Json) -> Any:
    """The longest text or list, or the largest number, that the model accepts in this
    field, starting from the stored value; LookupError when it accepts nothing beyond."""

    def accepted(size: int) -> bool:
        return _validate_node(limit.model, {**node, limit.alias: grow(size)})

    node = dict(current["node"])
    value = node[limit.alias]
    if limit.kind == "string" and isinstance(value, str):
        start, top = len(value), CAP

        def grow(size: int) -> Json:
            return _resized_text(value, size)
    elif limit.kind == "array" and isinstance(value, list) and value:
        start, top = len(value), CAP

        def grow(size: int) -> Json:
            return _resized_list(value, size)
    elif limit.kind == "integer" and isinstance(value, int) and not isinstance(value, bool):
        start, top = value, 2**53

        def grow(size: int) -> Json:
            return size
    else:
        raise LookupError
    low, step = start, 1
    while low + step <= top and accepted(low + step):
        low, step = low + step, step * 2
    high = min(low + step, top + 1)
    while high - low > 1:
        middle = (low + high) // 2
        low, high = (middle, high) if accepted(middle) else (low, middle)
    if low == start:
        raise NothingWiderError
    return grow(low)


class NothingWiderError(LookupError):
    """The model accepts nothing longer or larger than the stored value."""


@dataclass
class _Pack:
    """One boundary record: a copy of one stored root, with the limits set in it."""

    root: type[BaseModel]
    base: int  # which stored root it copies (id of its document)
    document: Json
    holds: list[str] = field(default_factory=list)
    spots: set[tuple[Any, ...]] = field(default_factory=set)  # what it has set, once each


def _validated(root: type[BaseModel], document: Json) -> BaseModel:
    if root in _JSON_ROOTS:
        return persisted.read_json(root, json.dumps(document))
    return persisted.read_document(root, document)


def _set(document: Json, occurrence: Occurrence, limit: Limit, bound: Any) -> Json:
    changed = copy.deepcopy(document)
    node = _at(changed, occurrence.path)
    node[limit.alias] = (
        bound if limit.keyword == "search" else _value(node[limit.alias], limit, bound)
    )
    return changed


def _accepted(root: type[BaseModel], document: Json) -> str | None:
    """None when this release's models accept the record, else why not."""
    try:
        _validated(root, document)
    except (ValidationError, ValueError, TypeError) as error:
        return si._error(error)
    return None


@dataclass
class Boundary:
    """What the boundary step wrote: each limit by name, and where (or why not)."""

    written: dict[str, str] = field(default_factory=dict)
    refused: dict[str, str] = field(default_factory=dict)


_NOTHING_WIDER = "nothing wider than the stored value is accepted"


def _variant(occurrence: Occurrence, limit: Limit) -> tuple[Json, Any] | str:
    """The occurrence's root with the limit at its bound, and the bound; or why not."""
    node = _at(occurrence.document, occurrence.path)
    try:
        if limit.keyword == "search":
            bound = _searched(limit, {"node": node})
        else:
            bound = _bound_value(limit)
        alone = _set(occurrence.document, occurrence, limit, bound)
    except NothingWiderError:
        return _NOTHING_WIDER
    except LookupError:
        return "the journey stores no value there to set"
    if (refused := _accepted(occurrence.root, alone)) is None:
        return alone, bound
    # The node's other fields may forbid the bound (a streak's counts and its last day
    # agree): the bound in a node otherwise at the model's defaults.
    fresh = _from_defaults(occurrence, limit, bound)
    if fresh is not None and _accepted(occurrence.root, fresh) is None:
        return fresh, bound
    return refused


def _pack(
    packs: list[_Pack], occurrence: Occurrence, limit: Limit, alone: Json, bound: Any
) -> None:
    """Into the first copy of the same stored root that accepts it beside what it holds
    (never two limits on one field), else a copy of its own."""
    base = id(occurrence.document)
    spot = (*occurrence.path, limit.alias)
    for pack in packs:
        if pack.base != base or spot in pack.spots:
            continue
        try:
            together = _set(pack.document, occurrence, limit, bound)
        except LookupError:
            continue
        if _accepted(pack.root, together) is None:
            pack.document = together
            pack.holds.append(limit.name)
            pack.spots.add(spot)
            return
    packs.append(_Pack(occurrence.root, base, alone, [limit.name], {spot}))


def boundary_records(items: Sequence[Mapping[str, Any]]) -> tuple[list[_Pack], Boundary]:
    """The boundary records to write: each limit applied where its model occurs (the first
    occurrence, roots in ROOTS order, holding something there to set that this release
    accepts at the bound), packed into as few copies of each stored root as this
    release's models accept together."""
    where = occurrences(items)
    packs: list[_Pack] = []
    report = Boundary()
    narrowed = reads_only()
    for accepted in limits():
        # A limit this release reads wider than it writes is written at the bound it
        # writes (the release before's): its boundary witnesses are what it can emit.
        limit = (
            accepted
            if accepted.key not in narrowed
            else replace(accepted, writes=narrowed[accepted.key])
        )
        if limit.name in UNREPRESENTABLE:
            report.refused[limit.name] = UNREPRESENTABLE[limit.name]
            continue
        why = "the journey stores no value there to set"
        for occurrence in where.get(limit.model, []):
            if limit.alias not in _at(occurrence.document, occurrence.path):
                continue
            found = _variant(occurrence, limit)
            if isinstance(found, str):
                why = found if found != "the journey stores no value there to set" else why
                continue
            _pack(packs, occurrence, limit, *found)
            break
        else:
            if why == _NOTHING_WIDER:
                report.written[limit.name] = why
            else:
                report.refused[limit.name] = why
    return packs, report


def _from_defaults(occurrence: Occurrence, limit: Limit, bound: Any) -> Json | None:
    try:
        defaults = json.loads(persisted.storage_json(limit.model()))
    except ValidationError, TypeError:
        return None  # the model has required fields: no defaults to start from
    changed = copy.deepcopy(occurrence.document)
    if not occurrence.path:
        return None
    *parent, last = occurrence.path
    _at(changed, parent)[last] = defaults
    try:
        return _set(changed, occurrence, limit, bound)
    except LookupError:
        return None


def _boundary_team(
    team_id: str, model: TeamState | TeamActivityEntry, expires: datetime
) -> TeamWrite:
    entry = TeamActivityEntry(kind=TeamActivityKind.TEAM_CREATED, at=NOW, actor=team_id)
    state = TeamState(
        id=team_id, version=1, name=team_id, time_zone=ZONE, created_at=NOW, members=()
    )
    if isinstance(model, TeamState):
        state = model
    else:
        entry = model
    first = {"id": team_id, "version": 1, "activity_count": 1}
    return TeamWrite(
        state=state.model_copy(update=first),
        expected_version=0,
        entry=entry,
        entry_expires_at=expires,
    )


def _write_team_boundary(
    repo: DynamoRepository,
    teams: DynamoTeamStore,
    key: str,
    model: TeamState | TeamActivityEntry | MemberProgress,
    expires: datetime,
) -> None:
    """A new team of its own at the bound, or one whose first log entry is; or a member's
    part, credited with a round."""
    if not isinstance(model, MemberProgress):
        teams.save_team(_boundary_team(key, model, expires))
        return
    credit = TeamCredit(
        team_id=key,
        member_id=key,
        progress=model.model_copy(update={"version": 1}),
        expected_version=0,
        expires_at=expires,
    )
    blank = ln.LearnerState(version=1)
    repo.save_learner(key, LearnerWrite(state=blank, expected_version=0, credit=credit))


def write_boundary(
    repo: DynamoRepository,
    teams: DynamoTeamStore,
    packs: Sequence[_Pack],
    now: datetime,
    report: Boundary,
) -> None:
    """Each boundary record written through the adapter's own write path for its root,
    under its own keys (learners boundary-*, the assessment pool's index)."""
    expires = now + timedelta(days=365)
    attempts = 0
    for n, pack in enumerate(packs):
        model = _validated(pack.root, pack.document)
        user = f"boundary-{n:03d}"
        match model:
            case ln.LearnerState():
                repo.save_learner(
                    user,
                    LearnerWrite(
                        state=model,
                        expected_version=0,
                        answers_from=model.answer_log_count,
                        events_from=model.module_event_count,
                    ),
                )
            case ln.ClosedRecord():
                write = LearnerWrite(
                    state=ln.LearnerState(version=1),
                    expected_version=0,
                    closed=model,
                    closed_expires_at=expires,
                )
                repo.save_learner(user, write)
            case AnswerEntry():
                repo.save_learner(
                    user,
                    LearnerWrite(
                        state=ln.LearnerState(version=1, answer_log_count=1),
                        expected_version=0,
                        answers=(model,),
                    ),
                )
            case ModuleEvent():
                repo.save_learner(
                    user,
                    LearnerWrite(
                        state=ln.LearnerState(version=1, module_event_count=1),
                        expected_version=0,
                        events=(model,),
                    ),
                )
            case Attempt():
                attempts += 1
                repo.save_attempt(user, model, LearnerProfile(version=1), expected_version=0)
            case LearnerProfile():
                probe = Attempt(
                    scenario_id=user,
                    type=ScenarioType.EMAIL,
                    verdict=Verdict.PHISHING,
                    correct=True,
                    attempted_at=now,
                )
                repo.save_attempt(
                    user, probe, model.model_copy(update={"version": 1}), expected_version=0
                )
            case Scenario():
                repo.put_scenario(user, model, expires)
            case TeamState() | TeamActivityEntry() | MemberProgress():
                _write_team_boundary(repo, teams, user, model, expires)
            case Reservation():
                live = (
                    model.model_copy(update={"expires_at": expires})
                    if model.expires_at <= now
                    else model
                )
                assert repo.reserve_fill(
                    BOUNDARY_POOL, live, repo.get_pool(BOUNDARY_POOL).revision, now
                ), pack.holds
            case _:
                raise AssertionError(f"no boundary writer for {pack.root.__name__}")
        for name in pack.holds:
            report.written[name] = f"{pack.root.__name__} {user}"


# The journey.


@dataclass(frozen=True)
class Journey:
    fixture: dict[str, Json]
    writes: frozenset[str]  # the adapter's public write methods the journey ran
    boundary: Boundary
    written: frozenset[Written]  # every attribute a write of the adapter's left on an item


def scan(dynamodb: Any) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    kwargs: dict[str, Any] = {"TableName": TABLE}
    while True:
        page = dynamodb.scan(**kwargs)
        items += page["Items"]
        if "LastEvaluatedKey" not in page:
            return sorted(items, key=si.key_of)
        kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]


def journey(dynamodb: Any) -> Journey:
    """Play the journey on an empty moto table; the fixture is what it stored."""
    api = build_api(dynamodb)
    repo = api.progression._store
    assert isinstance(repo, DynamoRepository)
    seen: set[str] = set()
    written: set[Written] = set()
    repo._client = _Recording(dynamodb, repo, seen, written)  # type: ignore[assignment]
    api.clock[0] = NOW
    # Team mode's part, before the rest and by other accounts, so it changes nothing of it.
    team_api = build_api(dynamodb, team_mode=True)
    team_api.clock[0] = NOW - timedelta(days=40)
    team_repo, team_store = team_api.progression._store, team_api.progression._teams
    assert isinstance(team_repo, DynamoRepository)
    assert isinstance(team_store, DynamoTeamStore)
    team_repo._client = _Recording(dynamodb, team_repo, seen, written)  # type: ignore[assignment]
    team_store._client = _Recording(dynamodb, team_store, seen, written)  # type: ignore[assignment]
    with si.fixed_revisions():
        _seed_pool(repo)
        _learner_a(api)
        _learner_b(api)
        _revisit_learner(repo)
        _attempts(api, repo)
        _claims(api, repo)
        _pool_writes(api, repo)
        _waitlist(api, dynamodb)
        _team(team_api)
        packs, report = boundary_records(scan(dynamodb))
        write_boundary(repo, team_store, packs, api.clock[0], report)
    fixture: dict[str, Json] = {
        "description": DESCRIPTION,
        "expect": si.EXPECT,
        "now": api.clock[0].astimezone(UTC).isoformat(),
        "viewers": [USER, OTHER_USER, REVISIT_USER],
        "layout": si.layout_description(),
        "items": [si.encode_item(i) for i in scan(dynamodb)],
    }
    # What this release's read paths return from those items, and what its conditional
    # writes do to them: the rollback target must make exactly the same of them.
    fixture["expected"] = si.observe(fixture)
    return Journey(fixture, frozenset(seen), report, frozenset(written))


def main(argv: Sequence[str]) -> int:
    """python -I -m tests.stored_items_journey OUT: play the journey on its own moto and
    write the fixture to OUT (the reproductions run it from a changed copy of the source)."""
    for name in ("AWS_PROFILE", "AWS_SESSION_TOKEN"):
        os.environ.pop(name, None)
    os.environ |= {
        "AWS_ACCESS_KEY_ID": "testing",
        "AWS_SECRET_ACCESS_KEY": "testing",
        "AWS_DEFAULT_REGION": REGION,
        "AWS_CONFIG_FILE": os.devnull,
        "AWS_SHARED_CREDENTIALS_FILE": os.devnull,
    }
    with mock_aws():
        client = boto3.client("dynamodb", region_name=REGION)
        si.create_table(client, TABLE)
        played = journey(client)
    Path(argv[0]).write_text(json.dumps(played.fixture, indent=1, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
