"""Stored records survive a rollback (phishai.domain.stored, docs/architecture.md, Stored
records): every model the table stores reads fields it does not know and writes them back,
at every depth, through every event that rewrites it; nothing it does not know reaches any
other dump; and a record whose meaning is newer than this release is not acted on.

The persisted models are enumerated from the DynamoDB adapter itself
(tests/stored_records.py), so a stored model cannot opt out by accident: one that forbids
or drops unknown fields fails here. The adapter's own write paths are tested on moto in
tests/adapters/test_stored_round_trip.py.
"""

import json
import random
from collections.abc import Iterator, Mapping
from typing import Any

import pytest
from pydantic import BaseModel, ValidationError

from phishai.api.app import _dump
from phishai.domain.progression import learner as ln
from phishai.domain.progression.days import DayMark
from phishai.domain.progression.items import PoolItem
from phishai.domain.progression.views import AnswerRecordView, ModuleEventRecordView
from phishai.domain.progression.xp import DayLedger
from phishai.domain.stored import (
    READER_LEVEL,
    STORAGE_CONTEXT,
    StoredModel,
    StoredRecord,
    StoredRecordTooNewError,
    require_actionable,
    storage_document,
    storage_json,
)
from tests.stored_records import (
    Json,
    instances,
    learner_steps,
    marked,
    persisted_models,
    persisted_roots,
    pin_closure_models,
    sample_records,
    tolerant_models,
    with_unknown_fields,
)
from tests.unit.progression.factories import item
from tests.unit.test_compatibility_probe import _records

# Cases per record of the property tests; the generator is seeded so a failure reproduces.
CASES = 3
SEED = 20261126


def _names(models: frozenset[type[BaseModel]]) -> set[str]:
    return {m.__name__ for m in models}


def test_the_adapter_persists_exactly_these_models() -> None:
    """The roots the table stores (docs/architecture.md, Data model). A new one is found
    here as soon as the adapter imports it, and must then pass every test below."""
    assert _names(persisted_roots()) == {
        "Scenario",
        "Attempt",
        "LearnerProfile",
        "LearnerState",
        "ClosedRecord",
        "AnswerEntry",
        "ModuleEvent",
        "PoolItem",
        "Reservation",
    }


@pytest.mark.parametrize("model", sorted(tolerant_models(), key=str), ids=str)
def test_every_persisted_model_tolerates_and_keeps_unknown_fields(model: type[BaseModel]) -> None:
    """Derived from StoredModel, its config and its serializer not overridden: no stored
    model opts out, deliberately or not."""
    assert issubclass(model, StoredModel), f"{model.__qualname__} must derive from StoredModel"
    assert model.model_config.get("extra") == "allow"
    serializers = model.__pydantic_decorators__.model_serializers
    assert set(serializers) == {"_unknown_fields_only_to_storage"}
    assert serializers["_unknown_fields_only_to_storage"].func is (
        StoredModel.__pydantic_decorators__.model_serializers[
            "_unknown_fields_only_to_storage"
        ].func
    )


def test_only_the_models_inside_the_content_rules_pin_stay_strict() -> None:
    """The stored scenario and the legacy learner profile live in modules the content-rules
    fingerprint covers (phishai.domain.content_rules): changing them moves the pin and
    leaves the practice pool unverified until the owner's backfill, so they become tolerant
    in the release that moves the pin anyway (docs/architecture.md, Stored records). This
    list may only shrink."""
    strict = {m for m in persisted_models() if not issubclass(m, StoredModel)}
    assert strict == set(pin_closure_models())
    assert _names(pin_closure_models()) == {
        "Scenario",
        "EmailContent",
        "VoiceContent",
        "WebContent",
        "RedFlag",
        "ScenarioOrganization",
        "LearnerProfile",
        "TypeProgress",
        "IndicatorStats",
        "AttemptRecord",
    }


def test_the_samples_hold_every_tolerant_model() -> None:
    held = {type(i) for r in sample_records() for i in instances(r)}
    assert tolerant_models() <= held, _names(tolerant_models() - held)


def _cases() -> Iterator[tuple[str, BaseModel, random.Random]]:
    rng = random.Random(SEED)
    for n, record in enumerate(sample_records()):
        for case in range(CASES):
            yield f"{type(record).__name__}#{n}.{case}", record, rng


