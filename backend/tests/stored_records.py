"""Which models the table stores, sample records that hold every one of them, and unknown
fields put at every depth of a stored document: shared by the stored-record tests
(tests/unit/test_stored_records.py, tests/adapters/test_stored_round_trip.py)."""

import random
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum
from typing import Any

from pydantic import BaseModel

from phishai.domain import b2b, persisted
from phishai.domain.grading import Attempt
from phishai.domain.models import IndicatorCategory, ScenarioType, Verdict
from phishai.domain.persisted import read_document, storage_document
from phishai.domain.progression import learner as ln
from phishai.domain.progression import modules as md
from phishai.domain.progression.items import PoolItem, Revisit
from phishai.domain.progression.pool import Reservation
from phishai.domain.stored import StoredModel
from tests.unit.progression.factories import LEGITIMATE, PHISHING, T0, item, other
from tests.unit.test_content_rules import closure

type Json = Any


def persisted_roots() -> frozenset[type[BaseModel]]:
    """The roots the table stores: phishai.domain.persisted's registry, which the
    adapter's every read and write checks."""
    return frozenset(persisted.roots())


def persisted_models() -> frozenset[type[BaseModel]]:
    """The persisted roots and every model nested in a field they store."""
    return persisted.persisted_models()


def pin_closure_models() -> frozenset[type[BaseModel]]:
    """The persisted models defined inside the content-rules fingerprint closure
    (phishai.domain.content_rules): changing them moves CONTENT_RULES, which leaves the
    practice pool unverified until the owner's backfill, so they stay strict until the
    release that moves the pin anyway (docs/architecture.md, Stored records)."""
    modules = set(closure())
    return frozenset(m for m in persisted_models() if m.__module__ in modules)


def tolerant_models() -> frozenset[type[BaseModel]]:
    return persisted_models() - persisted.strict_models()


# Sample records


def _round_items(prefix: str) -> list[PoolItem]:
    return [
        item(
            f"{prefix}{n}",
            answer=LEGITIMATE if n < 4 else PHISHING,
            channel=list(ScenarioType)[n % 3],
            tier=1 + n % 3,
            categories=() if n < 4 else (IndicatorCategory.LOOKALIKE_DOMAIN,),
        )
        for n in range(8)
    ]


@dataclass(frozen=True)
class Step:
    """One event of a learner's play: its name and the transition it applies."""

    name: str
    apply: Callable[[ln.LearnerState], ln.LearnerState]


def _play(prefix: str, wrong: frozenset[str], count: int, start: datetime) -> list[Step]:
    steps: list[Step] = []
    for n, i in enumerate(_round_items(prefix)[:count]):
        at = start + timedelta(seconds=20 * (n + 1))
        verdict = other(i.answer) if i.id in wrong else i.answer

        def apply(
            state: ln.LearnerState, i: PoolItem = i, at: datetime = at, verdict: Verdict = verdict
        ) -> ln.LearnerState:
            assert state.open_round is not None
            return ln.answer(
                state, round_id=state.open_round.round.id, item_id=i.id, verdict=verdict, now=at
            )[0]

        steps.append(Step(f"answer {i.id}", apply))
    return steps


DAY_2 = T0 + timedelta(days=1, hours=2)
DAY_3 = T0 + timedelta(days=2, hours=2)


def _check(state: ln.LearnerState) -> ln.LearnerState:
    """The first fix-it's check: a similar item and a contrast."""
    fix_it = state.fix_its[0]
    similar = item("c-sim", answer=fix_it.kind, channel=fix_it.module)
    contrast = item("c-con", answer=other(fix_it.kind), channel=fix_it.module)
    check = ln.FixItCheckOf(fix_it_id=fix_it.id, similar_id=similar.id, contrast_id=contrast.id)
    served = ln.serve([contrast, similar], set(), set())
    return ln.start(state, served, round_id="round-2", now=DAY_2, check=check)[0]


DAY_REVISIT = T0 + timedelta(days=24)


def _revisit_round(state: ln.LearnerState) -> ln.LearnerState:
    """Three weeks on: another item of each premise the first round met, as a revisit."""
    items = [
        i.model_copy(update={"id": f"{i.id}-again", "organization": "elsewhere"})
        for i in _round_items("a")
    ]
    marks = {i.id: Revisit(last_seen_on=T0.date(), days_since_seen=24) for i in items}
    served = ln.serve(items, set(), {i.template_id for i in _round_items("a")}, revisits=marks)
    return ln.start(state, served, round_id="round-4", now=DAY_REVISIT)[0]


def _answer_all(at: datetime) -> Callable[[ln.LearnerState], ln.LearnerState]:
    def apply(state: ln.LearnerState) -> ln.LearnerState:
        assert state.open_round is not None
        for n, served in enumerate(state.open_round.round.items):
            state = ln.answer(
                state,
                round_id=state.open_round.round.id,
                item_id=served.item.id,
                verdict=served.item.answer,
                now=at + timedelta(seconds=20 * (n + 1)),
            )[0]
        return state

    return apply


