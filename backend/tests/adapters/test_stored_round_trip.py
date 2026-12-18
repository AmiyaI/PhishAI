"""Every write path of the DynamoDB adapter keeps what a newer release stored (phishai.domain.
stored, docs/architecture.md, Stored records), on moto: unknown fields at every depth of a
record's document, and attributes this release does not write on the item itself, survive
transactions, conditional updates and partial updates; numbers come back as the numbers
they were; and a document holding a value no release writes there is refused, not altered.
"""

import json
import math
import random
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from mypy_boto3_dynamodb import DynamoDBClient

from phishai.adapters.dynamodb import (
    PARTITION_KEY,
    POOL_INDEX_SK,
    POOL_ITEMS_UNWRITABLE,
    POOL_PAGE,
    POOL_PARKED_SK,
    PROGRESSION_SK,
    SORT_KEY,
    DynamoRepository,
    _dynamo,
    _key,
    _serializer,
    answer_log_sort_key,
    audio_claim_sort_key,
    pool_item_sort_key,
    pool_page_sort_key,
    pool_pk,
    pool_template_sort_key,
    round_sort_key,
)
from phishai.domain.demo import load_demo_pool
from phishai.domain.grading import Attempt
from phishai.domain.models import IndicatorCategory, ScenarioType, Verdict
from phishai.domain.persisted import (
    read_document,
    storage_document,
    storage_json,
)
from phishai.domain.profile import LearnerProfile
from phishai.domain.progression import learner as ln
from phishai.domain.progression.items import ItemUse, PoolItem
from phishai.domain.progression.pool import (
    Reservation,
    claim_generation,
    pool_item,
    unavailable_templates,
)
from phishai.domain.progression.records import AnswerEntry, ModuleEvent
from phishai.domain.progression.standing import ItemState, item_state
from phishai.domain.stored import UnsupportedStoredValueError, unknown_fields
from phishai.ports import LearnerWrite
from tests.conftest import TABLE
from tests.pool_templates import demo_template
from tests.stored_records import sample_records, with_unknown_fields

USER = "8d1f6a2e-0000-4000-8000-000000000001"
NOW = datetime(2026, 11, 23, 12, 0, tzinfo=UTC)
PRACTICE = ItemUse.PRACTICE
SCENARIOS = load_demo_pool()
SEED = 20261126


@pytest.fixture
def repo(dynamodb: DynamoDBClient) -> DynamoRepository:
    return DynamoRepository(dynamodb, TABLE, sleep=lambda _: None)


def _raw(dynamodb: DynamoDBClient, pk: str, sk: str) -> dict[str, Any]:
    return dict(dynamodb.get_item(TableName=TABLE, Key=_key(pk, sk))["Item"])


def _add_attribute(dynamodb: DynamoDBClient, pk: str, sk: str, name: str) -> None:
    """What a newer release might add to an item beside the attributes this one writes."""
    dynamodb.update_item(
        TableName=TABLE,
        Key=_key(pk, sk),
        UpdateExpression="SET #n = :v",
        ExpressionAttributeNames={"#n": name},
        ExpressionAttributeValues={":v": {"M": {"level": {"N": "2"}, "note": {"S": "x"}}}},
    )


def _first[M](kind: type[M]) -> M:
    return next(r for r in sample_records() if isinstance(r, kind))


def _future[M: Any](model: M, rng: random.Random) -> tuple[M, dict[str, Any]]:
    """The model as a newer release would store it, and its document."""
    _, future = with_unknown_fields(model, rng)
    return read_document(type(model), future), future


# The learner