def test_unknown_fields_survive_a_read_and_a_write_at_every_depth() -> None:
    """Arbitrary unknown fields, scalars and nested objects, on every model object of every
    sample record, survive reading and writing back, as JSON text and as a document; the
    dumps that are not storage show exactly what the record shows without them."""
    for name, record, rng in _cases():
        stored, future = with_unknown_fields(record, rng)
        parsed = type(record).model_validate_json(json.dumps(future))
        assert json.loads(storage_json(parsed)) == future, name
        assert storage_document(parsed) == future, name
        assert type(record).model_validate(future) == parsed, name
        assert parsed.model_dump(mode="json") == record.model_dump(mode="json"), name
        assert json.loads(parsed.model_dump_json()) == stored, name


def test_a_null_a_newer_release_wrote_survives_a_dump_that_leaves_nulls_out() -> None:
    attempt = next(r for r in sample_records() if type(r).__name__ == "Attempt")
    future = storage_document(attempt) | {"reviewedAt": None, "reviewer": "x"}
    parsed = type(attempt).model_validate(future)
    assert storage_document(parsed, exclude_none=True) == future
    assert "reviewedAt" not in parsed.model_dump(exclude_none=True)


def test_known_fields_are_still_validated() -> None:
    """Tolerance is for fields this release does not know. One it knows is validated as
    before: a wrong type, or a value its enum does not have, is refused (a newer release
    adds values to a stored enum only in two releases, docs/architecture.md)."""
    state = next(r for r in sample_records() if isinstance(r, ln.LearnerState))
    document = storage_document(state)
    with pytest.raises(ValidationError):
        ln.LearnerState.model_validate(document | {"totalXp": "lots"})
    with pytest.raises(ValidationError):
        ln.LearnerState.model_validate(document | {"timeZone": ""})
    descriptor = storage_document(item("x"))
    with pytest.raises(ValidationError):
        PoolItem.model_validate(descriptor | {"channel": "sms"})


def test_this_release_stores_a_record_exactly_as_the_one_before_it() -> None:
    """Records without unknown fields are stored byte for byte as before (the marker at 0
    is left out), so rolling back from this release loses nothing either."""
    for record in _records():
        model = ln.LearnerState if record["model"].endswith(":LearnerState") else ln.ClosedRecord
        parsed = model.model_validate_json(json.dumps(record["stored"]))
        assert storage_json(parsed) == parsed.model_dump_json()
        assert json.loads(storage_json(parsed)) == record["stored"]
        assert "minReader" not in storage_json(parsed)


# Every event that rewrites the learner keeps the unknown fields of what it changes.


def _identity(model: BaseModel) -> object:
    """What makes an object the same one before and after an event, for the objects an
    event replaces whole by design: a learner day (a new day's mark, and the ledger of
    bonuses and limits that starts afresh with it) and a round. Every other object an event
    changes is the same object, changed."""
    match model:
        case ln.OpenRound():
            return model.round.id
        case DayMark():
            return model.day
        case DayLedger():
            return model.day.day if model.day else None
    return None


def _element_key(model: object, index: int) -> str:
    for name in ("id", "item_id"):
        if isinstance(model, BaseModel) and name in type(model).model_fields:
            return f"[{getattr(model, name)}]"
    inner = getattr(model, "item", None)
    if isinstance(inner, BaseModel) and "id" in type(inner).model_fields:
        return f"[{inner.__dict__['id']}]"
    return f"[#{index}]"


def _paths(value: object, document: Json, at: str = "") -> Iterator[tuple[str, BaseModel, Json]]:
    """Each model object with its path, list elements by their id where they have one."""
    if isinstance(value, BaseModel):
        yield at or "/", value, document
        for name, field in type(value).model_fields.items():
            alias = field.alias or name
            if not field.exclude and alias in document:
                yield from _paths(getattr(value, name), document[alias], f"{at}/{alias}")
    elif isinstance(value, Mapping):
        for key, inner in value.items():
            text = getattr(key, "value", str(key))
            yield from _paths(inner, document[text], f"{at}/{text}")
    elif isinstance(value, tuple | list):
        for n, (inner, part) in enumerate(zip(value, document, strict=True)):
            yield from _paths(inner, part, f"{at}{_element_key(inner, n)}")


