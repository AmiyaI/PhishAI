"""The models the table stores, and the one boundary every read and write of them crosses
(docs/architecture.md, Stored records).

A model is persisted only when its root is registered here: tolerant (it derives from
phishai.domain.stored.StoredModel, and so does every model nested in it) or declared strict
with the reason. The DynamoDB adapter reads and writes stored models only through the
functions below, which refuse any model that is not registered, or that nests a model
that is neither tolerant nor declared strict (NotPersistedError), so a new stored model
cannot reach the table without joining this registry, and with it the guard tests and the
records the release gate probes. backend/tests/unit/test_stored_records.py checks that the
adapter dumps and validates models nowhere else.

Reads go by stored name only (a field's alias), so a field a newer release stored under a
name that happens to be a known field's Python name stays an unknown field, never that
field. Documents read from a DynamoDB map hold JSON values only, which is all any release's
storage dump writes there; anything else (a set, binary, a number no float holds exactly)
is refused, never altered (UnsupportedStoredValueError).
"""

import math
import typing
from collections.abc import Iterator, Mapping, Sequence
from enum import Enum
from functools import cache
from typing import Any

from pydantic import BaseModel, TypeAdapter

from phishai.domain.grading import Attempt
from phishai.domain.models import Scenario
from phishai.domain.profile import LearnerProfile
from phishai.domain.progression.items import PoolItem
from phishai.domain.progression.learner import ClosedRecord, LearnerState
from phishai.domain.progression.pool import Reservation
from phishai.domain.progression.records import AnswerEntry, ModuleEvent
from phishai.domain.stored import STORAGE_CONTEXT, Staged, StoredModel

# Every root the table stores whose models are tolerant (phishai.domain.stored).
TOLERANT: tuple[type[StoredModel], ...] = (
    LearnerState,
    ClosedRecord,
    AnswerEntry,
    ModuleEvent,
    PoolItem,
    Reservation,
    Attempt,
)

# Stored roots that still forbid fields they do not know, and why. Each is a follow-up: a
# release that adds a field to one is held back by the release gate until the release
# before it knows the field (two steps, docs/architecture.md, Stored records).
STRICT: Mapping[type[BaseModel], str] = {
    Scenario: (
        "the stored scenario's modules are inside the content-rules fingerprint"
        " (phishai.domain.content_rules): making it tolerant moves the pin"
    ),
    LearnerProfile: (
        "the legacy learner profile's module is inside the content-rules fingerprint"
        " (phishai.domain.content_rules): making it tolerant moves the pin"
    ),
}

# Step one of a two-step change for a whole stored model: registered so this release
# reads it, never written by it (the write boundary refuses one). Model to the change.
STAGED_ROOTS: Mapping[type[BaseModel], str] = {}

# Step one of a two-step change for enum values: this release reads them but never
# stores them, so the records the release gate probes leave them out. Enum to the staged
# values and the change.
STAGED_VALUES: Mapping[type[Enum], Mapping[Enum, str]] = {}


class NotPersistedError(TypeError):
    """A model reached the table's serialization boundary without being a registered,
    tolerant or declared-strict stored model: a programming error."""


class UnsupportedStoredValueError(ValueError):
    """A stored document holds a value no release writes in one (JSON values only)."""


def models_in(annotation: object) -> Iterator[type[BaseModel]]:
    """The pydantic models an annotation names, at any depth of its type arguments."""
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        yield annotation
        return
    if isinstance(annotation, typing.TypeAliasType):  # `type Window = ...`
        yield from models_in(annotation.__value__)
        return
    for argument in typing.get_args(annotation):
        yield from models_in(argument)


def is_staged(field: Any) -> bool:
    """Whether a model field (FieldInfo) is step one of a two-step change."""
    return any(isinstance(m, Staged) for m in field.metadata)


def closure(roots: Sequence[type[BaseModel]], *, staged: bool = True) -> frozenset[type[BaseModel]]:
    """The roots and every model nested in a field they store (an excluded field, such as
    LearnerState.outbox, is never stored). With staged=False, without what only a staged
    field leads to: what this release can write."""
    found: set[type[BaseModel]] = set()
    todo = list(roots)
    while todo:
        model = todo.pop()
        if model in found:
            continue
        found.add(model)
        for field in model.model_fields.values():
            if not field.exclude and (staged or not is_staged(field)):
                todo += models_in(field.annotation)
    return frozenset(found)


