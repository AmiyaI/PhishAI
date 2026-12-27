"""Stored records survive a rollback (phishai.domain.stored, phishai.domain.persisted,
docs/architecture.md, Stored records): every model the table stores reads fields it does not
know and writes them back, at every depth, through every event that rewrites it; unknown
fields keep to their own namespace and come only from storage; a change names declared
fields and is validated; nothing unknown reaches any other dump; and no model reaches the
table without being registered.

The persisted models are the registry's (phishai.domain.persisted), and the adapter's every
read and write goes through its boundary, which refuses anything else; the scan below
checks that nothing that talks to DynamoDB dumps or validates a model another way. The
adapter's write paths are tested on moto in tests/adapters/test_stored_round_trip.py and
tests/adapters/test_stored_journey.py.
"""

import ast
import importlib
import importlib.util
import inspect
import json
import math
import random
import sys
import textwrap
from collections.abc import Callable, Iterator, Mapping
from decimal import Decimal
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from pydantic import BaseModel, ValidationError

from phishai.api.app import _dump
from phishai.domain import persisted
from phishai.domain.models import Scenario
from phishai.domain.persisted import (
    NotPersistedError,
    json_only,
    read_document,
    read_json,
    storage_document,
    storage_json,
)
from phishai.domain.profile import LearnerProfile
from phishai.domain.progression import learner as ln
from phishai.domain.progression.days import DayMark
from phishai.domain.progression.items import PoolItem
from phishai.domain.progression.modules import History, ModuleRecord, record_answer
from phishai.domain.progression.skill import ChannelSkill
from phishai.domain.progression.views import AnswerRecordView, ModuleEventRecordView
from phishai.domain.progression.xp import DayLedger
from phishai.domain.stored import (
    STORAGE_CONTEXT,
    StoredModel,
    UnsupportedStoredValueError,
    revised,
    unknown_fields,
)
from tests.stored_instances import instances
from tests.stored_records import (
    Json,
    learner_steps,
    marked,
    model_nodes,
    persisted_models,
    persisted_roots,
    pin_closure_models,
    sample_records,
    tolerant_models,
    with_python_names,
    with_unknown_fields,
)
from tests.unit.progression.factories import PHISHING, T0, item
from tests.unit.test_compatibility_probe import _records

# Cases per record of the property tests; the generator is seeded so a failure reproduces.
CASES = 3
SEED = 20261126
SRC = Path(__file__).resolve().parents[2] / "src" / "phishai"
SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"


def _names(models: frozenset[type[BaseModel]]) -> set[str]:
    return {m.__name__ for m in models}


def _read(model: BaseModel, document: dict[str, Json]) -> BaseModel:
    return read_document(type(model), document)


# The registry and the boundary


def test_the_registry_holds_exactly_these_roots() -> None:
    """The roots the table stores (docs/architecture.md, Data model). A new one joins the
    registry before the adapter can store it (the boundary refuses it otherwise), and must
    then pass every test below."""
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
        "OrganizationRecord",
        "UserB2BRecord",
        "OrgInviteRecord",
        "CertificateRecord",
        "BillingEventRecord",
    }
    assert set(persisted.STRICT) == {Scenario, LearnerProfile}
    assert len(persisted_models()) == 56
    assert len(tolerant_models()) == 46


@pytest.mark.parametrize("model", sorted(tolerant_models(), key=str), ids=str)
def test_every_persisted_model_tolerates_and_keeps_unknown_fields(model: type[BaseModel]) -> None:
    """Derived from StoredModel, its config, serializer, validator and copy not overridden:
    no stored model opts out, deliberately or not."""
    assert issubclass(model, StoredModel), f"{model.__qualname__} must derive from StoredModel"
    assert model.model_config.get("extra") == "allow"
    decorators = model.__pydantic_decorators__
    base = StoredModel.__pydantic_decorators__
    assert set(decorators.model_serializers) == {"_unknown_fields_only_to_storage"}
    assert (
        decorators.model_serializers["_unknown_fields_only_to_storage"].func
        is base.model_serializers["_unknown_fields_only_to_storage"].func
    )
    validator = decorators.model_validators["_unknown_fields_only_from_storage"].func
    original = base.model_validators["_unknown_fields_only_from_storage"].func
    assert getattr(validator, "__func__", validator) is getattr(original, "__func__", original)
    assert model.model_copy is StoredModel.model_copy


