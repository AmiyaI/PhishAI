"""The progression store on moto: learner state, served sets, closed rounds and the pool."""

import json
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from botocore.exceptions import ClientError
from botocore.stub import Stubber
from mypy_boto3_dynamodb import DynamoDBClient

from phishai.adapters.dynamodb import (
    LOG_PAGE,
    POOL_PAGE,
    POOL_PARKED_SK,
    POOL_WRITE_RETRIES,
    SERVED_PAGE,
    TTL_ATTRIBUTE,
    DynamoRepository,
    PoolRevalidation,
    _key,
    pool_item_sort_key,
    pool_page_sort_key,
    pool_pk,
    pool_template_sort_key,
    round_sort_key,
)
from phishai.domain.content_rules import CONTENT_RULES
from phishai.domain.demo import load_demo_pool
from phishai.domain.errors import ServiceBusyError
from phishai.domain.generation import check_stored_scenario
from phishai.domain.models import IndicatorCategory, Scenario, ScenarioType, Verdict
from phishai.domain.pretext_model import Ask, premise_fingerprint
from phishai.domain.progression import learner as ln
from phishai.domain.progression.items import ItemUse, PoolItem
from phishai.domain.progression.modules import ModuleStatus
from phishai.domain.progression.pool import Reservation, pool_item, unavailable_templates
from phishai.domain.progression.records import (
    AnswerEntry,
    AnswerPhase,
    ModuleEvent,
    ModuleEventKind,
    Outbox,
)
from phishai.domain.progression.seeded import SEEDED_PREMISES, UNKNOWN_PREMISE
from phishai.domain.progression.standing import ItemState, item_state, servable, template_id
from phishai.domain.review import REVIEW_RUBRIC
from phishai.ports import (
    LearnerWrite,
    PoolAddOutcome,
    PoolEntry,
    PoolSnapshot,
    ProfileVersionConflictError,
    ProgressionLogOutOfStepError,
)
from tests.adapters.test_dynamodb import _canceled
from tests.conftest import TABLE
from tests.plans import pretext
from tests.pool_templates import demo_template
from tests.reviews import with_review
from tests.unit.test_stored_content import YOUTUBE_CODE, stored

USER = "8d1f6a2e-0000-4000-8000-000000000001"
OTHER = "8d1f6a2e-0000-4000-8000-000000000002"
NOW = datetime(2026, 11, 23, 12, 0, tzinfo=UTC)
SCENARIOS = [with_review(s) for s in load_demo_pool()]
PRACTICE = ItemUse.PRACTICE
FILL = timedelta(minutes=2)


@pytest.fixture
def repo(dynamodb: DynamoDBClient) -> DynamoRepository:
    return DynamoRepository(dynamodb, TABLE, sleep=lambda _: None)


def _descriptor(n: int, *, template: str | None = None) -> PoolItem:
    return PoolItem(
        id=f"item-{n:06d}",
        template_id=template or f"tpl-{n:06d}",
        channel=ScenarioType.EMAIL,
        answer=Verdict.PHISHING,
        tier=1,
    )


def _saved_round(repo: DynamoRepository) -> tuple[ln.LearnerState, ln.ClosedRecord]:
    items = [_descriptor(n) for n in range(8)]
    state, _ = ln.start(
        ln.LearnerState(), ln.serve(items, set(), set()), round_id="round-1", now=NOW
    )
    state = state.model_copy(update={"version": 1})
    repo.save_learner(
        USER,
        LearnerWrite(state=state, expected_version=0, served=tuple(items), served_on=NOW.date()),
    )
    closed_state, record = ln.close_open_round(state, NOW + timedelta(minutes=1))
    assert record is not None
    # The state and the round record only: what closing logged is tested with the logs.
    return closed_state.model_copy(update={"version": 2, "outbox": Outbox()}), record


def test_a_missing_learner_is_a_new_learner(repo: DynamoRepository) -> None:
    assert repo.get_learner(USER) == ln.LearnerState()
    assert repo.get_served(USER, 0).ids == frozenset()


def test_state_round_trips_with_float_ratings_and_is_per_user(repo: DynamoRepository) -> None:
    state, record = _saved_round(repo)
    repo.save_learner(
        USER,
        LearnerWrite(
            state=state,
            expected_version=1,
            closed=record,
            closed_expires_at=NOW + timedelta(days=30),
        ),
    )
    assert repo.get_learner(USER) == state
    assert repo.get_learner(OTHER) == ln.LearnerState()
    assert repo.get_closed_round(USER, "round-1") == record
    assert repo.get_closed_round(OTHER, "round-1") is None
    assert repo.get_served(USER, 8).ids == {f"item-{n:06d}" for n in range(8)}
    assert repo.get_served(OTHER, 8).ids == frozenset()


def test_closed_rounds_carry_their_expiry(repo: DynamoRepository, dynamodb: DynamoDBClient) -> None:
    state, record = _saved_round(repo)
    expires = NOW + timedelta(days=30)
    repo.save_learner(
        USER,
        LearnerWrite(state=state, expected_version=1, closed=record, closed_expires_at=expires),
    )
    stored = dynamodb.get_item(
        TableName=TABLE, Key={"pk": {"S": f"USER#{USER}"}, "sk": {"S": round_sort_key("round-1")}}
    )["Item"]
    assert int(stored[TTL_ATTRIBUTE]["N"]) == int(expires.timestamp())
    with pytest.raises(ValueError, match="expiry"):
        repo.save_learner(USER, LearnerWrite(state=state, expected_version=1, closed=record))


def test_a_stale_version_writes_nothing(repo: DynamoRepository) -> None:
    state, record = _saved_round(repo)
    with pytest.raises(ProfileVersionConflictError):
        repo.save_learner(USER, LearnerWrite(state=state, expected_version=0))
    with pytest.raises(ProfileVersionConflictError):
        repo.save_learner(
            USER,
            LearnerWrite(state=state, expected_version=5, closed=record, closed_expires_at=NOW),
        )
    assert repo.get_closed_round(USER, "round-1") is None
    assert repo.get_learner(USER).version == 1


def test_a_closed_round_is_stored_once(repo: DynamoRepository) -> None:
    state, record = _saved_round(repo)
    write = LearnerWrite(
        state=state, expected_version=1, closed=record, closed_expires_at=NOW + timedelta(days=1)
    )
    repo.save_learner(USER, write)
    again = LearnerWrite(
        state=state.model_copy(update={"version": 3}),
        expected_version=2,
        closed=record,
        closed_expires_at=NOW + timedelta(days=1),
    )
    with pytest.raises(ProfileVersionConflictError):
        repo.save_learner(USER, again)
    assert repo.get_learner(USER).version == 2