def test_a_learner_keeps_what_a_newer_release_stored_through_every_rewrite(
    repo: DynamoRepository, dynamodb: DynamoDBClient
) -> None:
    rng = random.Random(SEED)
    states = [r for r in sample_records() if isinstance(r, ln.LearnerState)]
    open_state = next(s for s in states if s.open_round is not None)
    state, future = _future(open_state.model_copy(update={"version": 1}), rng)
    repo.save_learner(USER, LearnerWrite(state=state, expected_version=0))
    _add_attribute(dynamodb, f"USER#{USER}", PROGRESSION_SK, "revisitIndex")
    read = repo.get_learner(USER)
    assert json.loads(storage_json(read)) == future
    # This release's own event, written over the newer record: the transition keeps the
    # unknown fields of what it changed (tests/unit/test_stored_records.py) and the write
    # keeps the item's other attributes.
    assert read.open_round is not None
    closed_state, record = ln.close_open_round(read, read.open_round.round.expires_at)
    assert record is not None
    stored, outbox = closed_state.drained()
    stored = stored.model_copy(update={"version": 2})
    repo.save_learner(
        USER,
        LearnerWrite(
            state=stored,
            expected_version=1,
            closed=record,
            closed_expires_at=NOW + timedelta(days=30),
            answers=outbox.answers,
            answers_from=read.answer_log_count,
            events=outbox.events,
            events_from=read.module_event_count,
        ),
    )
    item = _raw(dynamodb, f"USER#{USER}", PROGRESSION_SK)
    assert item["revisitIndex"] == {"M": {"level": {"N": "2"}, "note": {"S": "x"}}}
    again = repo.get_learner(USER)
    assert again == stored
    unknown = {k for k in future if k not in storage_document(open_state)}
    assert unknown
    assert unknown <= set(json.loads(storage_json(again)))
    closed = repo.get_closed_round(USER, record.round.id)
    assert closed is not None
    assert json.loads(storage_json(closed)) == json.loads(storage_json(record))
    assert json.loads(storage_json(closed))["round"] == future["openRound"]["round"]


def test_log_entries_and_closed_rounds_keep_unknown_fields(repo: DynamoRepository) -> None:
    rng = random.Random(SEED)
    answer, answer_doc = _future(_first(AnswerEntry), rng)
    event, event_doc = _future(_first(ModuleEvent), rng)
    record, record_doc = _future(_first(ln.ClosedRecord), rng)
    state = ln.LearnerState(version=1, answer_log_count=1, module_event_count=1)
    repo.save_learner(
        USER,
        LearnerWrite(
            state=state,
            expected_version=0,
            answers=(answer,),
            events=(event,),
            closed=record,
            closed_expires_at=NOW + timedelta(days=30),
        ),
    )
    (read_answer,) = repo.get_answer_log(USER, 0, 1)
    (read_event,) = repo.get_module_events(USER, 0, 1)
    read_record = repo.get_closed_round(USER, record.round.id)
    assert read_record is not None
    assert json.loads(storage_json(read_answer)) == answer_doc
    assert json.loads(storage_json(read_event)) == event_doc
    assert json.loads(storage_json(read_record)) == record_doc


def test_the_progression_items_this_release_reads_are_keyed_as_documented(
    dynamodb: DynamoDBClient, repo: DynamoRepository
) -> None:
    repo.save_learner(
        USER,
        LearnerWrite(state=ln.LearnerState(version=1), expected_version=0, answers=()),
    )
    assert _raw(dynamodb, f"USER#{USER}", PROGRESSION_SK)["version"] == {"N": "1"}
    assert round_sort_key("r") == "ROUND#r"
    assert answer_log_sort_key(0) == "ANSWERS#0"


# Attempts and the profile


def test_an_attempt_keeps_unknown_fields_and_the_profile_item_its_other_attributes(
    repo: DynamoRepository, dynamodb: DynamoDBClient
) -> None:
    rng = random.Random(SEED)
    attempt, future = _future(_first(Attempt), rng)
    repo.save_attempt(USER, attempt, LearnerProfile(version=1), expected_version=0)
    read = repo.get_attempt(USER, attempt.scenario_id)
    assert read is not None
    assert storage_document(read, exclude_none=True) == {
        k: v for k, v in future.items() if v is not None or k not in storage_document(attempt)
    }
    _add_attribute(dynamodb, f"USER#{USER}", "PROFILE", "certificates")
    second = attempt.model_copy(update={"scenario_id": "s-2"})
    repo.save_attempt(USER, second, LearnerProfile(version=2), expected_version=1)
    assert "certificates" in _raw(dynamodb, f"USER#{USER}", "PROFILE")
    assert repo.get_profile(USER).version == 2