def test_only_the_models_inside_the_content_rules_pin_stay_strict() -> None:
    """The stored scenario and the legacy learner profile live in modules the content-rules
    fingerprint covers (phishai.domain.content_rules): changing them moves the pin and
    leaves the practice pool unverified until the owner's backfill, so they become tolerant
    in a release that moves the pin anyway (docs/architecture.md, Stored records). The
    release gate holds back a one-step addition to them. This list may only shrink."""
    strict = {m for m in persisted_models() if not issubclass(m, StoredModel)}
    assert strict == set(pin_closure_models()) == set(persisted.strict_models())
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


class _Unregistered(StoredModel):
    answered: int = 0


def _write_through_another_module() -> str:
    """A model reached by a module-qualified name in a function-local import."""
    from phishai.domain.progression import views  # noqa: PLC0415

    return storage_json(views.AnswerRecordView.model_construct())  # type: ignore[call-arg]


@pytest.mark.parametrize(
    "write",
    [
        pytest.param(lambda: storage_json(_Unregistered()), id="a new model"),
        pytest.param(lambda: storage_document(_Unregistered()), id="as a document"),
        pytest.param(lambda: read_json(_Unregistered, "{}"), id="read"),
    ],
)
def test_the_boundary_refuses_a_model_that_is_not_registered(write: Any) -> None:
    with pytest.raises(NotPersistedError, match="not a stored model"):
        write()


def test_the_boundary_refuses_a_model_reached_through_a_module_and_a_local_import() -> None:
    with pytest.raises(NotPersistedError, match="AnswerRecordView"):
        _write_through_another_module()


class _StrictInside(StoredModel):
    profile: Scenario | None = None
    other: AnswerRecordView | None = None


def test_the_boundary_refuses_a_registered_root_holding_a_model_neither_tolerant_nor_strict(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(persisted, "TOLERANT", (*persisted.TOLERANT, _StrictInside))
    persisted.persisted_models.cache_clear()
    persisted._require.cache_clear()
    try:
        with pytest.raises(NotPersistedError, match="AnswerRecordView"):
            storage_json(_StrictInside())
        assert not persisted.is_tolerant(AnswerRecordView)
    finally:
        persisted.persisted_models.cache_clear()
        persisted._require.cache_clear()


# Nothing that talks to DynamoDB dumps or validates a model except through the boundary.

_MODEL_CALLS = frozenset(
    {
        "model_dump",
        "model_dump_json",
        "model_validate",
        "model_validate_json",
        "dump_json",
        "dump_python",
        "validate_json",
        "validate_python",
        "validate_strings",
    }
)


def model_calls(source: str) -> list[str]:
    """The model serialization calls in a module's source: any `.model_dump(` and the like,
    whatever the receiver (a module-qualified class, a local import), and TypeAdapter."""
    found: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Call):
            function = node.func
            name = function.attr if isinstance(function, ast.Attribute) else None
            if isinstance(function, ast.Name):
                name = function.id
            if name in _MODEL_CALLS or name == "TypeAdapter":
                found.append(f"line {node.lineno}: {name}")
    return found


def _talks_to_dynamodb(source: str) -> bool:
    """Imports a DynamoDB module (boto3's, its types or the adapter) or names the service."""
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import) and any("dynamodb" in a.name for a in node.names):
            return True
        if isinstance(node, ast.ImportFrom) and "dynamodb" in (node.module or ""):
            return True
        if isinstance(node, ast.Constant) and node.value == "dynamodb":
            return True
    return False


