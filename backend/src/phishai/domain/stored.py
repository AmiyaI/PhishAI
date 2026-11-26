"""Stored records survive a rollback: readers tolerate, and writers preserve, fields they do
not know (docs/architecture.md, Stored records).

The table outlives every release, and a rollback hands the records a newer release stored
to the release before it. Two rules together keep that safe:

- **Tolerant readers.** Every model the DynamoDB adapter persists derives from StoredModel
  (phishai.domain.persisted registers them). It reads a record with fields it does not
  know, at every depth, still validating every field it knows exactly as before, and it
  writes those fields back when it rewrites what it read.
- **Two-step changes.** A change that stores something new (a field, an enum value, a
  model) ships in two releases: the first reads, keeps and correctly handles it but never
  writes it (a field it declares as Staged until then); only the second writes it. So the
  release a rollback returns to always understands what it finds. The release gate holds
  `main` to this (api/release-gates.json): the release before a change must know every
  field and value the change can store.

Unknown fields live in their own namespace, end to end: pydantic's extra fields
(`__pydantic_extra__`), never the fields this release declares. They come only from
storage: a read in the storage context (phishai.domain.persisted, by stored name only, so
an unknown `harder_correct` never becomes the known `harderCorrect`); a constructor or a
validation outside it refuses a name the model does not declare, as before. They leave only
through the storage dump (the same context); every other dump, an API response above all,
leaves them out. A change to a stored object names fields this release declares
(`revised`, or `model_copy(update=...)`, which is the same thing): an unknown name is a
programming error and raises, and the new values are validated as a new object's would be.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from functools import cache
from types import MappingProxyType
from typing import Any, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    ModelWrapValidatorHandler,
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


@dataclass(frozen=True, slots=True)
class Staged:
    """Step one of a two-step change, on a stored field (docs/architecture.md, Stored
    records): this release reads the field, keeps it and handles it correctly, but never
    stores a value of its own in it, so the release before it, which does not know the
    field, is never handed one. A staged field nobody set (neither read from storage nor
    given) is left out of every dump, so this release stores records exactly as the one
    before it did; whatever a newer release stored there, a null included, is written
    back. The next release removes the Staged mark and starts writing the field. The
    records the release gate probes leave a staged field unset
    (backend/tests/stored_shapes.py), and tests/unit/test_stored_records.py checks that
    no event of this release sets one.

        revisit: Annotated[Revisit | None, Staged("spaced revisits, step 1")] = None
    """

    change: str


@cache
def _staged(model: type[BaseModel]) -> tuple[tuple[str, str], ...]:
    """Each Staged field of a model: its Python name and stored name."""
    return tuple(
        (name, field.alias or name)
        for name, field in model.model_fields.items()
        if any(isinstance(m, Staged) for m in field.metadata)
    )


def stored_names(model: type[BaseModel]) -> frozenset[str]:
    """The names a model's declared fields are stored under (their aliases)."""
    return frozenset(field.alias or name for name, field in model.model_fields.items())


class StoredModel(DomainModel):
    """A model the table stores: tolerant of fields it does not know, and keeping them."""

    model_config = ConfigDict(extra="allow")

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
        dumped: dict[str, Any] = handler(self)
        for name, stored in _staged(type(self)):
            if name not in self.model_fields_set:
                dumped.pop(stored, None)
        unknown = self.__pydantic_extra__
        if not unknown:
            return dumped
        if not in_storage(info.context):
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
    # Only the fields the model was given (read or set), so one it was not given stays
    # unset: a staged field this release never set is still not stored (Staged).
    given = model.model_fields_set & fields.keys()  # the set includes unknown fields' names
    declared = {name: model.__dict__[name] for name in given} | changes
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