def _marks(state: ln.LearnerState) -> dict[str, tuple[str, object, Any]]:
    document = storage_document(state)
    return {
        path: (type(model).__name__, _identity(model), node.get("futureMark"))
        for path, model, node in _paths(state, document)
    }


def test_every_event_keeps_the_unknown_fields_of_what_it_changes() -> None:
    """Before each event of a learner's play, every model object in the stored state gets a
    unique unknown field; after it, every object still there (same path, same identity)
    has its own. An event that rebuilt an object from its known fields would drop what a
    newer release recorded on it, and be named here."""
    state = ln.LearnerState()
    lost: list[str] = []
    for step in learner_steps():
        future = ln.LearnerState.model_validate(marked(state))
        before = _marks(future)
        after = _marks(step.apply(future).drained()[0])
        for path, (kind, identity, mark) in before.items():
            now = after.get(path)
            if now is None or now[:2] != (kind, identity):
                continue  # gone, or replaced whole
            if now[2] != mark:
                lost.append(f"{step.name}: {kind} at {path}")
        state = step.apply(state).drained()[0]
    assert not lost, "\n".join(lost)


def test_a_closed_round_keeps_what_its_open_round_carried() -> None:
    state = next(
        s for s in (r for r in sample_records() if isinstance(r, ln.LearnerState)) if s.open_round
    )
    future = ln.LearnerState.model_validate(marked(state))
    assert future.open_round is not None
    _, closed = ln.close_open_round(future, future.open_round.round.expires_at)
    assert closed is not None
    document = storage_document(closed)
    assert document["round"]["futureMark"]
    assert all(a["futureMark"] for a in document["answers"].values())
    assert all(i["item"]["futureMark"] for i in document["round"]["items"])


# Nothing unknown reaches a client.


def test_no_unknown_field_reaches_a_response_dump() -> None:
    """Responses are dumped by the API's one serializer (phishai.api.app._dump), with no
    storage context: unknown fields on any stored model nested in a response stay out."""
    rng = random.Random(SEED)
    for record in sample_records():
        _, future = with_unknown_fields(record, rng, prefix="secretFuture")
        parsed = type(record).model_validate(future)
        assert "secretFuture" not in json.dumps(_dump(parsed))
        assert "secretFuture" not in parsed.model_dump_json()
        assert "secretFuture" in json.dumps(parsed.model_dump(mode="json", context=STORAGE_CONTEXT))


@pytest.mark.parametrize("view", [AnswerRecordView, ModuleEventRecordView])
def test_response_models_built_on_stored_ones_stay_strict(view: type[BaseModel]) -> None:
    """The records export returns log entries as their own response models: those refuse
    a field the contract does not have, as every response model does."""
    assert view.model_config.get("extra") == "forbid"


# The marker: a record whose meaning is newer than this release is not acted on.


def test_the_marker_is_left_out_until_a_newer_release_sets_it() -> None:
    assert issubclass(ln.LearnerState, StoredRecord)
    assert issubclass(PoolItem, StoredRecord)
    assert "minReader" not in storage_json(ln.LearnerState())
    newer = ln.LearnerState.model_validate({"minReader": READER_LEVEL + 1, "revisits": {}})
    assert json.loads(storage_json(newer))["minReader"] == READER_LEVEL + 1
    assert not newer.actionable
    assert ln.LearnerState.model_validate({"minReader": READER_LEVEL}).actionable


def test_a_learner_too_new_for_this_release_is_refused_before_anything_changes() -> None:
    newer = ln.LearnerState.model_validate({"minReader": READER_LEVEL + 1})
    with pytest.raises(StoredRecordTooNewError) as raised:
        require_actionable(newer, "learner")
    assert (raised.value.kind, raised.value.min_reader) == ("learner", READER_LEVEL + 1)
    assert raised.value.retry_after_seconds == 60
    require_actionable(ln.LearnerState(), "learner")


def test_the_marker_survives_every_event_of_this_release() -> None:
    """An older release that acts on a record keeps its marker (it never lowers it), so a
    newer release's meaning stays protected after the record is written again."""
    state = ln.LearnerState().model_copy(update={"min_reader": 2})
    for step in learner_steps():
        state = step.apply(state).drained()[0]
        assert state.min_reader == 2, step.name


def test_the_marker_is_validated() -> None:
    with pytest.raises(ValidationError):
        ln.LearnerState.model_validate({"minReader": -1})