_BOUNDARY = frozenset({"phishai.domain.persisted", "phishai.domain.stored"})


def imported_helpers(source: str) -> Iterator[tuple[str, object]]:
    """The functions and classes of ours a module names from another module of ours (by a
    from-import, or as an attribute of a module it imports), the boundary's excepted: a
    helper that dumps a model for the adapter lives in one of them."""
    tree = ast.parse(source)
    modules: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("phishai"):
            module = importlib.import_module(str(node.module))
            for alias in node.names:
                value = getattr(module, alias.name, None)
                if isinstance(value, ModuleType):
                    modules[alias.asname or alias.name] = value.__name__
                elif value is not None:
                    yield f"{node.module}.{alias.name}", value
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.startswith("phishai"):
                    modules[alias.asname or alias.name] = alias.name
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and node.value.id in modules
        ):
            value = getattr(importlib.import_module(modules[node.value.id]), node.attr, None)
            if value is not None:
                yield f"{modules[node.value.id]}.{node.attr}", value


def helper_calls(source: str) -> list[str]:
    """The model serialization calls in the functions and classes of ours a module
    imports, outside the boundary (one level: what the adapter calls directly)."""
    found: list[str] = []
    for name, value in dict(imported_helpers(source)).items():
        if not (inspect.isfunction(value) or inspect.isclass(value)):
            continue
        module = getattr(value, "__module__", "")
        if not module.startswith("phishai") or module in _BOUNDARY:
            continue
        if inspect.isclass(value) and issubclass(value, BaseModel):
            continue  # a model: its own validators, never a dump for the table
        found += [
            f"{name} {call}" for call in model_calls(textwrap.dedent(inspect.getsource(value)))
        ]
    return found


def storage_context_uses(source: str) -> list[str]:
    """Any use of the storage context: only the boundary dumps or reads with it."""
    return [
        f"line {node.lineno}"
        for node in ast.walk(ast.parse(source))
        if (isinstance(node, ast.Name | ast.Attribute) and "STORAGE_CONTEXT" in ast.unparse(node))
        or (isinstance(node, ast.Constant) and node.value == "phishai.storage")
    ]


def test_nothing_that_talks_to_dynamodb_serializes_a_model_but_the_boundary() -> None:
    """Every module of the backend and its scripts that names DynamoDB reads and writes
    stored models only through phishai.domain.persisted, which checks the registry: no
    pydantic dump or validation in it, nor, for an adapter (the only code that writes to
    the table), in a function or class of ours it calls directly; and no module but the
    boundary reads or dumps in the storage context.

    What this cannot see, and is convention held by review and by the moto tests
    (tests/adapters/): a document assembled by hand from a model's attributes (the
    adapter does that, on purpose, for a pool judgement's four attributes), a helper
    reached through another helper, and a write of a model reached through an object."""
    found: list[str] = []
    for path in sorted([*SRC.rglob("*.py"), *SCRIPTS.rglob("*.py")]):
        if path.name in ("persisted.py", "stored.py"):
            continue
        source = path.read_text(encoding="utf-8")
        found += [f"{path.name} storage context at {at}" for at in storage_context_uses(source)]
        if _talks_to_dynamodb(source):
            found += [f"{path.name} {call}" for call in model_calls(source)]
            if path.parent.name == "adapters":  # what writes to the table, not what wires it
                found += [f"{path.name} calls {call}" for call in helper_calls(source)]
    assert not found, "\n".join(found)


_HELPER = """def document(model):
    return model.model_dump(mode="json")


class Codec:
    @staticmethod
    def text(model):
        return model.model_dump_json()
"""