def learner_steps() -> list[Step]:
    """A learner's play through every kind of event that rewrites the progression item:
    the zone, a round with corrections (wrong and right ones), closing, reviews, an
    analysis, a fix-it seen and checked the next day, and a round left to expire and
    settled."""
    first = _round_items("a")
    at = T0 + timedelta(minutes=10)
    return [
        Step("time zone", lambda s: ln.with_time_zone(s, "America/New_York", T0)),
        Step(
            "start",
            lambda s: ln.start(
                s, ln.serve(first, set(), set()), round_id="round-1", now=T0, corrections=True
            )[0],
        ),
        *_play("a", frozenset({"a4", "a6"}), 8, T0),
        Step(
            "correct wrongly",
            lambda s: ln.correct(
                s,
                round_id="round-1",
                item_id="a4",
                verdict=other(first[4].answer),
                attempt=1,
                now=at,
            )[0],
        ),
        Step(
            "correct",
            lambda s: ln.correct(
                s,
                round_id="round-1",
                item_id="a4",
                verdict=first[4].answer,
                attempt=2,
                now=at + timedelta(seconds=5),
            )[0],
        ),
        Step(
            "correct the other",
            lambda s: ln.correct(
                s,
                round_id="round-1",
                item_id="a6",
                verdict=first[6].answer,
                attempt=1,
                now=at + timedelta(seconds=9),
            )[0],
        ),
        Step("close", lambda s: ln.close_open_round(s, at + timedelta(seconds=30))[0]),
        Step(
            "review wrongly",
            lambda s: ln.review(s, first[4], other(first[4].answer), at + timedelta(hours=1), 1)[0],
        ),
        Step(
            "review",
            lambda s: ln.review(
                s, first[4], first[4].answer, at + timedelta(hours=1, seconds=9), 2
            )[0],
        ),
        Step("analysis", lambda s: ln.record_analysis(s, at + timedelta(hours=2))[0]),
        Step(
            "see a fix-it",
            lambda s: ln.acknowledge_fix_it(s, s.fix_its[0].id, at + timedelta(hours=2))[0],
        ),
        Step("start its check the next day", _check),
        Step("answer the check", _answer_all(DAY_2)),
        Step(
            "close the check",
            lambda s: ln.close_open_round(s, DAY_2 + timedelta(minutes=2))[0],
        ),
        Step(
            "start a round on day three",
            lambda s: ln.start(
                s,
                ln.serve(_round_items("b"), {i.id for i in first}, set()),
                round_id="round-3",
                now=DAY_3,
                corrections=True,
            )[0],
        ),
        *_play("b", frozenset({"b5"}), 6, DAY_3),
        Step("settle the expired round", lambda s: ln.settle(s, DAY_3 + timedelta(days=1))[0]),
        Step("start a round of spaced revisits", _revisit_round),
        Step("answer the revisits", _answer_all(DAY_REVISIT)),
        Step(
            "close the revisits",
            lambda s: ln.close_open_round(s, DAY_REVISIT + timedelta(minutes=5))[0],
        ),
    ]


def sample_records() -> list[BaseModel]:
    """Stored records that, between them, hold every tolerant persisted model: the learner
    after each step of learner_steps, the rounds it closed, its log entries, a pool
    descriptor, a fill reservation and an attempt."""
    records: list[BaseModel] = []
    state = ln.LearnerState()
    for step in learner_steps():
        before = state
        state = step.apply(state)
        if before.open_round is not None and state.open_round is None:
            closed = ln.close_open_round(before, before.open_round.round.expires_at)[1]
            assert closed is not None
            records.append(closed)
        state, outbox = state.drained()
        records += [*outbox.answers, *outbox.events, state]
    records += [
        item("pool-1", categories=(IndicatorCategory.CODE_REQUEST,)),
        Reservation(
            template_id="tpl-x",
            verdict=Verdict.PHISHING,
            channel=ScenarioType.WEB,
            tier=2,
            token="tok",
            expires_at=T0,
        ),
        Attempt(
            scenario_id="s-1",
            type=ScenarioType.EMAIL,
            verdict=Verdict.PHISHING,
            correct=True,
            attempted_at=T0,
        ),
        b2b.OrganizationRecord(
            id="org-sample-1",
            name="Acme Security Team",
            plan=b2b.PlanTier.BUSINESS,
            seat_limit=b2b.PLAN_SEAT_LIMITS[b2b.PlanTier.BUSINESS],
            owner_id="owner-1",
            created_at=T0,
            updated_at=T0,
            version=1,
            members={
                "owner-1": b2b.OrgMember(
                    user_id="owner-1",
                    display_label="Owner 1",
                    role=b2b.OrgRole.OWNER,
                    joined_at=T0,
                )
            },
            billing=b2b.OrgBilling(
                stripe_customer_id="cus_sample",
                stripe_subscription_id="sub_sample",
                subscription_status=b2b.SubscriptionStatus.ACTIVE,
            ),
            brand_watch=b2b.BrandWatchState(
                domains=("acme.example",),
                alerts=(
                    b2b.BrandWatchAlertRecord(
                        id="alert-1",
                        monitored_domain="acme.example",
                        candidate_domain="acme-login.example",
                        reason="Combines acme with extra words on another domain.",
                        match_kind=b2b.LookalikeMatchKind.COMBO,
                        detected_at=T0,
                    ),
                ),
                last_scan_at=T0,
            ),
        ),
        b2b.UserB2BRecord(org_ids=("org-sample-1",), certificate_ids=("cert-1",), version=1),
        b2b.OrgInviteRecord(
            code_hash=b2b.hash_invite_code("sample-invite-code-123456"),
            org_id="org-sample-1",
            created_by="owner-1",
            created_at=T0,
            expires_at=T0 + timedelta(days=7),
        ),
        b2b.CertificateRecord(
            id="cert-1",
            user_id="owner-1",
            recipient_label="Example Learner",
            issued_at=T0,
            expires_at=T0 + timedelta(days=365),
            modules=(
                b2b.CertificateModuleScore(
                    module=ScenarioType.EMAIL,
                    name="Email",
                    score=90,
                    status=md.ModuleStatus.PROFICIENT,
                ),
            ),
        ),
        b2b.BillingEventRecord(
            id="evt_sample_1",
            event_type="checkout.session.completed",
            org_id="org-sample-1",
            received_at=T0,
        ),
    ]
    return records


