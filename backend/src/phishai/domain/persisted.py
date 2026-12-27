"""The models the table stores, and the one boundary every read and write of them crosses
(docs/architecture.md, Stored records).

A model is persisted only when its root is registered here: tolerant (it derives from
phishai.domain.stored.StoredModel, and so does every model nested in it) or declared strict
with the reason. The DynamoDB adapter reads and writes stored models only through the
functions below, which refuse any model that is not registered, or that nests a model
that is neither tolerant nor declared strict (NotPersistedError), so a stored model cannot
reach the table through them without joining this registry, and with it the guard tests
and the stored-schema snapshot the release gate compares (api/compatibility/
stored-schema.json). backend/tests/unit/test_stored_records.py checks that no module that
talks to DynamoDB, nor any function or class of ours it imports, dumps or validates a model
another way; a document assembled by hand from a model's attributes is beyond any scan,
and is convention (the adapter does it for a pool judgement's four attributes, on purpose).

Reads go by stored name only (a field's alias), so a field a newer release stored under a
name that happens to be a known field's Python name stays an unknown field, never that
field. A read never refuses a value it cannot write back (a DynamoDB set, binary, a number
no float holds exactly, in a field it does not know): it keeps it as read, so a shared pool
page holding one still reads. A write of a document holding one is refused, loudly
(UnsupportedStoredValueError), rather than altered.
"""

import typing
from collections.abc import Iterator, Mapping, Sequence
from functools import cache
from typing import Any

from pydantic import BaseModel, TypeAdapter
from pydantic_core import PydanticSerializationError

from phishai.domain.b2b import (
    BillingEventRecord,
    CertificateRecord,
    OrganizationRecord,
    OrgInviteRecord,
    UserB2BRecord,
)
from phishai.domain.grading import Attempt
from phishai.domain.models import Scenario
from phishai.domain.profile import LearnerProfile
from phishai.domain.progression.items import PoolItem
from phishai.domain.progression.learner import ClosedRecord, LearnerState
from phishai.domain.progression.pool import Reservation
from phishai.domain.progression.records import AnswerEntry, ModuleEvent
from phishai.domain.stored import (
    STORAGE_CONTEXT,
    StoredModel,
    UnsupportedStoredValueError,
    json_values_only,
)

# Every root the table stores whose models are tolerant (phishai.domain.stored).
TOLERANT: tuple[type[StoredModel], ...] = (
    LearnerState,
    ClosedRecord,
    AnswerEntry,
    ModuleEvent,
    PoolItem,
    Reservation,
    Attempt,
    OrganizationRecord,
    UserB2BRecord,
    OrgInviteRecord,
    CertificateRecord,
    BillingEventRecord,
)

# Stored roots that still forbid fields they do not know, and why. Each is a follow-up:
# until it is tolerant, any field added to one breaks the release before it on read, so
# such a change ships in two releases, the first making the model tolerant
# (docs/architecture.md, Stored records).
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


class NotPersistedError(TypeError):
    """A model reached the table's serialization boundary without being a registered,
    tolerant or declared-strict stored model: a programming error."""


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


def closure(roots: Sequence[type[BaseModel]]) -> frozenset[type[BaseModel]]:
    """The roots and every model nested in a field they store (an excluded field, such as
    LearnerState.outbox, is never stored)."""
    found: set[type[BaseModel]] = set()
    todo = list(roots)
    while todo:
        model = todo.pop()
        if model in found:
            continue
        found.add(model)
        for field in model.model_fields.values():
            if not field.exclude:
                todo += models_in(field.annotation)
    return frozenset(found)


def roots() -> tuple[type[BaseModel], ...]:
    return (*TOLERANT, *STRICT)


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


# Writes


def _refused(error: PydanticSerializationError) -> Exception:
    """The storage dump's refusal of an unknown value it cannot write back (raised in
    StoredModel's serializer, which pydantic wraps), or the error itself."""
    text = str(error)
    marker = f"{UnsupportedStoredValueError.__name__}: "
    if marker in text:
        return UnsupportedStoredValueError(text.rpartition(marker)[2])
    return error


def storage_json(model: BaseModel) -> str:
    """The JSON text the table stores for a model: every field, unknown ones included."""
    _require(type(model))
    try:
        return model.model_dump_json(context=dict(STORAGE_CONTEXT))
    except PydanticSerializationError as error:
        raise _refused(error) from error


def storage_json_list(models: Sequence[BaseModel]) -> str:
    """A JSON array of stored models, as the table stores a list of them in one string."""
    return "[" + ",".join(storage_json(m) for m in models) + "]"


def storage_document(model: BaseModel, *, exclude_none: bool = False) -> dict[str, Any]:
    """The JSON document the table stores as a map: every field, unknown ones included."""
    _require(type(model))
    try:
        return model.model_dump(
            mode="json", exclude_none=exclude_none, context=dict(STORAGE_CONTEXT)
        )
    except PydanticSerializationError as error:
        raise _refused(error) from error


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


def json_only(document: object) -> bool:
    """Whether a stored document holds JSON values only, so that a record holding it (a
    pool descriptor copied into a learner's round) can be written."""
    try:
        json_values_only(document, "")
    except UnsupportedStoredValueError:
        return False
    return True


def read_document[M: BaseModel](model: type[M], document: Mapping[str, Any]) -> M:
    """A stored model from the document the table holds as a map (numbers as ints and
    floats where they are exact, the adapter's reading). A value no JSON document holds, in
    a field the model does not know, is kept as read; writing it back is refused."""
    _require(model)
    return model.model_validate(
        document, context=dict(STORAGE_CONTEXT), by_alias=True, by_name=False
    )