@pytest.mark.parametrize(
    "imports",
    [
        "from phishai.probe_helpers import document\n",
        "from phishai.probe_helpers import Codec\n",
        "import phishai.probe_helpers as helpers\nx = helpers.document\n",
    ],
    ids=["a function", "a class", "a module's attribute"],
)
def test_the_scan_finds_a_dump_helper_outside_the_adapter(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, imports: str
) -> None:
    """Codex, verification: a helper that calls model_dump() in a module that does not
    name DynamoDB, called by the adapter, was not flagged."""
    path = tmp_path / "probe_helpers.py"
    path.write_text(_HELPER)
    spec = importlib.util.spec_from_file_location("phishai.probe_helpers", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, "phishai.probe_helpers", module)
    spec.loader.exec_module(module)
    source = "from mypy_boto3_dynamodb import DynamoDBClient\n" + imports
    assert _talks_to_dynamodb(source)
    assert helper_calls(source)
    clean = (
        "from mypy_boto3_dynamodb import DynamoDBClient\n"
        "from phishai.domain.persisted import storage_json\n"
    )
    assert helper_calls(clean) == []


def test_the_scan_finds_the_storage_context_outside_the_boundary() -> None:
    assert storage_context_uses("d = m.model_dump(context=stored.STORAGE_CONTEXT)\n")
    assert storage_context_uses('d = m.model_dump(context={"phishai.storage": True})\n')
    assert storage_context_uses("d = m.model_dump(mode='json')\n") == []


@pytest.mark.parametrize(
    ("source", "flagged"),
    [
        pytest.param(
            "import mypy_boto3_dynamodb\n"
            "import phishai.domain.progression.learner as ln\n"
            "def put(client): client.put_item(Item=ln.LearnerState().model_dump_json())\n",
            True,
            id="module-qualified reference",
        ),
        pytest.param(
            "from phishai.adapters.dynamodb import DynamoRepository\n"
            "def put(client):\n"
            "    from phishai.domain.progression.pool import Reservation\n"
            "    client.put_item(Item=Reservation.model_validate({}).model_dump())\n",
            True,
            id="function-local import",
        ),
        pytest.param(
            "from mypy_boto3_dynamodb import DynamoDBClient\n"
            "from pydantic import TypeAdapter\n"
            "ITEMS = TypeAdapter(list[int])\n",
            True,
            id="another adapter",
        ),
        pytest.param(
            "from phishai.domain.persisted import storage_json\n"
            "import boto3\n"
            "CLIENT = boto3.client('dynamodb')\n"
            "def put(client, state): client.put_item(Item=storage_json(state))\n",
            False,
            id="through the boundary",
        ),
    ],
)
def test_the_scan_finds_every_escape_route(source: str, *, flagged: bool) -> None:
    assert _talks_to_dynamodb(source)
    assert bool(model_calls(source)) is flagged


# Unknown fields at every depth, through a read and a write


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
        parsed = read_json(type(record), json.dumps(future))
        assert json.loads(storage_json(parsed)) == future, name
        assert storage_document(parsed) == future, name
        assert _read(record, future) == parsed, name
        assert parsed.model_dump(mode="json") == record.model_dump(mode="json"), name
        assert json.loads(parsed.model_dump_json()) == stored, name


def test_an_unknown_field_under_a_declared_fields_python_name_stays_in_its_own_namespace() -> None:
    """A stored document may hold `harderCorrect` and, from a newer release, an unknown
    `harder_correct`. Reads go by stored name only, so the unknown one never becomes, or
    overwrites, the declared one, and both come back as they were."""
    for record in sample_records():
        document = with_python_names(record)
        parsed = _read(record, document)
        assert parsed.model_dump(mode="json") == record.model_dump(mode="json")
        assert storage_document(parsed) == document
        assert json.loads(storage_json(parsed)) == document
    # Alone, the Python name is still an unknown field: never read as the declared one.
    alone = read_document(History, {"harder_correct": 5})
    assert (alone.harder_correct, dict(unknown_fields(alone))) == (0, {"harder_correct": 5})


