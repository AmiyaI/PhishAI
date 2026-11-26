"""Stored records survive a rollback: readers tolerate, and writers preserve, fields they do
not know (docs/architecture.md, Stored records).

The table outlives every release, and a rollback hands the records a newer release stored
to the release before it. Every model the DynamoDB adapter persists derives from
StoredModel (phishai.domain.persisted registers them), except the two strict roots
persisted.STRICT names. It reads a record with fields it does not know, at every depth,
still validating every field it knows exactly as before, and it writes those fields back
when it rewrites what it read. Any other change to what can be stored (a new enum value or
union alternative, a widened limit, a removed field, anything on a strict model) is not
made safe here: the release gate detects it in the stored-schema snapshot and holds it
back from `main` until the owner acknowledges it (api/release-gates.json), and a change an
older release would mishandle ships in two releases, the reading one first.

Unknown fields live in their own namespace, end to end: pydantic's extra fields
(`__pydantic_extra__`), never the fields this release declares. They come only from
storage: a read in the storage context (phishai.domain.persisted, by stored name only, so
an unknown `harder_correct` never becomes the known `harderCorrect`); a constructor or a
validation outside it refuses a name the model does not declare, as before. They leave only
through the storage dump (the same context); every other dump, an API response above all,
leaves them out. A change to a stored object names fields this release declares
(`revised`, or `model_copy(update=...)`, which is the same thing): an unknown name is a
programming error and raises, and the new values are validated as a new object's would be.
A storage dump refuses an unknown field holding a value no stored document holds (a
DynamoDB set, binary, a number no float holds exactly: UnsupportedStoredValueError), rather
than write it back altered.
"""

import math
from collections.abc import Mapping
from types import MappingProxyType
from typing import Annotated, Any, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ModelWrapValidatorHandler,
    PlainSerializer,
    SerializationInfo,
    SerializerFunctionWrapHandler,
    ValidationInfo,
    model_serializer,
    model_validator,
)

from phishai.domain.models import DomainModel

# The context of every read from and write to the table: the only validation that accepts,
# and the only dump that carries, fields a model does not declare. A stable name:
# .github/scripts/compat_probe.py passes it to the release it probes.
STORAGE_CONTEXT: Mapping[str, object] = MappingProxyType({"phishai.storage": True})


def in_storage(context: object) -> bool:
    """Whether a validation or dump is a read from or a write to the table."""
    return isinstance(context, Mapping) and context.get("phishai.storage") is True


class UnsupportedStoredValueError(ValueError):
    """A storage dump met an unknown field holding a value no stored document holds (JSON
    values only): writing it back would alter it, so the write is refused instead."""


def json_values_only(value: object, at: str) -> None:
    """Raise UnsupportedStoredValueError unless `value` is a JSON value at every depth: what
    every release's storage dump writes into a document, and so what one read back holds.
    A DynamoDB set, binary or a number no float holds exactly is not: a JSON dump would
    write it back as something else (a list, text)."""
    if value is None or isinstance(value, str | bool | int):
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            raise UnsupportedStoredValueError(f"{at} is not a finite number")
        return
    if isinstance(value, Mapping):
        for key, inner in value.items():
            if not isinstance(key, str):
                raise UnsupportedStoredValueError(f"{at} has a key that is not text")
            json_values_only(inner, f"{at}.{key}")
        return
    if isinstance(value, list):
        for n, inner in enumerate(value):
            json_values_only(inner, f"{at}[{n}]")
        return
    raise UnsupportedStoredValueError(
        f"{at} holds a {type(value).__name__}, which no stored document holds (JSON values"
        " only, docs/architecture.md, Stored records): writing it back would alter it"
    )


def stored_names(model: type[BaseModel]) -> frozenset[str]:
    """The names a model's declared fields are stored under (their aliases)."""
    return frozenset(field.alias or name for name, field in model.model_fields.items())


def _unknown_value(value: Any, info: SerializationInfo) -> Any:
    """An unknown field's value as a dump writes it: as read in a storage dump (which has
    checked it first), nothing in any other dump (which leaves the field out after). So a
    value no other dump could serialize (a DynamoDB binary) never fails a response."""
    return value if in_storage(info.context) else None