# The pool


def _future_item(rng: random.Random, n: int = 0) -> tuple[PoolItem, dict[str, Any]]:
    scenario = SCENARIOS[n]
    descriptor = pool_item(scenario, f"tpl-{scenario.id}", PRACTICE)
    return _future(descriptor, rng)


def test_a_pool_item_keeps_unknown_fields_in_its_page_and_its_record(
    repo: DynamoRepository, dynamodb: DynamoDBClient
) -> None:
    """Including numbers: an integer comes back an integer (of any size up to DynamoDB's
    38 digits), a fraction the same fraction, a whole number as an int (DynamoDB keeps one
    number for 3.0 and 3), and a null and nested objects as they were."""
    rng = random.Random(SEED)
    item, future = _future_item(rng)
    future |= {
        "reviewScore": 0.25,
        "tenth": 0.1,
        "big": 2**53,
        "huge": 2**64 + 1,
        "tiny": 1e-130,
        "fraction": 2**52 - 0.5,
        "whole": 3.0,
        "held": None,
        "nested": {"a": [1, 2.5, -0.0]},
    }
    item = read_document(PoolItem, future)
    repo.add_pool_item(PRACTICE, SCENARIOS[0], item)
    (paged,) = repo.get_pool(PRACTICE).items
    entry = repo.get_pool_entry(PRACTICE, item.id)
    assert entry is not None
    # A whole number reads back as an int: DynamoDB stores 3.0 as 3, one number.
    future["whole"] = 3
    for read in (paged, entry.item):
        assert storage_document(read) == future
        assert type(storage_document(read)["fraction"]) is float
    raw = _raw(dynamodb, pool_pk(PRACTICE), pool_item_sort_key(item.id))["item"]["M"]
    assert raw["reviewScore"] == {"N": "0.25"}
    assert raw["big"] == {"N": str(2**53)}
    assert raw["held"] == {"NULL": True}
    assert raw["tenth"] == {"N": "0.1"}
    assert raw["tiny"] == {"N": "1E-130"}