def test_served_sets_span_pages_and_keep_each_id_once(repo: DynamoRepository) -> None:
    first = tuple(_descriptor(n, template="tpl-shared" if n % 2 else None) for n in range(5))
    start = SERVED_PAGE - 2  # the round straddles two pages
    state = ln.LearnerState(version=1, served_count=start + 5)
    repo.save_learner(
        USER,
        LearnerWrite(
            state=state,
            expected_version=0,
            served=first,
            served_from=start,
            served_on=NOW.date(),
        ),
    )
    served = repo.get_served(USER, start + 5)
    assert served.ids == {i.id for i in first}
    assert "tpl-shared" in served.templates
    # Re-adding the same ids (an idempotent retry of the set update) changes nothing.
    repo.save_learner(
        USER,
        LearnerWrite(
            state=state.model_copy(update={"version": 2}),
            expected_version=1,
            served=first,
            served_from=start,
            served_on=NOW.date(),
        ),
    )
    assert repo.get_served(USER, start + 5) == served


def test_served_pages_record_the_day_each_template_was_served(
    repo: DynamoRepository, dynamodb: DynamoDBClient
) -> None:
    """Kept for spaced revisits (not built yet): <template>@<UTC date> per serving."""
    first = (_descriptor(1), _descriptor(2))
    state = ln.LearnerState(version=1, served_count=2)
    repo.save_learner(
        USER,
        LearnerWrite(state=state, expected_version=0, served=first, served_on=NOW.date()),
    )
    page = dynamodb.get_item(
        TableName=TABLE, Key=_key(f"USER#{USER}", "SERVED#0"), ConsistentRead=True
    )["Item"]
    assert set(page["templateDays"]["SS"]) == {"tpl-000001@2026-11-23", "tpl-000002@2026-11-23"}
    with pytest.raises(ValueError, match="day"):
        LearnerWrite(state=state, expected_version=1, served=first)


@pytest.mark.parametrize(
    "reason", ["TransactionConflict", "ThrottlingError", "ConditionalCheckFailed"]
)
def test_contention_on_any_item_is_a_retryable_conflict(
    dynamodb: DynamoDBClient, reason: str
) -> None:
    repo = DynamoRepository(dynamodb, TABLE, sleep=lambda _: None)
    with Stubber(dynamodb) as stub:
        stub.add_client_error("transact_write_items", **_canceled("None", reason))
        with pytest.raises(ProfileVersionConflictError):
            repo.save_learner(
                USER,
                LearnerWrite(
                    state=ln.LearnerState(version=1),
                    expected_version=0,
                    served=(_descriptor(1),),
                    served_on=NOW.date(),
                ),
            )


def test_other_cancellations_propagate(dynamodb: DynamoDBClient) -> None:
    repo = DynamoRepository(dynamodb, TABLE, sleep=lambda _: None)
    with Stubber(dynamodb) as stub:
        stub.add_client_error("transact_write_items", **_canceled("ValidationError"))
        with pytest.raises(Exception, match="TransactionCanceled"):
            repo.save_learner(
                USER, LearnerWrite(state=ln.LearnerState(version=1), expected_version=0)
            )
        stub.add_client_error("transact_write_items", service_error_code="InternalServerError")
        with pytest.raises(Exception, match="InternalServerError"):
            repo.save_learner(
                USER, LearnerWrite(state=ln.LearnerState(version=1), expected_version=0)
            )


def test_the_pool_starts_empty_and_keeps_items_in_order(repo: DynamoRepository) -> None:
    assert repo.get_pool(ItemUse.PRACTICE) == PoolSnapshot()
    added = []
    for scenario in SCENARIOS[:6]:
        descriptor = pool_item(scenario, f"tpl-{scenario.id}", ItemUse.PRACTICE)
        assert repo.add_pool_item(ItemUse.PRACTICE, scenario, descriptor) is PoolAddOutcome.ADDED
        added.append(descriptor)
    pool = repo.get_pool(ItemUse.PRACTICE)
    assert pool.items == tuple(added)
    assert pool.count == 6
    assert pool.revision == 6  # every pool write advances it
    assert repo.get_pool(ItemUse.ASSESSMENT).items == ()
    assert repo.get_pool_entry(ItemUse.PRACTICE, SCENARIOS[0].id) == PoolEntry(
        SCENARIOS[0], added[0]
    )
    assert repo.get_pool_entry(ItemUse.ASSESSMENT, SCENARIOS[0].id) is None


_LEGACY_ABSENT = frozenset({"organization", "generation", "checked", "rejected", "premise"})


def _legacy(scenario: Scenario, template: str) -> tuple[PoolItem, str]:
    """A descriptor as published before descriptors recorded their company, generation,
    judgement or premise: the fields are absent, not null (the text a parked one is listed
    under)."""
    item = pool_item(scenario, template, PRACTICE).model_copy(
        update={"organization": None, "checked": None, "premise": None}
    )
    listed = item.model_dump_json(exclude=set(_LEGACY_ABSENT))
    return item, listed


def _store_legacy_page(dynamodb: DynamoDBClient, items: list[PoolItem]) -> None:
    dynamodb.put_item(
        TableName=TABLE,
        Item={
            "pk": {"S": pool_pk(PRACTICE)},
            "sk": {"S": pool_page_sort_key(0)},
            "items": {
                "L": [
                    {
                        "M": {
                            k: _attr(v)
                            for k, v in i.model_dump(mode="json").items()
                            if k not in _LEGACY_ABSENT
                        }
                    }
                    for i in items
                ]
            },
        },
    )