class StoredModel(DomainModel):
    """A model the table stores: tolerant of fields it does not know, and keeping them."""

    model_config = ConfigDict(extra="allow")
    __pydantic_extra__: dict[str, Annotated[Any, PlainSerializer(_unknown_value)]] = Field(
        init=False
    )

    @model_validator(mode="wrap")
    @classmethod
    def _unknown_fields_only_from_storage(
        cls, data: Any, handler: ModelWrapValidatorHandler[Self], info: ValidationInfo
    ) -> Self:
        model = handler(data)
        # An object passed in already built (an event's change holding a nested object it
        # read) carries what it was built with; only new input is checked.
        unknown = None if isinstance(data, StoredModel) else model.__pydantic_extra__
        if unknown and not in_storage(info.context):
            names = ", ".join(sorted(unknown))
            raise ValueError(
                f"{cls.__name__} has no field {names}: fields a model does not declare come"
                " only from storage (phishai.domain.stored)"
            )
        return model

    @model_serializer(mode="wrap")
    def _unknown_fields_only_to_storage(
        self, handler: SerializerFunctionWrapHandler, info: SerializationInfo
    ) -> dict[str, Any]:
        unknown = self.__pydantic_extra__
        storage = in_storage(info.context)
        if unknown and storage:
            for name, value in unknown.items():
                json_values_only(value, f"{type(self).__name__}.{name}")
        dumped: dict[str, Any] = handler(self)
        if not unknown:
            return dumped
        if not storage:
            for name in unknown:
                dumped.pop(name, None)
            return dumped
        # exclude_none drops a null the newer release wrote; write it back as it was.
        for name, value in unknown.items():
            if value is None:
                dumped.setdefault(name, None)
        return dumped

    def model_copy(self, *, update: Mapping[str, Any] | None = None, deep: bool = False) -> Self:
        """A copy, keeping every unknown field; with `update`, exactly `revised`: the names
        must be declared fields and the values are validated."""
        copied = super().model_copy(deep=deep)
        return revised(copied, **update) if update else copied


def unknown_fields(model: BaseModel) -> Mapping[str, Any]:
    """The fields a model read from storage but does not declare, as stored (read only)."""
    return MappingProxyType(dict(model.__pydantic_extra__ or {}))


def _with_unknown[M: StoredModel](model: M, unknown: Mapping[str, Any]) -> M:
    """`model` carrying `unknown` in its own namespace: the extra fields, never the declared
    ones (the caller has checked that no name is a declared field's stored name)."""
    if unknown:
        # A fresh object nobody holds yet: setting its extra fields cannot be observed as a
        # change. Pydantic's own model_copy sets them the same way.
        object.__setattr__(model, "__pydantic_extra__", dict(unknown))
    return model


def revised[M: StoredModel](model: M, /, **changes: object) -> M:
    """The model with `changes` to fields it declares (by their Python names), validated as
    a new object's would be, and with every field it does not know kept as it was: how an
    event changes a stored object it read. A name the model does not declare raises
    TypeError: a misspelling would otherwise be stored forever, unseen."""
    cls = type(model)
    fields = cls.model_fields
    undeclared = sorted(changes.keys() - fields.keys())
    if undeclared:
        raise TypeError(
            f"{cls.__name__} has no field {', '.join(undeclared)}: a change names a field"
            " the model declares, by its Python name"
        )
    # Every declared field by its Python name, never model_fields_set: that set also holds
    # the names of unknown fields, which may equal a declared field's Python name.
    declared = {name: model.__dict__[name] for name in fields} | changes
    return _with_unknown(
        cls.model_validate(declared, by_alias=False, by_name=True), unknown_fields(model)
    )


def carried[M: StoredModel](target: M, source: StoredModel) -> M:
    """`target`, a new object made from `source` (a closed round from the open round it
    closes), with the fields `source` read from storage but does not know: a newer release
    recorded them on the object `target` continues. A name `target` declares as a stored
    name of its own is left out: carried over, it would be read back as that field."""
    taken = stored_names(type(target))
    unknown = {k: v for k, v in unknown_fields(source).items() if k not in taken}
    return _with_unknown(target, dict(unknown_fields(target)) | unknown)