def test_an_event_keeps_both_namespaces_apart() -> None:
    """Codex's reproduction: the module history of a learner's answer, and the channel
    skill, changed by an event over a document holding both names."""
    history = read_document(
        History, {"answered": 1, "correct": 1, "harderCorrect": 1, "harder_correct": {"n": 1}}
    )
    record = ModuleRecord(phishing_history=history)
    answered = record_answer(record, item("x", answer=PHISHING), correct=True, at=T0)
    stored = storage_document(answered.phishing_history)
    assert stored == {"answered": 2, "correct": 2, "harderCorrect": 1, "harder_correct": {"n": 1}}
    skill = read_document(
        ChannelSkill,
        {"rating": 1000.5, "uncertainty": 300.25, "lastPlayedAt": None, "last_played_at": "x"},
    )
    changed = revised(skill, rating=1010.5)
    assert storage_document(changed) == {
        "rating": 1010.5,
        "uncertainty": 300.25,
        "lastPlayedAt": None,
        "last_played_at": "x",
    }


def test_a_null_a_newer_release_wrote_survives_a_dump_that_leaves_nulls_out() -> None:
    attempt = next(r for r in sample_records() if type(r).__name__ == "Attempt")
    future = storage_document(attempt) | {"reviewedAt": None, "reviewer": "x"}
    parsed = _read(attempt, future)
    assert storage_document(parsed, exclude_none=True) == future
    assert "reviewedAt" not in parsed.model_dump(exclude_none=True)


def test_known_fields_are_still_validated() -> None:
    """Tolerance is for fields this release does not know. One it knows is validated as
    before: a wrong type, or a value its enum does not have, is refused (a new value ships
    in two releases, docs/architecture.md, Stored records)."""
    state = next(r for r in sample_records() if isinstance(r, ln.LearnerState))
    document = storage_document(state)
    with pytest.raises(ValidationError):
        read_document(ln.LearnerState, document | {"totalXp": "lots"})
    with pytest.raises(ValidationError):
        read_document(ln.LearnerState, document | {"timeZone": ""})
    descriptor = storage_document(item("x"))
    with pytest.raises(ValidationError):
        read_document(PoolItem, descriptor | {"channel": "sms"})


# Unknown fields come only from storage; a change names declared fields and is validated.


def test_a_model_built_outside_storage_refuses_a_name_it_does_not_declare() -> None:
    with pytest.raises(ValidationError, match="answred"):
        ln.ChannelTally(answred=1)  # type: ignore[call-arg]
    with pytest.raises(ValidationError, match="answred"):
        ln.ChannelTally.model_validate({"answred": 1})
    with pytest.raises(ValidationError, match="answred"):
        ln.ChannelTally.model_validate_json('{"answred": 1}')
    assert dict(unknown_fields(read_document(ln.ChannelTally, {"answred": 1}))) == {"answred": 1}


def test_a_change_to_an_undeclared_name_raises_and_stores_nothing() -> None:
    """Reviewer S2: a misspelled change would be stored forever, unseen."""
    tally = read_document(ln.ChannelTally, {"answered": 1, "newer": True})
    changes: list[Callable[[], object]] = [
        lambda: revised(tally, answerd=2),
        lambda: tally.model_copy(update={"answerd": 2}),
        lambda: revised(tally, newer=False),  # an unknown field is not changed by name
    ]
    for change in changes:
        with pytest.raises(TypeError, match="has no field"):
            change()
    with pytest.raises(TypeError, match="has no field"):
        revised(read_document(History, {}), harderCorrect=1)  # the stored name is not a field's