@pytest.mark.parametrize(
    "value",
    [
        {"SS": ["a", "b"]},
        {"NS": ["1", "2"]},
        {"B": b"\x00"},
        {"N": "1.00000000000000000001"},
    ],
    ids=["string set", "number set", "binary", "a number no float holds"],
)
def test_a_value_no_release_writes_in_a_document_never_fails_a_pool_read(
    repo: DynamoRepository,
    dynamodb: DynamoDBClient,
    value: dict[str, Any],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Codex, verification: a string set in one shared pool page descriptor made every
    learner's round start fail with a 500. Documents hold JSON values only, which is all
    any release's storage dump writes in one, so such a value comes only from a release
    that broke that rule, or a hand edit. Now the pool read holds that descriptor back
    from what is served (no learner's round could be written holding it: it reads as
    unverified, test_a_descriptor_held_back_still_claims_its_template) and logs the
    count; the item's own record still reads, keeping the value as read; nothing is
    rewritten."""
    items = [_future_item(random.Random(SEED), n)[0] for n in range(3)]
    for n, item in enumerate(items):
        repo.add_pool_item(PRACTICE, SCENARIOS[n], item)
    page = _key(pool_pk(PRACTICE), pool_page_sort_key(0))
    record = _key(pool_pk(PRACTICE), pool_item_sort_key(items[0].id))
    for key, path, names in (
        (page, "#items[0].#newer", {"#items": "items", "#newer": "newer"}),
        (record, "#item.#newer", {"#item": "item", "#newer": "newer"}),
    ):
        dynamodb.update_item(
            TableName=TABLE,
            Key=key,
            UpdateExpression=f"SET {path} = :v",
            ExpressionAttributeNames=names,
            ExpressionAttributeValues={":v": value},
        )
    before = _scan_all(dynamodb)
    with caplog.at_level("ERROR"):
        read = repo.get_pool(PRACTICE).items
    assert [i.id for i in read] == [i.id for i in items]
    assert read[0].checked is None  # held: never served
    assert [i.checked for i in read[1:]] == [i.checked for i in items[1:]]
    assert POOL_ITEMS_UNWRITABLE in caplog.text
    entry = repo.get_pool_entry(PRACTICE, items[0].id)
    assert entry is not None
    assert "newer" in unknown_fields(entry.item)
    with pytest.raises(UnsupportedStoredValueError):
        storage_document(entry.item)
    assert _scan_all(dynamodb) == before


def test_a_descriptor_held_back_still_claims_its_template(
    repo: DynamoRepository, dynamodb: DynamoDBClient, caplog: pytest.LogCaptureFixture
) -> None:
    """Codex, round three: leaving such a descriptor out of the pool as read also hid its
    template's claim from refill planning, so the template looked free, a replacement was
    charged and generated, and its publication was refused as a duplicate, on every fill.
    Held back as unverified, it is never served but still claims its template, at the
    generation it holds, and each pool read reports it once, with the count."""
    scenario = SCENARIOS[0]
    template = demo_template(scenario)
    repo.add_pool_item(PRACTICE, scenario, pool_item(scenario, template, PRACTICE))
    assert item_state(repo.get_pool(PRACTICE).items[0]) is ItemState.LIVE
    dynamodb.update_item(
        TableName=TABLE,
        Key=_key(pool_pk(PRACTICE), pool_page_sort_key(0)),
        UpdateExpression="SET #items[0].#newer = :v",
        ExpressionAttributeNames={"#items": "items", "#newer": "newer"},
        ExpressionAttributeValues={":v": {"SS": ["a", "b"]}},
    )
    with caplog.at_level("ERROR"):
        snapshot = repo.get_pool(PRACTICE)
    (held,) = snapshot.items
    assert snapshot.count == 1
    assert item_state(held) is ItemState.UNVERIFIED  # never served, never replaced
    assert template in unavailable_templates(snapshot.items, ())
    assert claim_generation(snapshot.items, template) == 1
    (record,) = [r for r in caplog.records if r.getMessage() == POOL_ITEMS_UNWRITABLE]
    assert record.__dict__["pool_items_unwritable"] == 1


def _scan_all(dynamodb: DynamoDBClient) -> list[dict[str, Any]]:
    return sorted(
        dynamodb.scan(TableName=TABLE)["Items"], key=lambda i: (i["pk"]["S"], i["sk"]["S"])
    )


def test_an_item_attribute_of_any_type_beside_this_releases_survives_its_writes(
    repo: DynamoRepository, dynamodb: DynamoDBClient
) -> None:
    """Attributes on the item itself (not in a document) are never read into a model, so
    they survive this release's updates exactly, whatever their DynamoDB type."""
    newer: dict[str, Any] = {
        "strings": {"SS": ["a", "b"]},
        "numbers": {"NS": ["1", "2.5"]},
        "blob": {"B": b"\x00\xff"},
        "precise": {"N": "1.00000000000000000001"},
    }
    repo.save_learner(USER, LearnerWrite(state=ln.LearnerState(version=1), expected_version=0))
    dynamodb.update_item(
        TableName=TABLE,
        Key=_key(f"USER#{USER}", PROGRESSION_SK),
        UpdateExpression="SET " + ", ".join(f"#{n} = :{n}" for n in newer),
        ExpressionAttributeNames={f"#{n}": n for n in newer},
        ExpressionAttributeValues={f":{n}": v for n, v in newer.items()},
    )
    state = repo.get_learner(USER)
    repo.save_learner(
        USER, LearnerWrite(state=state.model_copy(update={"version": 2}), expected_version=1)
    )
    stored = _raw(dynamodb, f"USER#{USER}", PROGRESSION_SK)
    assert {n: stored[n] for n in newer} == newer


def test_parking_and_adoption_keep_unknown_fields_and_other_attributes(
    repo: DynamoRepository, dynamodb: DynamoDBClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    rng = random.Random(SEED)
    item, future = _future_item(rng, 1)
    with monkeypatch.context() as patch:
        patch.setattr(repo, "_publish", lambda *_args: None)
        repo.add_pool_item(PRACTICE, SCENARIOS[1], item)
    (parked,) = repo._parked(PRACTICE)
    assert storage_document(parked) == future
    record_key = (pool_pk(PRACTICE), pool_item_sort_key(item.id))
    claim_key = (pool_pk(PRACTICE), pool_template_sort_key(item.template_id))
    _add_attribute(dynamodb, *record_key, "reviewedBy")
    _add_attribute(dynamodb, *claim_key, "claimNote")
    record_before = _raw(dynamodb, *record_key)
    assert repo.adopt_parked(PRACTICE) == 1
    assert _raw(dynamodb, *record_key) == record_before  # adoption changes nothing of it
    assert "claimNote" in _raw(dynamodb, *claim_key)
    assert _raw(dynamodb, *claim_key)["indexed"] == {"BOOL": True}
    (paged,) = repo.get_pool(PRACTICE).items
    assert storage_document(paged) == future
    assert "items" not in _raw(dynamodb, pool_pk(PRACTICE), POOL_PARKED_SK)


def test_revalidation_writes_its_judgement_beside_unknown_fields(
    repo: DynamoRepository, dynamodb: DynamoDBClient
) -> None:
    """The backfill's partial updates set the judgement's fields only: every other field of
    the page entry and of the record, known or not, stays."""
    rng = random.Random(SEED)
    item, future = _future_item(rng, 2)
    unjudged = item.model_copy(update={"checked": None})
    repo.add_pool_item(PRACTICE, SCENARIOS[2], unjudged)
    _add_attribute(dynamodb, pool_pk(PRACTICE), pool_page_sort_key(0), "pageNote")
    done = repo.revalidate_pool(PRACTICE)
    assert done.checked == 1
    (paged,) = repo.get_pool(PRACTICE).items
    entry = repo.get_pool_entry(PRACTICE, item.id)
    assert entry is not None
    unknown = {k: v for k, v in future.items() if k not in PoolItem.model_fields}
    unknown = {k: v for k, v in unknown.items() if k != "templateId"}
    for judged in (paged, entry.item):
        document = storage_document(judged)
        assert {k: document[k] for k in unknown} == unknown
        assert judged.checked is not None
    assert "pageNote" in _raw(dynamodb, pool_pk(PRACTICE), pool_page_sort_key(0))


def test_reservations_keep_unknown_fields_through_reserve_publish_and_release(
    repo: DynamoRepository, dynamodb: DynamoDBClient
) -> None:
    rng = random.Random(SEED)
    newer, future = _future(
        Reservation(
            template_id="tpl-newer",
            verdict=Verdict.PHISHING,
            channel=ScenarioType.EMAIL,
            tier=1,
            token="newer",
            expires_at=NOW + timedelta(minutes=5),
        ),
        rng,
    )
    assert repo.reserve_fill(PRACTICE, newer, 0, NOW)
    mine = Reservation(
        template_id="tpl-mine",
        verdict=Verdict.LEGITIMATE,
        channel=ScenarioType.WEB,
        tier=2,
        token="mine",
        expires_at=NOW + timedelta(minutes=5),
    )
    assert repo.reserve_fill(PRACTICE, mine, 1, NOW)
    item, _ = _future_item(rng, 4)
    repo.add_pool_item(PRACTICE, SCENARIOS[4], item, "mine")
    repo.release_fill(PRACTICE, "absent", NOW)
    (kept,) = repo.get_pool(PRACTICE).reserved
    assert storage_document(kept) == future
    pending = json.loads(_raw(dynamodb, pool_pk(PRACTICE), POOL_INDEX_SK)["pending"]["S"])
    assert pending == [future]


def test_an_audio_claim_taken_over_keeps_other_attributes(
    repo: DynamoRepository, dynamodb: DynamoDBClient
) -> None:
    assert repo.claim_audio(USER, "s-1", "first", NOW, NOW + timedelta(seconds=30))
    _add_attribute(dynamodb, f"USER#{USER}", audio_claim_sort_key("s-1"), "voice")
    later = NOW + timedelta(minutes=1)
    assert repo.claim_audio(USER, "s-1", "second", later, later + timedelta(seconds=30))
    item = _raw(dynamodb, f"USER#{USER}", audio_claim_sort_key("s-1"))
    assert item["claimedBy"] == {"S": "second"}
    assert "voice" in item


# Size


def _size(value: Any) -> int:
    """An attribute value's size as DynamoDB counts it toward the 400 KB item limit
    (Amazon DynamoDB Developer Guide, Item sizes): a string its UTF-8 bytes, a number
    about one byte per two significant digits plus one, a boolean or null one byte, and a
    list or map 3 bytes, plus 1 byte per element, plus its elements (a map's names too)."""
    ((kind, inner),) = value.items()
    size: int
    match kind:
        case "S":
            size = len(inner.encode())
        case "N":
            digits = inner.lstrip("-").replace(".", "").lstrip("0") or "0"
            size = math.ceil(len(digits) / 2) + 1 + inner.startswith("-")
        case "BOOL" | "NULL":
            size = 1
        case "L":
            size = 3 + sum(1 + _size(v) for v in inner)
        case "M":
            size = 3 + sum(1 + len(k.encode()) + _size(v) for k, v in inner.items())
        case _:
            raise AssertionError(kind)
    return size


ITEM_LIMIT = 400 * 1024


def test_tolerance_adds_nothing_to_what_this_release_stores_and_the_page_has_room() -> None:
    """Keeping unknown fields costs no bytes of its own: a record without them is stored
    exactly as before, so every pinned worst case (tests/adapters/test_progression_store.py)
    is unchanged. A release that adds a stored field grows those cases itself and must keep
    them under DynamoDB's 400 KB (409,600 bytes) item limit. The tightest is a pool index
    page: a full page of the largest descriptors, every field set, sized as DynamoDB sizes
    it, leaves about 179 bytes per descriptor, so a release that adds descriptor fields
    larger than that needs a new page layout first: readers compute a page's key from the
    count (count // POOL_PAGE), so the page size cannot change in place
    (docs/architecture.md, Data model)."""
    largest = PoolItem(
        id="x" * 64,
        template_id="tpl-" + "f" * 24,
        channel=ScenarioType.EMAIL,
        answer=Verdict.LEGITIMATE,
        tier=3,
        categories=tuple(IndicatorCategory),
        use=ItemUse.ASSESSMENT,
        organization="o" * 32,
        generation=99,
        checked="c" * 16,
        premise="p" * 16,
        rejected="r" * 32,
    )
    assert storage_json(largest) == largest.model_dump_json()
    entry = _serializer.serialize(_dynamo(storage_document(largest)))
    page = (
        len(PARTITION_KEY)
        + _size({"S": pool_pk(ItemUse.ASSESSMENT)})
        + len(SORT_KEY)
        + _size({"S": pool_page_sort_key(999)})
        + len("items")
        + _size({"L": [entry] * POOL_PAGE})
    )
    assert page < ITEM_LIMIT
    headroom_per_descriptor = (ITEM_LIMIT - page) // POOL_PAGE
    assert 150 < headroom_per_descriptor < 200