def roots() -> tuple[type[BaseModel], ...]:
    return (*TOLERANT, *STRICT, *STAGED_ROOTS)


@cache
def persisted_models() -> frozenset[type[BaseModel]]:
    """Every model the table stores, at any depth."""
    return closure(roots())


@cache
def strict_models() -> frozenset[type[BaseModel]]:
    """The models a declared-strict root holds."""
    return closure(tuple(STRICT))


def is_tolerant(model: type[BaseModel]) -> bool:
    """Derived from StoredModel and still allowing the fields it does not know (a subclass
    can forbid them again, as a response model built on a stored one does)."""
    return issubclass(model, StoredModel) and model.model_config.get("extra") == "allow"


def _tolerant_or_strict(model: type[BaseModel]) -> bool:
    return is_tolerant(model) or model in strict_models()


@cache
def _require(model: type[BaseModel]) -> None:
    if model not in persisted_models():
        raise NotPersistedError(
            f"{model.__module__}.{model.__qualname__} is not a stored model: register its"
            " root in phishai.domain.persisted (docs/architecture.md, Stored records)"
        )
    wrong = sorted(m.__qualname__ for m in closure((model,)) if not _tolerant_or_strict(m))
    if wrong:
        raise NotPersistedError(
            f"{model.__qualname__} holds {', '.join(wrong)}, neither tolerant (StoredModel,"
            " extra fields allowed)"
            " nor declared strict in phishai.domain.persisted"
        )


def _writable(model: BaseModel) -> None:
    kind = type(model)
    _require(kind)
    if kind in STAGED_ROOTS:
        raise NotPersistedError(
            f"{kind.__qualname__} is staged ({STAGED_ROOTS[kind]}): this release reads it"
            " and never writes it"
        )


# Writes


def storage_json(model: BaseModel) -> str:
    """The JSON text the table stores for a model: every field, unknown ones included."""
    _writable(model)
    return model.model_dump_json(context=dict(STORAGE_CONTEXT))


def storage_json_list(models: Sequence[BaseModel]) -> str:
    """A JSON array of stored models, as the table stores a list of them in one string."""
    return "[" + ",".join(storage_json(m) for m in models) + "]"


def storage_document(model: BaseModel, *, exclude_none: bool = False) -> dict[str, Any]:
    """The JSON document the table stores as a map: every field, unknown ones included."""
    _writable(model)
    return model.model_dump(mode="json", exclude_none=exclude_none, context=dict(STORAGE_CONTEXT))


# Reads


def read_json[M: BaseModel](model: type[M], text: str | bytes) -> M:
    """A stored model from the JSON text the table holds."""
    _require(model)
    return model.model_validate_json(
        text, context=dict(STORAGE_CONTEXT), by_alias=True, by_name=False
    )


@cache
def _list_of(model: type[BaseModel]) -> TypeAdapter[list[Any]]:
    return TypeAdapter(list[model])  # type: ignore[valid-type]


def read_json_list[M: BaseModel](model: type[M], text: str | bytes) -> tuple[M, ...]:
    """Stored models from a JSON array of them (storage_json_list)."""
    _require(model)
    return tuple(
        _list_of(model).validate_json(
            text, context=dict(STORAGE_CONTEXT), by_alias=True, by_name=False
        )
    )


def _json_values(value: object, at: str) -> None:
    if value is None or isinstance(value, str | bool | int):
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            raise UnsupportedStoredValueError(f"{at or '/'} is not a finite number")
        return
    if isinstance(value, Mapping):
        for key, inner in value.items():
            _json_values(inner, f"{at}/{key}")
        return
    if isinstance(value, list):
        for n, inner in enumerate(value):
            _json_values(inner, f"{at}/{n}")
        return
    raise UnsupportedStoredValueError(
        f"{at or '/'} holds a {type(value).__name__}: a stored document holds JSON values"
        " only (docs/architecture.md, Stored records)"
    )


def read_document[M: BaseModel](model: type[M], document: Mapping[str, Any]) -> M:
    """A stored model from the document the table holds as a map (JSON values only:
    numbers as ints and floats, the adapter's reading)."""
    _require(model)
    _json_values(document, "")
    return model.model_validate(
        document, context=dict(STORAGE_CONTEXT), by_alias=True, by_name=False
    )