# Unknown fields


def _key(key: object) -> str:
    return key.value if isinstance(key, Enum) else str(key)


def model_nodes(value: object, document: Json) -> Iterator[tuple[BaseModel, dict[str, Json]]]:
    """Each model inside `value` with the part of its stored `document` that holds it."""
    if isinstance(value, BaseModel):
        assert isinstance(document, dict)
        yield value, document
        for name, field in type(value).model_fields.items():
            alias = field.alias or name
            if not field.exclude and alias in document:
                yield from model_nodes(getattr(value, name), document[alias])
    elif isinstance(value, Mapping):
        for key, inner in value.items():
            yield from model_nodes(inner, document[_key(key)])
    elif isinstance(value, tuple | list):
        for inner, part in zip(value, document, strict=True):
            yield from model_nodes(inner, part)


_SCALARS: tuple[Json, ...] = (
    "",
    "x",
    "held",
    "ünïcödé ✓",
    "a" * 40,
    0,
    -1,
    7,
    2**53,
    True,
    False,
    None,
    0.25,
    -3.5,
    1041.4057359610226,
    # The extremes of what a release stores in any document: an integer past 64 bits, the
    # smallest double in DynamoDB's number range (from 1E-130), which a document stored as
    # a map must keep to, and the largest double with a fraction (persisted: JSON values,
    # numbers as ints and doubles; a larger double is a whole number, and a whole number in
    # a map comes back as an int).
    2**64 + 1,
    1e-130,
    2**52 - 0.5,
)


def unknown_value(rng: random.Random, depth: int = 0) -> Json:
    """A JSON value a newer release might store: a scalar of every JSON type, or nested
    lists and objects of them."""
    kind = rng.choice(("scalar", "scalar", "list", "dict") if depth < 3 else ("scalar",))
    if kind == "scalar":
        return rng.choice(_SCALARS)
    if kind == "list":
        return [unknown_value(rng, depth + 1) for _ in range(rng.randint(0, 3))]
    return {f"k{n}": unknown_value(rng, depth + 1) for n in range(rng.randint(0, 3))}


def with_unknown_fields(
    model: BaseModel, rng: random.Random, *, prefix: str = "future"
) -> tuple[dict[str, Json], dict[str, Json]]:
    """The model's stored document, and the same document with unknown fields added to
    every model object in it, at every depth, as a newer release would store it."""
    stored = storage_document(model)
    future = storage_document(model)
    for n, (_, node) in enumerate(model_nodes(model, future)):
        for m in range(rng.randint(1, 2)):
            node[f"{prefix}{n}x{m}"] = unknown_value(rng)
    return stored, future


def marked(model: BaseModel) -> dict[str, Json]:
    """The model's stored document with a unique mark (`futureMark`) on every model object,
    to follow which objects keep their unknown fields through a transition."""
    document = storage_document(model)
    for n, (_, node) in enumerate(model_nodes(model, document)):
        node["futureMark"] = f"mark-{n}"
    return document


def is_stored_model(model: type[BaseModel]) -> bool:
    return issubclass(model, StoredModel)


def from_storage[M: BaseModel](model: M, document: dict[str, Json]) -> M:
    """`document` read as the table's reader reads it: the model's type, from storage."""
    return read_document(type(model), document)


def with_python_names(model: BaseModel) -> dict[str, Json]:
    """The model's stored document with, on every model object, an unknown field under
    the Python name of each declared field whose stored name differs (`harder_correct`
    beside `harderCorrect`): a newer release's field that a reader matching by Python name
    would take for the known one, or overwrite it with."""
    document = storage_document(model)
    for n, (node_model, node) in enumerate(model_nodes(model, document)):
        for name, f in type(node_model).model_fields.items():
            if f.alias and f.alias != name and not f.exclude:
                node[name] = {"newer": f"{name}-{n}"}
    return document