def test_a_change_is_validated_and_keeps_every_unknown_field() -> None:
    tally = read_document(ln.ChannelTally, {"answered": 1, "correct": 0, "newer": [1]})
    with pytest.raises(ValidationError):
        revised(tally, answered=-1)
    with pytest.raises(ValidationError):
        tally.model_copy(update={"answered": "many"})
    changed = tally.model_copy(update={"answered": 2})
    assert storage_document(changed) == {"answered": 2, "correct": 0, "newer": [1]}
    assert changed.model_copy() == changed
    assert storage_document(tally) == {"answered": 1, "correct": 0, "newer": [1]}


def test_this_release_stores_a_record_exactly_as_the_one_before_it() -> None:
    """Records without unknown fields are stored byte for byte as before, so rolling back
    from this release loses nothing either."""
    for record in _records():
        model = ln.LearnerState if record["model"].endswith(":LearnerState") else ln.ClosedRecord
        parsed = read_json(model, json.dumps(record["stored"]))
        assert storage_json(parsed) == parsed.model_dump_json()
        assert json.loads(storage_json(parsed)) == record["stored"]


# A value no stored document holds: kept on read, refused on write, never altered.

_UNWRITABLE = [{"a", "b"}, b"\x00", Decimal("1.00000000000000000001"), math.inf, (1, 2), object()]
_UNWRITABLE_IDS = ["set", "binary", "a number no float holds", "infinity", "tuple", "object"]


@pytest.mark.parametrize("value", _UNWRITABLE, ids=_UNWRITABLE_IDS)
def test_a_value_no_stored_document_holds_is_read_and_kept_but_never_written_back(
    value: Any,
) -> None:
    """Codex, verification: a set inside one shared pool descriptor made every round start
    fail on read. Now the read keeps it as read, in the unknown field, and nothing but a
    storage dump sees it; a storage dump of what holds it is refused, loudly, rather than
    writing it back as something else (a set as a list, a number as text)."""
    descriptor = storage_document(item("x")) | {"newer": {"deep": [value]}}
    parsed = read_document(PoolItem, descriptor)
    assert unknown_fields(parsed)["newer"] == {"deep": [value]}
    assert parsed.model_dump(mode="json") == storage_document(item("x"))
    assert not json_only(descriptor)
    with pytest.raises(UnsupportedStoredValueError, match=r"PoolItem\.newer\.deep\[0\]"):
        storage_document(parsed)
    with pytest.raises(UnsupportedStoredValueError, match=r"PoolItem\.newer"):
        storage_json(parsed)
    # Carried into a learner's round, it refuses that write too: the pool read leaves such
    # a descriptor out of what is served (tests/adapters/test_stored_round_trip.py).
    state = next(r for r in sample_records() if isinstance(r, ln.LearnerState) and r.open_round)
    assert state.open_round is not None
    served = state.open_round.round.items[0].model_copy(update={"item": parsed})
    round_ = state.open_round.round.model_copy(
        update={"items": (served, *state.open_round.round.items[1:])}
    )
    with pytest.raises(UnsupportedStoredValueError):
        storage_json(
            state.model_copy(
                update={"open_round": state.open_round.model_copy(update={"round": round_})}
            )
        )


def test_a_known_field_never_holds_a_value_no_stored_document_holds() -> None:
    descriptor = storage_document(item("x"))
    with pytest.raises(ValidationError):
        read_document(PoolItem, descriptor | {"tier": Decimal("1.00000000000000000001")})
    assert json_only(descriptor)


def test_a_document_keeps_every_json_number_a_release_stores() -> None:
    numbers = [0, -1, 2**64 + 1, 0.25, 5e-324, 1.7976931348623157e308, -0.0, 1041.4057359610226]
    descriptor = storage_document(item("x")) | {"newer": numbers}
    parsed = read_document(PoolItem, descriptor)
    written = storage_document(parsed)["newer"]
    assert written == numbers
    assert [type(n) for n in written] == [type(n) for n in numbers]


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


def _marks(state: ln.LearnerState, *keys: str) -> dict[str, tuple[str, object, Any]]:
    document = storage_document(state)
    return {
        path: (type(model).__name__, _identity(model), tuple(node.get(k) for k in keys))
        for path, model, node in _paths(state, document)
    }


