"""Stored records survive a rollback: readers tolerate, and writers preserve, fields they do
not know (docs/architecture.md, Stored records).

The table outlives every release. A release that adds a field to a stored record writes it
at once, and a rollback hands those records to the release before it. So every model the
DynamoDB adapter persists derives from StoredModel, which

- reads a record with fields it does not know (extra="allow"), still validating every field
  it knows exactly as before;
- writes those fields back, at every depth, when it rewrites a record it read: they ride on
  the model (model_copy keeps them) and storage_json / storage_document put them back in
  what is stored;
- never shows them to anyone else: every other dump, an API response above all, leaves
  them out, so nothing a release does not know reaches a client.

What this makes an older release is safe, not correct: it neither refuses nor destroys what
a newer one wrote, but it acts without the meaning of the fields it carries. When acting
without that meaning would be wrong (serving an item a newer release holds back, scoring a
learner by rules it does not know), the newer release raises the record's min_reader
(StoredRecord) to the READER_LEVEL that introduced the meaning, and an older release fails
closed for that record: it refuses to write a learner (StoredRecordTooNewError, a 503 it
logs) and never serves or judges a pool item (standing.ItemState.HELD).

backend/tests/unit/test_stored_records.py enumerates every model the adapter persists and
fails if one does not derive from StoredModel or loses an unknown field on the way back.
"""

from collections.abc import Mapping
from types import MappingProxyType
from typing import Annotated, Any

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SerializationInfo,
    SerializerFunctionWrapHandler,
    model_serializer,
)

from phishai.domain.errors import ServiceBusyError
from phishai.domain.models import DomainModel

# The serialization context of a write to the table: the only dump that carries unknown
# fields. A stable name: .github/scripts/compat_probe.py passes it to the release it probes.
STORAGE_CONTEXT: Mapping[str, object] = MappingProxyType({"phishai.storage": True})

# The stored meaning this release understands. A release that gives a stored record meaning
# an older release must not act on raises it by one and sets min_reader on exactly the
# records that carry that meaning (docs/architecture.md, Stored records). 1 is the first
# release that reads min_reader at all.
READER_LEVEL = 1

# How long a client is asked to wait when a newer release wrote the learner: a rollback is
# undone by rolling forward, in minutes, not milliseconds.
TOO_NEW_RETRY_AFTER_SECONDS = 60


def _for_storage(info: SerializationInfo) -> bool:
    context = info.context
    return isinstance(context, Mapping) and context.get("phishai.storage") is True


class StoredModel(DomainModel):
    """A model the table stores: tolerant of fields it does not know, and keeping them."""

    model_config = ConfigDict(extra="allow")

    @model_serializer(mode="wrap")
    def _unknown_fields_only_to_storage(
        self, handler: SerializerFunctionWrapHandler, info: SerializationInfo
    ) -> dict[str, Any]:
        dumped: dict[str, Any] = handler(self)
        unknown = self.__pydantic_extra__
        if not unknown:
            return dumped
        if not _for_storage(info):
            for name in unknown:
                dumped.pop(name, None)
            return dumped
        # exclude_none drops a null the newer release wrote; write it back as it was.
        for name, value in unknown.items():
            if value is None:
                dumped.setdefault(name, None)
        return dumped


def revised[M: StoredModel](model: M, /, **changes: object) -> M:
    """The model with `changes` to fields it knows, validated as a new one would be, and with
    every field it does not know kept: how an event changes a stored object it read. Building
    a new object from the known fields instead would drop what a newer release recorded on
    it (tests/unit/test_stored_records.py follows every event and names one that does)."""
    unknown = model.__pydantic_extra__ or {}
    return type(model).model_validate(model.__dict__ | unknown | changes)


def _unset(level: int) -> bool:
    return level == 0


class StoredRecord(StoredModel):
    """A stored record an older release must not act on once it carries meaning newer than
    that release: the record's min_reader is the lowest READER_LEVEL that may write it (or,
    for a pool item, serve it). 0, which any reader may act on, is left out of what is
    stored, so this release writes records exactly as the one before it did."""

    min_reader: Annotated[int, Field(ge=0, exclude_if=_unset)] = 0

    @property
    def actionable(self) -> bool:
        """Whether this release understands everything the record means."""
        return self.min_reader <= READER_LEVEL


class StoredRecordTooNewError(ServiceBusyError):
    """A newer release wrote this record with meaning this release does not know
    (StoredRecord.min_reader), so this release refuses to change it. Nothing was written;
    the request succeeds again once the newer release is back (a 503 with Retry-After)."""

    def __init__(self, kind: str, min_reader: int) -> None:
        super().__init__(TOO_NEW_RETRY_AFTER_SECONDS)
        self.kind = kind
        self.min_reader = min_reader


def require_actionable(record: StoredRecord, kind: str) -> None:
    """Fail closed before changing a record whose meaning is newer than this release."""
    if not record.actionable:
        raise StoredRecordTooNewError(kind, record.min_reader)


def storage_json(model: BaseModel) -> str:
    """The JSON text the table stores for a model: every field, unknown ones included."""
    return model.model_dump_json(context=dict(STORAGE_CONTEXT))


def storage_document(model: BaseModel, *, exclude_none: bool = False) -> dict[str, Any]:
    """The JSON document the table stores as a map: every field, unknown ones included."""
    return model.model_dump(mode="json", exclude_none=exclude_none, context=dict(STORAGE_CONTEXT))