def test_the_revalidation_judges_each_old_descriptor_once_and_reads_nothing_lazily(
    repo: DynamoRepository, dynamodb: DynamoDBClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Descriptors published before PoolItem.organization (the dev pool) read back without
    a company or a judgement; the pool read never fetches scenarios for them. The owner's
    revalidation judges each stored scenario and writes its company and the rules onto its
    index page entry and its record, adopts a parked one (removing it by the exact text it
    is listed under), and a rerun writes nothing."""
    indexed = [_legacy(s, f"tpl-{s.id}")[0] for s in SCENARIOS[:2]]
    for scenario in SCENARIOS[:2]:
        assert (
            repo.add_pool_item(
                PRACTICE, scenario, pool_item(scenario, f"tpl-{scenario.id}", PRACTICE)
            )
            is PoolAddOutcome.ADDED
        )
    _store_legacy_page(dynamodb, indexed)
    for item in indexed:  # the records too, as they were written then
        dynamodb.update_item(
            TableName=TABLE,
            Key=_key(pool_pk(PRACTICE), pool_item_sort_key(item.id)),
            UpdateExpression=(
                "REMOVE #item.#org, #item.#gen, #item.#checked, #item.#rejected, #item.#premise"
            ),
            ExpressionAttributeNames={
                "#item": "item",
                "#org": "organization",
                "#gen": "generation",
                "#checked": "checked",
                "#rejected": "rejected",
                "#premise": "premise",
            },
        )
    parked_scenario = SCENARIOS[2]
    parked, listed = _legacy(parked_scenario, f"tpl-{parked_scenario.id}")
    with monkeypatch.context() as patch:
        _contended(repo, patch)
        repo.add_pool_item(PRACTICE, parked_scenario, parked)
    dynamodb.put_item(
        TableName=TABLE,
        Item={
            "pk": {"S": pool_pk(PRACTICE)},
            "sk": {"S": POOL_PARKED_SK},
            "items": {"SS": [listed]},
        },
    )
    reads: list[str] = []
    dynamodb.meta.events.register("before-call.dynamodb.GetItem", lambda **k: reads.append("get"))
    assert all(i.organization is None for i in repo.get_pool(PRACTICE).items)
    assert len(reads) == 3  # the index, one page, the parked list: no scenario read

    done = repo.revalidate_pool(PRACTICE)
    # Judged and adopted, and withdrawn: their templates name no library entry (item_state).
    assert done == PoolRevalidation(checked=3, rejected={}, adopted=1, still_parked=0, withdrawn=3)
    pool = repo.get_pool(PRACTICE)
    expected = {s.id: s.organization.id for s in SCENARIOS[:3] if s.organization}
    assert {i.id: i.organization for i in pool.items} == expected
    assert pool.count == 3
    assert repo._parked(PRACTICE) == []
    for scenario in SCENARIOS[:3]:
        entry = repo.get_pool_entry(PRACTICE, scenario.id)
        assert entry is not None
        assert entry.item.organization == expected[scenario.id]
        assert entry.item.checked == CONTENT_RULES
    assert all(i.checked == CONTENT_RULES for i in pool.items)
    assert repo.revalidate_pool(PRACTICE) == PoolRevalidation(
        checked=0, rejected={}, adopted=0, still_parked=0
    )


def test_the_revalidation_withdraws_stored_content_todays_rules_refuse(
    repo: DynamoRepository, dynamodb: DynamoDBClient
) -> None:
    """Codex's blocker through the store: an old YouTube code page on youtube.com and the
    same story on accounts.google.com, both without a company or judgement. The
    revalidation withdraws the first (its template free for a replacement) and serves the
    second; a judgement recorded under earlier rules is replaced, a stale rejection
    removed."""
    entry = "web-authenticator-code-prompt"
    good = stored(entry, "youtube", YOUTUBE_CODE, scenario_id="dev-good")
    old_content = {**YOUTUBE_CODE, "url": "https://www.youtube.com/signin", "brandName": "YouTube"}
    old = stored(entry, "youtube", old_content, scenario_id="dev-old")
    template = f"tpl-{entry}"
    legacy = [
        _legacy(good, template)[0],
        _legacy(old, template)[0].model_copy(update={"generation": 1}),
    ]
    for scenario, item in zip((good, old), legacy, strict=True):
        assert repo.add_pool_item(PRACTICE, scenario, item) is PoolAddOutcome.ADDED
    _store_legacy_page(dynamodb, legacy)
    stale = legacy[0].model_copy(update={"checked": "0000000000000000", "rejected": "x"})
    dynamodb.update_item(  # the first was judged, and refused, under earlier rules
        TableName=TABLE,
        Key=_key(pool_pk(PRACTICE), pool_page_sort_key(0)),
        UpdateExpression="SET #items[0].#checked = :c, #items[0].#rejected = :r",
        ExpressionAttributeNames={
            "#items": "items",
            "#checked": "checked",
            "#rejected": "rejected",
        },
        ExpressionAttributeValues={":c": {"S": stale.checked}, ":r": {"S": "x"}},
    )
    before = repo.get_pool(PRACTICE).items
    assert [item_state(i) for i in before] == [ItemState.UNVERIFIED, ItemState.UNVERIFIED]
    assert template in unavailable_templates(before, [])

    done = repo.revalidate_pool(PRACTICE)
    assert done == PoolRevalidation(
        checked=2, rejected={"service_host": 1}, adopted=0, still_parked=0, withdrawn=1
    )
    after = {i.id: i for i in repo.get_pool(PRACTICE).items}
    assert item_state(after["dev-good"]) is ItemState.LIVE
    assert after["dev-good"].rejected is None
    assert after["dev-good"].organization == "youtube"
    assert after["dev-old"].rejected == "service_host"
    assert item_state(after["dev-old"]) is ItemState.WITHDRAWN
    record = repo.get_pool_entry(PRACTICE, "dev-old")
    assert record is not None
    assert record.item.rejected == "service_host"
    assert record.item.checked == CONTENT_RULES
    assert repo.revalidate_pool(PRACTICE).checked == 0


# Netflix bills monthly only (help.netflix.com/en/node/41049): what an earlier premise of
# this entry had the agent say, which every content rule still accepts.
_NETFLIX_YEARLY = {
    "callerId": "(408) 555-0117",
    "claimedIdentity": "Netflix member support",
    "transcript": "Thanks for calling Netflix member support, this is Dana. I can see the "
    "charge you asked about: it is your yearly Netflix plan renewal, billed once a year. If "
    "you no longer want it, you can cancel any time in your account settings. I do not need "
    "a card number or a password from you.",
}
_CHASE_ALERT = {
    "callerId": "(312) 555-0142",
    "claimedIdentity": "Chase fraud alerts",
    "transcript": "This is an automated message from Chase about a card payment we declined. "
    "If you made it, you can say so in the Chase app; otherwise call the number on the back "
    "of your card. We will never ask for a code or a password.",
}
_EARLIER_RULES = "0000000000000000"


def test_an_item_written_from_an_earlier_premise_is_withdrawn_whatever_its_content(
    repo: DynamoRepository, dynamodb: DynamoDBClient
) -> None:
    """Codex's fourth blocker through the store. A Netflix support call written when the
    entry said "their yearly renewal" passes every content rule after the premise says "the
    plan's regular renewal": it is withdrawn by the premise it records, not by a rule. So is
    a call written when its entry had another ask. A call written from the entry as it is
    now stays live. Each withdrawn template is free for a replacement; the records, which
    served rounds still open, stay."""
    renewal = pretext("voice-learner-calls-support-plan-renewal")
    yearly = replace(
        renewal, story=renewal.story.replace("the plan's regular renewal", "their yearly renewal")
    )
    alert = pretext("voice-bank-fraud-check-in-app")
    other_ask = replace(alert, ask=Ask.CALL_OFFICIAL_NUMBER)
    code = pretext("web-authenticator-code-prompt")
    cases = {
        "netflix-yearly": (renewal, yearly, stored(renewal.id, "netflix", _NETFLIX_YEARLY)),
        "chase-other-ask": (alert, other_ask, stored(alert.id, "chase", _CHASE_ALERT)),
        "youtube-current": (code, code, stored(code.id, "youtube", YOUTUBE_CODE)),
    }
    for scenario_id, (entry, written_from, as_stored) in cases.items():
        assert premise_fingerprint(written_from) != premise_fingerprint(entry) or entry is code
        scenario = as_stored.model_copy(update={"id": scenario_id})
        check_stored_scenario(scenario, entry)  # every content rule passes
        item = pool_item(scenario, template_id(entry), PRACTICE).model_copy(
            update={"checked": _EARLIER_RULES, "premise": premise_fingerprint(written_from)}
        )
        assert repo.add_pool_item(PRACTICE, scenario, item) is PoolAddOutcome.ADDED
    before = repo.get_pool(PRACTICE).items
    assert {item_state(i) for i in before} == {ItemState.WITHDRAWN, ItemState.UNVERIFIED}

    done = repo.revalidate_pool(PRACTICE)
    assert done == PoolRevalidation(
        checked=3, rejected={}, adopted=0, still_parked=0, premise_changed=2, withdrawn=2
    )
    after = {i.id: i for i in repo.get_pool(PRACTICE).items}
    assert item_state(after["youtube-current"]) is ItemState.LIVE
    for withdrawn_id in ("netflix-yearly", "chase-other-ask"):
        assert item_state(after[withdrawn_id]) is ItemState.WITHDRAWN
        assert after[withdrawn_id].rejected is None  # no rule refused it: its premise did
        assert repo.get_pool_entry(PRACTICE, withdrawn_id) is not None
    held = unavailable_templates(list(after.values()), [])  # not fillable
    assert template_id(renewal) not in held
    assert template_id(alert) not in held
    assert template_id(code) in held
    assert [i.id for i in servable(list(after.values()))] == ["youtube-current"]


def test_the_backfill_stamps_dev_items_with_the_premise_they_were_seeded_from(
    repo: DynamoRepository, dynamodb: DynamoDBClient
) -> None:
    """dev's items were published before premises were recorded. The backfill stamps each
    with its entry's premise at the seed commit (seeded.SEEDED_PREMISES): an entry unchanged
    since stays live, one whose entry changed is withdrawn though its content passes, and
    one of an entry that commit did not have cannot be one of its items (UNKNOWN_PREMISE,
    withdrawn). A rerun judges nothing."""
    code = pretext("web-authenticator-code-prompt")
    reset = pretext("email-password-reset-requested")
    renewal = pretext("voice-learner-calls-support-plan-renewal")
    assert SEEDED_PREMISES[template_id(code)] == premise_fingerprint(code)
    assert SEEDED_PREMISES[template_id(reset)] != premise_fingerprint(reset)
    assert template_id(renewal) not in SEEDED_PREMISES
    reset_email = {
        "fromName": "Spotify",
        "fromAddress": "no-reply@spotify.com",
        "subject": "Reset your password",
        "body": "You asked to reset your password. If it was not you, ignore this email.",
        "linkText": "Reset password",
        "linkUrl": "https://www.spotify.com/password-reset",
    }
    scenarios = [
        stored(code.id, "youtube", YOUTUBE_CODE, scenario_id="dev-unchanged"),
        stored(reset.id, "spotify", reset_email, scenario_id="dev-changed"),
        stored(renewal.id, "netflix", _NETFLIX_YEARLY, scenario_id="dev-unknown"),
    ]
    legacy = [
        _legacy(s, f"tpl-{p.id}")[0] for s, p in zip(scenarios, (code, reset, renewal), strict=True)
    ]
    for scenario, item in zip(scenarios, legacy, strict=True):
        assert repo.add_pool_item(PRACTICE, scenario, item) is PoolAddOutcome.ADDED
    _store_legacy_page(dynamodb, legacy)
    assert {item_state(i) for i in repo.get_pool(PRACTICE).items} == {ItemState.UNVERIFIED}

    done = repo.revalidate_pool(PRACTICE)
    assert done.checked == 3
    assert done.withdrawn == 2
    assert done.premise_changed == 2  # dev-changed, and dev-unknown, which matches no entry
    after = {i.id: i for i in repo.get_pool(PRACTICE).items}
    assert after["dev-unchanged"].premise == premise_fingerprint(code)
    assert item_state(after["dev-unchanged"]) is ItemState.LIVE
    assert after["dev-changed"].premise == SEEDED_PREMISES[template_id(reset)]
    assert after["dev-unknown"].premise == UNKNOWN_PREMISE
    assert item_state(after["dev-changed"]) is ItemState.WITHDRAWN
    assert item_state(after["dev-unknown"]) is ItemState.WITHDRAWN
    record = repo.get_pool_entry(PRACTICE, "dev-changed")
    assert record is not None
    assert record.item.premise == SEEDED_PREMISES[template_id(reset)]
    assert repo.revalidate_pool(PRACTICE).checked == 0


def test_an_item_whose_template_names_no_library_entry_is_withdrawn_before_and_after_backfill(
    repo: DynamoRepository, dynamodb: DynamoDBClient
) -> None:
    """Codex's fifth review: a template absent from today's library was read as live and
    skipped every check, before the backfill and after it stamped the item. Nothing in the
    library stands behind it, so it is withdrawn throughout: never served to a new learner,
    its record kept, and nothing to replace (no entry)."""
    code = pretext("web-authenticator-code-prompt")
    scenario = stored(code.id, "youtube", YOUTUBE_CODE, scenario_id="absent")
    legacy, _ = _legacy(scenario, "tpl-absent-from-library")
    assert repo.add_pool_item(PRACTICE, scenario, legacy) is PoolAddOutcome.ADDED
    _store_legacy_page(dynamodb, [legacy])
    before = repo.get_pool(PRACTICE).items
    assert [item_state(i) for i in before] == [ItemState.WITHDRAWN]
    assert servable(before) == []

    done = repo.revalidate_pool(PRACTICE)
    assert (done.checked, done.withdrawn, done.rejected) == (1, 1, {})
    after = repo.get_pool(PRACTICE).items
    assert after[0].premise == UNKNOWN_PREMISE
    assert after[0].organization == "youtube"
    assert after[0].checked == CONTENT_RULES
    assert [item_state(i) for i in after] == [ItemState.WITHDRAWN]
    assert servable(after) == []
    assert unavailable_templates(after, []) == set()  # it holds nothing
    assert repo.get_pool_entry(PRACTICE, "absent") is not None  # history intact
    assert repo.revalidate_pool(PRACTICE).checked == 0


def test_a_replacement_claims_its_own_generation_exactly_once(
    repo: DynamoRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each generation of a template has its own permanent claim: the first item keeps
    TEMPLATE#<id>, a replacement claims TEMPLATE#<id>#1. Two replacements of one
    generation (fills racing from the same pool read) publish one; the other is a
    duplicate. A parked replacement holds its claim as well."""
    first = pool_item(SCENARIOS[0], "tpl-a", PRACTICE)
    assert repo.add_pool_item(PRACTICE, SCENARIOS[0], first) is PoolAddOutcome.ADDED
    replacement = pool_item(SCENARIOS[1], "tpl-a", PRACTICE, generation=1)
    racing = pool_item(SCENARIOS[2], "tpl-a", PRACTICE, generation=1)
    assert repo.add_pool_item(PRACTICE, SCENARIOS[1], replacement) is PoolAddOutcome.ADDED
    assert repo.add_pool_item(PRACTICE, SCENARIOS[2], racing) is PoolAddOutcome.DUPLICATE
    assert (
        repo.add_pool_item(PRACTICE, SCENARIOS[1], replacement) is PoolAddOutcome.ADDED
    )  # a retry
    assert repo.get_pool(PRACTICE).items == (first, replacement)
    assert pool_template_sort_key("tpl-a") == "TEMPLATE#tpl-a"
    assert pool_template_sort_key("tpl-a", 1) == "TEMPLATE#tpl-a#1"
    parked = pool_item(SCENARIOS[3], "tpl-a", PRACTICE, generation=2)
    with monkeypatch.context() as patch:
        _contended(repo, patch)
        assert repo.add_pool_item(PRACTICE, SCENARIOS[3], parked) is PoolAddOutcome.PARKED
    late = pool_item(SCENARIOS[4], "tpl-a", PRACTICE, generation=2)
    assert repo.add_pool_item(PRACTICE, SCENARIOS[4], late) is PoolAddOutcome.DUPLICATE
    assert repo.adopt_parked(PRACTICE) == 1
    assert repo.get_pool(PRACTICE).items == (first, replacement, parked)


def test_a_descriptor_must_describe_its_own_scenario(repo: DynamoRepository) -> None:
    descriptor = pool_item(SCENARIOS[0], "tpl-a", ItemUse.PRACTICE)
    with pytest.raises(ValueError, match="describes"):
        repo.add_pool_item(ItemUse.PRACTICE, SCENARIOS[1], descriptor)
    with pytest.raises(ValueError, match="describes"):
        repo.add_pool_item(ItemUse.ASSESSMENT, SCENARIOS[0], descriptor)


def test_the_same_item_added_again_is_recorded_once(repo: DynamoRepository) -> None:
    """A retry after a lost response finds its own template claim and adds nothing."""
    descriptor = pool_item(SCENARIOS[0], "tpl-a", ItemUse.PRACTICE)
    repo.add_pool_item(ItemUse.PRACTICE, SCENARIOS[0], descriptor)
    assert repo.add_pool_item(ItemUse.PRACTICE, SCENARIOS[0], descriptor) is PoolAddOutcome.ADDED
    assert repo.get_pool(ItemUse.PRACTICE).items == (descriptor,)


def test_a_second_item_of_a_published_template_is_never_indexed(repo: DynamoRepository) -> None:
    """Template uniqueness is enforced when publishing, whatever the planner saw."""
    first = pool_item(SCENARIOS[0], "tpl-a", ItemUse.PRACTICE)
    second = pool_item(SCENARIOS[1], "tpl-a", ItemUse.PRACTICE)
    repo.add_pool_item(ItemUse.PRACTICE, SCENARIOS[0], first)
    assert repo.add_pool_item(ItemUse.PRACTICE, SCENARIOS[1], second) is PoolAddOutcome.DUPLICATE
    assert repo.get_pool(ItemUse.PRACTICE).items == (first,)


def test_a_scenario_id_already_stored_is_a_defect(repo: DynamoRepository) -> None:
    repo.add_pool_item(ItemUse.PRACTICE, SCENARIOS[0], pool_item(SCENARIOS[0], "tpl-a", PRACTICE))
    with pytest.raises(Exception, match="TransactionCanceled"):
        repo.add_pool_item(
            ItemUse.PRACTICE, SCENARIOS[0], pool_item(SCENARIOS[0], "tpl-b", PRACTICE)
        )


def _reservation(template: str, token: str, expires_at: datetime) -> Reservation:
    return Reservation(
        template_id=template,
        verdict=Verdict.PHISHING,
        channel=ScenarioType.EMAIL,
        tier=1,
        token=token,
        expires_at=expires_at,
    )


def test_reservations_are_made_against_the_revision_read(repo: DynamoRepository) -> None:
    later = NOW + timedelta(minutes=2)
    assert repo.reserve_fill(PRACTICE, _reservation("tpl-a", "t1", later), 0, NOW)
    # Planned from the pool before that reservation: refused, so it is planned again.
    assert not repo.reserve_fill(PRACTICE, _reservation("tpl-b", "t2", later), 0, NOW)
    pool = repo.get_pool(PRACTICE)
    assert [r.token for r in pool.reserved] == ["t1"]
    # Planned from the newer pool, but the same template: still refused.
    assert not repo.reserve_fill(PRACTICE, _reservation("tpl-a", "t2", later), 1, NOW)
    assert repo.reserve_fill(PRACTICE, _reservation("tpl-b", "t2", later), 1, NOW)
    assert {r.token for r in repo.get_pool(PRACTICE).reserved} == {"t1", "t2"}


def test_a_lapsed_reservation_frees_its_template(repo: DynamoRepository) -> None:
    assert repo.reserve_fill(PRACTICE, _reservation("tpl-a", "t1", NOW), 0, NOW)
    after = NOW + timedelta(seconds=1)
    assert repo.reserve_fill(PRACTICE, _reservation("tpl-a", "t2", after + FILL), 1, after)
    assert [r.token for r in repo.get_pool(PRACTICE).reserved] == ["t2"]


def test_release_and_publish_drop_only_their_own_reservation(repo: DynamoRepository) -> None:
    later = NOW + timedelta(minutes=2)
    repo.reserve_fill(PRACTICE, _reservation("tpl-a", "t1", later), 0, NOW)
    repo.reserve_fill(PRACTICE, _reservation("tpl-b", "t2", later), 1, NOW)
    repo.release_fill(PRACTICE, "t1", NOW)
    repo.release_fill(PRACTICE, "gone", NOW)  # nothing held: nothing written
    assert [r.token for r in repo.get_pool(PRACTICE).reserved] == ["t2"]
    descriptor = pool_item(SCENARIOS[0], "tpl-b", PRACTICE)
    repo.add_pool_item(PRACTICE, SCENARIOS[0], descriptor, "t2")
    pool = repo.get_pool(PRACTICE)
    assert pool.reserved == ()
    assert pool.items == (descriptor,)


def test_pool_pages_roll_over_at_the_page_size(
    repo: DynamoRepository, dynamodb: DynamoDBClient
) -> None:
    """Seed a full first page directly, then add through the adapter: it lands on page 1."""
    full = [_descriptor(n) for n in range(POOL_PAGE)]
    dynamodb.put_item(
        TableName=TABLE,
        Item={
            "pk": {"S": pool_pk(ItemUse.PRACTICE)},
            "sk": {"S": pool_page_sort_key(0)},
            "items": {
                "L": [
                    {"M": {k: _attr(v) for k, v in d.model_dump(mode="json").items()}} for d in full
                ]
            },
        },
    )
    dynamodb.put_item(
        TableName=TABLE,
        Item={
            "pk": {"S": pool_pk(ItemUse.PRACTICE)},
            "sk": {"S": "INDEX"},
            "count": {"N": str(POOL_PAGE)},
        },
    )
    descriptor = pool_item(SCENARIOS[0], "tpl-a", ItemUse.PRACTICE)
    repo.add_pool_item(ItemUse.PRACTICE, SCENARIOS[0], descriptor)
    pool = repo.get_pool(ItemUse.PRACTICE).items
    assert len(pool) == POOL_PAGE + 1
    assert pool[-1] == descriptor
    page1 = dynamodb.get_item(
        TableName=TABLE,
        Key={"pk": {"S": pool_pk(ItemUse.PRACTICE)}, "sk": {"S": pool_page_sort_key(1)}},
    )["Item"]
    assert len(page1["items"]["L"]) == 1


def _attr(value: Any) -> dict[str, Any]:
    if value is None:
        return {"NULL": True}
    if isinstance(value, str):
        return {"S": value}
    if isinstance(value, int):
        return {"N": str(value)}
    return {"L": [_attr(v) for v in value]}


def test_a_full_page_of_the_largest_descriptors_fits_in_a_dynamodb_item() -> None:
    largest = PoolItem(
        id="x" * 64,
        template_id="tpl-" + "f" * 24,
        channel=ScenarioType.EMAIL,
        answer=Verdict.LEGITIMATE,
        tier=3,
        categories=tuple(IndicatorCategory),
        use=ItemUse.ASSESSMENT,
    )
    size = len(json.dumps([largest.model_dump(mode="json")] * POOL_PAGE).encode())
    assert size < 400_000


def test_pool_adds_retry_a_concurrent_write_then_park_the_item(dynamodb: DynamoDBClient) -> None:
    """A paid item is never lost: when the index stays contended it is stored and listed
    for adoption, and the next adoption indexes it."""
    repo = DynamoRepository(dynamodb, TABLE, sleep=lambda _: None)
    descriptor = pool_item(SCENARIOS[0], "tpl-a", ItemUse.PRACTICE)
    empty_meta: dict[str, Any] = {}
    with Stubber(dynamodb) as stub:
        stub.add_response("get_item", empty_meta)
        stub.add_client_error(
            "transact_write_items", **_canceled("None", "None", "ConditionalCheckFailed", "None")
        )
        stub.add_response("get_item", empty_meta)
        stub.add_response("transact_write_items", {})
        assert repo.add_pool_item(PRACTICE, SCENARIOS[0], descriptor) is PoolAddOutcome.ADDED
        stub.assert_no_pending_responses()
    with Stubber(dynamodb) as stub:
        for _ in range(POOL_WRITE_RETRIES):
            stub.add_response("get_item", empty_meta)
            stub.add_client_error(
                "transact_write_items", **_canceled("None", "None", "TransactionConflict", "None")
            )
        # Parking is one transaction: the scenario, its template claim and the parked list.
        stub.add_response("transact_write_items", {})
        assert repo.add_pool_item(PRACTICE, SCENARIOS[0], descriptor) is PoolAddOutcome.PARKED
        stub.assert_no_pending_responses()
    with Stubber(dynamodb) as stub:
        stub.add_response("get_item", empty_meta)
        stub.add_client_error(
            "transact_write_items", **_canceled("None", "None", "ValidationError", "None")
        )
        with pytest.raises(Exception, match="TransactionCanceled"):
            repo.add_pool_item(PRACTICE, SCENARIOS[0], descriptor)


def _contended(repo: DynamoRepository, monkeypatch: pytest.MonkeyPatch) -> None:
    """The index stays contended through every publishing retry."""
    monkeypatch.setattr(repo, "_publish", lambda *_args: None)


def test_a_parked_item_is_stored_claimed_and_listed_in_one_write(
    repo: DynamoRepository, dynamodb: DynamoDBClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A parked item is part of the pool as read (its template unavailable to every plan)
    and holds its template claim, so no later fill can pay for that template again; the
    next adoption indexes it once."""
    descriptor = pool_item(SCENARIOS[0], "tpl-a", PRACTICE)
    with monkeypatch.context() as patch:
        _contended(repo, patch)
        assert repo.add_pool_item(PRACTICE, SCENARIOS[0], descriptor) is PoolAddOutcome.PARKED
    pool = repo.get_pool(PRACTICE)
    assert pool.items == (descriptor,)
    assert pool.count == 0  # not in the paged index yet
    assert repo.get_pool_entry(PRACTICE, descriptor.id) == PoolEntry(SCENARIOS[0], descriptor)
    other = pool_item(SCENARIOS[1], "tpl-a", PRACTICE)
    assert repo.add_pool_item(PRACTICE, SCENARIOS[1], other) is PoolAddOutcome.DUPLICATE
    with monkeypatch.context() as patch:
        _contended(repo, patch)
        assert repo.add_pool_item(PRACTICE, SCENARIOS[1], other) is PoolAddOutcome.DUPLICATE
    assert repo.get_pool_entry(PRACTICE, other.id) is None  # never stored
    assert repo.adopt_parked(PRACTICE) == 1
    pool = repo.get_pool(PRACTICE)
    assert pool.items == (descriptor,)
    assert pool.count == 1
    assert repo.adopt_parked(PRACTICE) == 0
    parked = dynamodb.get_item(
        TableName=TABLE, Key=_key(pool_pk(PRACTICE), POOL_PARKED_SK), ConsistentRead=True
    )["Item"]
    assert "items" not in parked


def test_a_parked_item_already_indexed_is_dropped_from_the_list_once(
    repo: DynamoRepository, dynamodb: DynamoDBClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Adoption that indexed an item but failed before clearing it from the parked list
    finds it indexed next time and indexes nothing twice."""
    descriptor = pool_item(SCENARIOS[0], "tpl-a", PRACTICE)
    with monkeypatch.context() as patch:
        _contended(repo, patch)
        repo.add_pool_item(PRACTICE, SCENARIOS[0], descriptor)

    def lost(**_: object) -> None:
        raise RuntimeError

    with monkeypatch.context() as patch:
        patch.setattr(dynamodb, "update_item", lost)
        with pytest.raises(RuntimeError):
            repo.adopt_parked(PRACTICE)
    repo.adopt_parked(PRACTICE)
    pool = repo.get_pool(PRACTICE)
    assert pool.items == (descriptor,)
    assert pool.count == 1
    assert repo._parked(PRACTICE) == []


def test_a_park_that_cannot_be_written_writes_nothing(dynamodb: DynamoDBClient) -> None:
    """One transaction or nothing: a throttled or persistently contended park stores no
    scenario, claim or list entry (no second write is ever attempted), and is busy."""
    repo = DynamoRepository(dynamodb, TABLE, sleep=lambda _: None)
    descriptor = pool_item(SCENARIOS[0], "tpl-a", PRACTICE)
    for park_errors in (
        [{"service_error_code": "ThrottlingException", "http_status_code": 400}],
        [_canceled("None", "None", "TransactionConflict")] * POOL_WRITE_RETRIES,
    ):
        with Stubber(dynamodb) as stub:
            for _ in range(POOL_WRITE_RETRIES):
                stub.add_response("get_item", {})
                stub.add_client_error(
                    "transact_write_items",
                    **_canceled("None", "None", "TransactionConflict", "None"),
                )
            for error in park_errors:
                stub.add_client_error("transact_write_items", **error)
            with pytest.raises(ServiceBusyError):
                repo.add_pool_item(PRACTICE, SCENARIOS[0], descriptor)
            stub.assert_no_pending_responses()


def test_every_progression_and_pool_read_is_strongly_consistent(
    repo: DynamoRepository, dynamodb: DynamoDBClient
) -> None:
    """Exactly-once payment depends on it: a start reads the learner and then the served
    sets, and a served set read that missed a concurrent start would serve, and pay for,
    the same items again. Every read path is exercised and every GetItem must be
    consistent."""
    state, record = _saved_round(repo)
    repo.save_learner(
        USER,
        LearnerWrite(
            state=state,
            expected_version=1,
            closed=record,
            closed_expires_at=NOW + timedelta(days=30),
        ),
    )
    descriptor = pool_item(SCENARIOS[0], "tpl-a", PRACTICE)
    repo.add_pool_item(PRACTICE, SCENARIOS[0], descriptor)
    reads: list[dict[str, Any]] = []
    dynamodb.meta.events.register(
        "provide-client-params.dynamodb.GetItem", lambda params, **_: reads.append(params)
    )
    calls: list[Callable[[], object]] = [
        lambda: repo.get_learner(USER),
        lambda: repo.get_served(USER, 8),
        lambda: repo.get_closed_round(USER, "round-1"),
        lambda: repo.get_pool(PRACTICE),
        lambda: repo.get_pool_entry(PRACTICE, SCENARIOS[0].id),
        lambda: repo.reserve_fill(PRACTICE, _reservation("tpl-z", "t", NOW + FILL), 1, NOW),
        lambda: repo.release_fill(PRACTICE, "t", NOW),
        lambda: repo.add_pool_item(PRACTICE, SCENARIOS[0], descriptor),
        lambda: repo.adopt_parked(PRACTICE),
    ]
    for call in calls:
        before = len(reads)
        call()
        assert len(reads) > before, call
    assert all(r.get("ConsistentRead") is True for r in reads), reads


# The answer log and the module event log


def _answer_entry(n: int) -> AnswerEntry:
    return AnswerEntry(
        round_id="0d5e1a2b-0000-4000-8000-000000000001",
        item_id=f"item-{n:06d}",
        template_id=f"tpl-{n:06d}",
        module=ScenarioType.EMAIL,
        kind=Verdict.PHISHING,
        tier=1,
        phase=AnswerPhase.FIRST,
        verdict=Verdict.LEGITIMATE,
        correct=False,
        new=True,
        counted=True,
        at=NOW + timedelta(seconds=n),
        seconds=12.5,
        rules_version=1,
    )


def _logged_write(version: int, answers: int, already: int) -> LearnerWrite:
    entries = tuple(_answer_entry(already + n) for n in range(answers))
    event = ModuleEvent(
        kind=ModuleEventKind.FIX_IT_OPENED,
        module=ScenarioType.EMAIL,
        at=NOW,
        status=ModuleStatus.NOT_SHOWN,
        pass_mark=80,
        rules_version=1,
        fix_it_id=f"item-{already:06d}",
    )
    state = ln.LearnerState(
        version=version, answer_log_count=already + answers, module_event_count=version
    )
    return LearnerWrite(
        state=state,
        expected_version=version - 1,
        answers=entries,
        answers_from=already,
        events=(event,),
        events_from=version - 1,
    )


def test_log_entries_are_appended_in_order_across_pages(repo: DynamoRepository) -> None:
    written = 0
    for version, count in enumerate((LOG_PAGE - 3, 7, 1, LOG_PAGE + 2), start=1):
        repo.save_learner(USER, _logged_write(version, count, written))
        written += count
    log = repo.get_answer_log(USER, 0, written)
    assert [e.item_id for e in log] == [f"item-{n:06d}" for n in range(written)]
    assert len(repo.get_module_events(USER, 0, 4)) == 4
    assert repo.get_module_events(USER, 1, 3) == repo.get_module_events(USER, 0, 4)[1:3]
    assert repo.get_answer_log(OTHER, 0, written) == ()
    assert repo.get_answer_log(USER, 0, 5) == log[:5]
    # A range across a page boundary, and an empty one.
    middle = repo.get_answer_log(USER, LOG_PAGE - 2, LOG_PAGE + 3)
    assert middle == log[LOG_PAGE - 2 : LOG_PAGE + 3]
    assert repo.get_answer_log(USER, 4, 4) == ()


def test_a_log_range_reads_only_the_pages_that_hold_it(
    repo: DynamoRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo.save_learner(USER, _logged_write(1, 3 * LOG_PAGE, 0))
    keys: list[str] = []
    real = repo._get

    def counted(pk: str, sk: str) -> dict[str, Any] | None:
        keys.append(sk)
        return real(pk, sk)

    monkeypatch.setattr(repo, "_get", counted)
    entries = repo.get_answer_log(USER, 2 * LOG_PAGE + 1, 2 * LOG_PAGE + 5)
    assert [e.item_id for e in entries] == [
        f"item-{n:06d}" for n in range(2 * LOG_PAGE + 1, 2 * LOG_PAGE + 5)
    ]
    assert keys == ["ANSWERS#2"]


def test_a_log_entry_cannot_be_written_twice_or_over_another(
    repo: DynamoRepository, dynamodb: DynamoDBClient
) -> None:
    repo.save_learner(USER, _logged_write(1, 3, 0))
    # A write whose state check passes but whose log offset is stale (a defect, never a
    # retry: the state's version already refuses those) is refused by the page itself.
    dynamodb.put_item(
        TableName=TABLE,
        Item={
            "pk": {"S": f"USER#{USER}"},
            "sk": {"S": "PROGRESSION"},
            "version": {"N": "1"},
            "state": {"S": ln.LearnerState(version=1).model_dump_json()},
        },
    )
    with pytest.raises(ProgressionLogOutOfStepError):
        repo.save_learner(USER, _logged_write(2, 2, 1))
    assert len(repo.get_answer_log(USER, 0, 10)) == 3


def test_a_learner_whose_state_was_deleted_alone_fails_as_out_of_step_not_busy(
    repo: DynamoRepository, dynamodb: DynamoDBClient, caplog: pytest.LogCaptureFixture
) -> None:
    """Review S5: deleting only USER#<sub>/PROGRESSION (a partial reset, or restoring that
    one item) leaves log pages the fresh state does not count. That is a defect to alarm on,
    not contention to retry: it is reported once, by name, and never as a conflict."""
    repo.save_learner(USER, _logged_write(1, 3, 0))
    dynamodb.delete_item(
        TableName=TABLE, Key={"pk": {"S": f"USER#{USER}"}, "sk": {"S": "PROGRESSION"}}
    )
    assert repo.get_learner(USER) == ln.LearnerState()
    with caplog.at_level("ERROR"), pytest.raises(ProgressionLogOutOfStepError):
        repo.save_learner(USER, _logged_write(1, 1, 0))
    assert "progression log out of step" in caplog.text
    # A write that appends nothing (no log entry) is not affected.
    repo.save_learner(USER, LearnerWrite(state=ln.LearnerState(version=1), expected_version=0))


def test_a_version_race_is_still_a_conflict_whatever_the_log_pages_say(
    repo: DynamoRepository,
) -> None:
    """Two writers read version 1; the first appends. The second fails on both the state
    and its page: that is the ordinary race, retried, never out of step."""
    repo.save_learner(USER, _logged_write(1, 2, 0))
    repo.save_learner(USER, _logged_write(2, 2, 2))
    with pytest.raises(ProfileVersionConflictError):
        repo.save_learner(USER, _logged_write(2, 1, 2))


def test_a_transition_s_outbox_is_written_to_the_logs_and_never_stored_in_the_state(
    repo: DynamoRepository, dynamodb: DynamoDBClient
) -> None:
    """Review nit 7: through persistence, not a helper that empties the outbox itself. A
    round closed with items unanswered records entries and events; draining counts them
    into the state, the write appends them, and the stored state has no outbox."""
    items = [_descriptor(n) for n in range(8)]
    opened, _ = ln.start(
        ln.LearnerState(), ln.serve(items, set(), set()), round_id="round-1", now=NOW
    )
    repo.save_learner(
        USER,
        LearnerWrite(
            state=opened.model_copy(update={"version": 1}),
            expected_version=0,
            served=tuple(items),
            served_on=NOW.date(),
        ),
    )
    closed, record = ln.close_open_round(opened, NOW + timedelta(minutes=1))
    outbox = closed.outbox
    assert len(outbox.answers) == 8
    assert outbox.events
    drained, appended = closed.drained()
    assert appended == outbox
    assert drained.outbox == Outbox()
    assert (drained.answer_log_count, drained.module_event_count) == (
        8,
        len(outbox.events),
    )
    repo.save_learner(
        USER,
        LearnerWrite(
            state=drained.model_copy(update={"version": 2}),
            expected_version=1,
            closed=record,
            closed_expires_at=NOW + timedelta(days=30),
            answers=appended.answers,
            answers_from=0,
            events=appended.events,
            events_from=0,
        ),
    )
    stored = dynamodb.get_item(
        TableName=TABLE, Key={"pk": {"S": f"USER#{USER}"}, "sk": {"S": "PROGRESSION"}}
    )["Item"]
    assert "outbox" not in json.loads(stored["state"]["S"])
    assert repo.get_learner(USER).answer_log_count == 8
    assert repo.get_answer_log(USER, 0, 8) == outbox.answers
    assert repo.get_module_events(USER, 0, len(outbox.events)) == outbox.events


def test_a_full_log_page_fits_an_item_with_room_to_spare() -> None:
    largest = _answer_entry(999_999).model_copy(
        update={
            "fix_it_id": "x" * 64,
            "item_id": "y" * 64,
            "template_id": "tpl-" + "z" * 96,
            "attempt": 1000,
        }
    )
    size = len(json.dumps([largest.model_dump_json()] * LOG_PAGE).encode())
    # An append is billed on the page's size, twice in a transaction: pages stay small.
    assert size < 16_000, size


# Demo scenarios that pass today's stored-scenario rules under their stand-in templates.
PASSING = [s for s in SCENARIOS if s.id in {"demo-email-05", "demo-voice-04"}]


def test_a_recorded_review_changes_the_record_only_until_the_revalidation_releases_it(
    repo: DynamoRepository, dynamodb: DynamoDBClient
) -> None:
    """The owner's paid review writes the review onto the record's scenario and nothing
    else, so what rounds read does not change; the next revalidation reads it and records
    it on the descriptor, in one write of the page."""
    scenario = PASSING[0].model_copy(update={"review": None})
    template = demo_template(PASSING[0])
    repo.add_pool_item(PRACTICE, scenario, pool_item(scenario, template, PRACTICE))
    [before] = repo.get_pool(PRACTICE).items
    assert before.reviewed is None
    assert item_state(before) is ItemState.UNVERIFIED
    repo.record_review(PRACTICE, PASSING[0])
    assert repo.get_pool(PRACTICE).items == (before,)
    entry = repo.get_pool_entry(PRACTICE, scenario.id)
    assert entry is not None
    assert entry.scenario.review == PASSING[0].review
    writes: list[str] = []
    dynamodb.meta.events.register(
        "before-call.dynamodb.TransactWriteItems", lambda **k: writes.append("pages")
    )
    plan = repo.plan_revalidation(PRACTICE)
    assert [item_state(i) for i in plan.pool_after] == [ItemState.LIVE]
    repo.commit_revalidation(PRACTICE, plan)
    assert writes == ["pages"]
    [after] = repo.get_pool(PRACTICE).items
    assert after.reviewed == REVIEW_RUBRIC
    assert item_state(after) is ItemState.LIVE


def test_a_review_for_an_item_that_is_not_there_writes_nothing(repo: DynamoRepository) -> None:
    with pytest.raises(ClientError):
        repo.record_review(PRACTICE, PASSING[0])
    assert repo.get_pool_entry(PRACTICE, PASSING[0].id) is None


def test_a_page_appended_to_after_the_plan_was_read_commits_nothing(
    repo: DynamoRepository,
) -> None:
    """The commit writes every changed page in one transaction conditioned on each page
    holding what was read: a fill published in between fails it whole (busy: plan again)."""
    scenario = PASSING[0].model_copy(update={"review": None})
    repo.add_pool_item(PRACTICE, scenario, pool_item(scenario, demo_template(PASSING[0]), PRACTICE))
    repo.record_review(PRACTICE, PASSING[0])
    plan = repo.plan_revalidation(PRACTICE)
    other = PASSING[1]
    repo.add_pool_item(PRACTICE, other, pool_item(other, demo_template(other), PRACTICE))
    with pytest.raises(ServiceBusyError):
        repo.commit_revalidation(PRACTICE, plan)
    first = next(i for i in repo.get_pool(PRACTICE).items if i.id == scenario.id)
    assert first.reviewed is None  # the page was not written
    repo.revalidate_pool(PRACTICE)
    first = next(i for i in repo.get_pool(PRACTICE).items if i.id == scenario.id)
    assert first.reviewed == REVIEW_RUBRIC