def _python_name_marks(state: ln.LearnerState) -> tuple[dict[str, Json], tuple[str, ...]]:
    document = with_python_names(state)
    names = {k for _, node in model_nodes(state, document) for k in node if "_" in k}
    return document, tuple(sorted(names))


def test_every_event_keeps_the_unknown_fields_of_what_it_changes() -> None:
    """Before each event of a learner's play, every model object in the stored state gets a
    unique unknown field, and one under the Python name of each of its declared fields;
    after it, every object still there (same path, same identity) has them unchanged. An
    event that rebuilt an object from its known fields, or merged the namespaces, would
    drop or overwrite what a newer release recorded on it, and be named here."""
    state = ln.LearnerState()
    lost: list[str] = []
    for step in learner_steps():
        document, names = _python_name_marks(state)
        for _, node in model_nodes(state, document):
            node["futureMark"] = f"mark-{id(node)}"
        future = read_document(ln.LearnerState, document)
        keys = ("futureMark", *names)
        before = _marks(future, *keys)
        after_state = step.apply(future).drained()[0]
        after = _marks(after_state, *keys)
        for path, (kind, identity, mark) in before.items():
            now = after.get(path)
            if now is None or now[:2] != (kind, identity):
                continue  # gone, or replaced whole
            if now[2] != mark:
                lost.append(f"{step.name}: {kind} at {path}")
        assert after_state.model_dump(mode="json") == step.apply(state).drained()[0].model_dump(
            mode="json"
        ), step.name
        state = step.apply(state).drained()[0]
    assert not lost, "\n".join(lost)


def test_a_closed_round_keeps_what_its_open_round_carried() -> None:
    """Reviewer S1: the closed record continues the open round, so the open round's own
    unknown fields go with it, as do those of everything inside it; one under a name the
    closed record declares itself (`summary`) is left out, never read back as that field."""
    state = next(
        s for s in (r for r in sample_records() if isinstance(r, ln.LearnerState)) if s.open_round
    )
    document = marked(state)
    document["openRound"] |= {"roundNote": {"newer": True}, "summary": "not the summary"}
    future = read_document(ln.LearnerState, document)
    assert future.open_round is not None
    _, closed = ln.close_open_round(future, future.open_round.round.expires_at)
    assert closed is not None
    stored = storage_document(closed)
    assert stored["futureMark"] == document["openRound"]["futureMark"]
    assert stored["roundNote"] == {"newer": True}
    assert isinstance(stored["summary"], dict)
    assert stored["round"]["futureMark"]
    assert all(a["futureMark"] for a in stored["answers"].values())
    assert all(i["item"]["futureMark"] for i in stored["round"]["items"])
    assert read_json(ln.ClosedRecord, storage_json(closed)) == closed


# Nothing unknown reaches a client.


def test_no_unknown_field_reaches_a_response_dump() -> None:
    """Responses are dumped by the API's one serializer (phishai.api.app._dump), with no
    storage context: unknown fields on any stored model nested in a response stay out."""
    rng = random.Random(SEED)
    for record in sample_records():
        _, future = with_unknown_fields(record, rng, prefix="secretFuture")
        parsed = _read(record, future)
        assert "secretFuture" not in json.dumps(_dump(parsed))
        assert "secretFuture" not in parsed.model_dump_json()
        assert "secretFuture" in json.dumps(parsed.model_dump(mode="json", context=STORAGE_CONTEXT))


@pytest.mark.parametrize("view", [AnswerRecordView, ModuleEventRecordView])
def test_response_models_built_on_stored_ones_stay_strict(view: type[BaseModel]) -> None:
    """The records export returns log entries as their own response models: those refuse
    a field the contract does not have, as every response model does."""
    assert view.model_config.get("extra") == "forbid"
