"""Every shape this release can store, generated from the stored models themselves, for the
release gate (api/compatibility/stored-shapes.json, docs/architecture.md, Stored records).

For every model the table stores (phishai.domain.persisted, at every depth; the strict
ones too), the records hold:

- the model with every field set: every optional present, every nested model with every
  field set, every collection holding a value, a collection of an enum holding every value
  and a mapping keyed by an enum every key;
- the model with only what it requires, every other field at its default;
- one record for every other value of every enum or literal field, and every other branch
  of every union field, of that model, so that across the records every value of every
  stored enum appears at every place it can be stored.

What this release reads but never writes yet (step one of a two-step change: a Staged
field, a value in persisted.STAGED_VALUES, a root in persisted.STAGED_ROOTS) is left out:
the release before it need not know it. Nothing here is kept by hand: a new stored field,
enum value or model changes the records, test_compatibility_probe.py fails until they are
regenerated, and the release gate then has the release a rollback returns to read them.
The values are synthesized from the field's type and constraints; a model whose rules a
synthesized value breaks (a scenario's type must match its content) is repaired by trying
the other values of one field at a time, and one that cannot be repaired fails loudly
here, naming the model, so the generator is extended rather than the record dropped.
"""

import typing
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from enum import Enum
from types import NoneType, UnionType
from typing import Literal

import annotated_types
from pydantic import AwareDatetime, BaseModel, ValidationError
from pydantic.fields import FieldInfo

from phishai.domain import persisted

INSTANT = datetime(2026, 11, 25, 10, 0, tzinfo=UTC)
DAY = date(2026, 11, 25)
TEXT = "stored"


def writable_models() -> frozenset[type[BaseModel]]:
    """Every model this release can write: the registered roots (not the staged ones) and
    what they hold, without what only a staged field leads to."""
    roots = [r for r in persisted.roots() if r not in persisted.STAGED_ROOTS]
    return persisted.closure(roots, staged=False)


def stored_fields(model: type[BaseModel]) -> dict[str, FieldInfo]:
    """The fields of a model this release stores a value of its own in."""
    return {
        name: f
        for name, f in model.model_fields.items()
        if not f.exclude and not persisted.is_staged(f)
    }


def enum_values(kind: type[Enum]) -> list[Enum]:
    staged = persisted.STAGED_VALUES.get(kind, {})
    return [v for v in kind if v not in staged]


@dataclass
class _Bounds:
    low: float | None = None
    high: float | None = None
    low_open: bool = False
    high_open: bool = False
    min_length: int | None = None
    max_length: int | None = None
    pattern: str | None = None

    @classmethod
    def of(cls, metadata: Sequence[object]) -> _Bounds:
        bounds = cls()
        for item in _flat(metadata):
            match item:
                case annotated_types.Ge(ge=ge):
                    bounds.low = float(ge)  # type: ignore[arg-type]
                case annotated_types.Gt(gt=gt):
                    bounds.low, bounds.low_open = float(gt), True  # type: ignore[arg-type]
                case annotated_types.Le(le=le):
                    bounds.high = float(le)  # type: ignore[arg-type]
                case annotated_types.Lt(lt=lt):
                    bounds.high, bounds.high_open = float(lt), True  # type: ignore[arg-type]
                case annotated_types.MinLen(min_length=n):
                    bounds.min_length = n
                case annotated_types.MaxLen(max_length=n):
                    bounds.max_length = n
            for name in ("min_length", "max_length", "pattern"):
                value = getattr(item, name, None)
                if value is not None and not isinstance(item, annotated_types.BaseMetadata):
                    setattr(bounds, name, value)
        return bounds


def _flat(metadata: Sequence[object]) -> Iterator[object]:
    for item in metadata:
        if isinstance(item, FieldInfo):
            yield from _flat(item.metadata)
        else:
            yield item


@dataclass
class _Clock:
    """Instants and days in declaration order, so a later field is a later time (a round
    expires after it opens)."""

    ticks: int = 0

    def tick(self) -> int:
        self.ticks += 1
        return self.ticks


@dataclass
class _Generator:
    full_cache: dict[type[BaseModel], BaseModel] = field(default_factory=dict)

    # Values of one annotation

    def full(  # noqa: PLR0911 (one return per kind of annotation)
        self, annotation: object, metadata: Sequence[object], clock: _Clock
    ) -> object:
        """The value with everything set."""
        origin = typing.get_origin(annotation)
        if origin is typing.Annotated:
            inner, *more = typing.get_args(annotation)
            return self.full(inner, [*metadata, *more], clock)
        if isinstance(annotation, typing.TypeAliasType):
            return self.full(annotation.__value__, metadata, clock)
        if origin in (typing.Union, UnionType):
            branch = next(a for a in typing.get_args(annotation) if a is not NoneType)
            return self.full(branch, metadata, clock)
        if origin is Literal:
            return typing.get_args(annotation)[0]
        if origin in (tuple, list, frozenset, set):
            return self._collection(annotation, metadata, clock)
        if origin is dict:
            key, value = typing.get_args(annotation)
            return {k: self.full(value, (), clock) for k in self._keys(key)}
        if isinstance(annotation, type):
            return self._scalar(annotation, _Bounds.of(metadata), clock)
        raise NotImplementedError(f"no stored value for {annotation!r}: extend stored_shapes")

    def alternatives(  # noqa: PLR0911 (one return per kind of annotation)
        self, annotation: object, metadata: Sequence[object], clock: _Clock
    ) -> list[object]:
        """The field's other values that change what is stored in it: every other value of
        an enum or literal, every other branch of a union (nested models have records of
        their own)."""
        origin = typing.get_origin(annotation)
        if origin is typing.Annotated:
            inner, *more = typing.get_args(annotation)
            return self.alternatives(inner, [*metadata, *more], clock)
        if isinstance(annotation, typing.TypeAliasType):
            return self.alternatives(annotation.__value__, metadata, clock)
        if origin in (typing.Union, UnionType):
            first, *others = [a for a in typing.get_args(annotation) if a is not NoneType]
            return [
                *self.alternatives(first, metadata, clock),
                *(self.full(b, metadata, clock) for b in others),
            ]
        if origin is Literal:
            return list(typing.get_args(annotation)[1:])
        if isinstance(annotation, type) and issubclass(annotation, Enum):
            return list(enum_values(annotation)[1:])
        if origin in (tuple, list, frozenset, set):
            (element, *rest) = typing.get_args(annotation)
            if (rest and rest != [Ellipsis]) or _enumerable(element):
                return []
            return [(alt,) for alt in self.alternatives(element, (), clock)]
        return []

    def _collection(self, annotation: object, metadata: Sequence[object], clock: _Clock) -> object:
        origin = typing.get_origin(annotation)
        arguments = typing.get_args(annotation)
        if origin is tuple and arguments and arguments[-1] is not Ellipsis:
            return tuple(self.full(a, (), clock) for a in arguments)
        element = arguments[0]
        values = _all_values(element) if _enumerable(element) else [self.full(element, (), clock)]
        bounds = _Bounds.of(metadata)
        if bounds.max_length is not None:
            values = values[: bounds.max_length]
        return tuple(values)

    def _keys(self, key: object) -> list[object]:
        if _enumerable(key):
            return _all_values(key)
        if key is str or typing.get_origin(key) is typing.Annotated:
            return [TEXT]
        raise NotImplementedError(f"no stored key for {key!r}: extend stored_shapes")

    def _scalar(self, kind: type, bounds: _Bounds, clock: _Clock) -> object:  # noqa: PLR0911
        if issubclass(kind, BaseModel):
            return self.model(kind)
        if issubclass(kind, Enum):
            return enum_values(kind)[0]
        if kind is bool:
            return True
        if kind is int:
            return _number(bounds, integral=True)
        if kind is float:
            return _number(bounds, integral=False)
        if kind is str:
            if bounds.pattern is not None:
                raise NotImplementedError(f"no stored text for pattern {bounds.pattern!r}")
            text = TEXT
            if bounds.max_length is not None:
                text = text[: bounds.max_length]
            return text
        if kind in (datetime, AwareDatetime):
            return INSTANT + timedelta(seconds=clock.tick())
        if kind is date:
            return DAY + timedelta(days=clock.tick())
        if kind is NoneType:
            return None
        raise NotImplementedError(f"no stored value for {kind!r}: extend stored_shapes")

    # Models

    def _fields(self, model: type[BaseModel], clock: _Clock) -> dict[str, object]:
        return {
            name: self.full(f.annotation, f.metadata, clock)
            for name, f in stored_fields(model).items()
        }

    def model(self, model: type[BaseModel]) -> BaseModel:
        """The model with every field it stores set."""
        if model not in self.full_cache:
            self.full_cache[model] = self._valid(model, self._fields(model, _Clock()), set())
        return self.full_cache[model]

    def minimal(self, model: type[BaseModel]) -> BaseModel:
        """The model with only the fields it requires."""
        values = self._fields(model, _Clock())
        required = {n: v for n, v in values.items() if model.model_fields[n].is_required()}
        return self._valid(model, required, set(required))

    def variants(self, model: type[BaseModel]) -> Iterator[tuple[str, BaseModel]]:
        """The model with every field set but one, which holds another of its values."""
        clock = _Clock()
        values = self._fields(model, clock)
        for name, f in stored_fields(model).items():
            for alternative in self.alternatives(f.annotation, f.metadata, clock):
                changed = values | {name: alternative}
                yield f"{name}: {_shown(alternative)}", self._valid(model, changed, {name})

    def _valid(
        self, model: type[BaseModel], values: Mapping[str, object], keep: set[str]
    ) -> BaseModel:
        """The model validated from `values`; when its rules refuse them, the first one
        field changed to another of its values (never one in `keep`) that they accept."""
        try:
            return _validate(model, values)
        except ValidationError as first:
            clock = _Clock()
            for name, f in stored_fields(model).items():
                if name in keep or name not in values:
                    continue
                candidates = [
                    *self.alternatives(f.annotation, f.metadata, clock),
                    *_emptied(values[name]),
                ]
                for candidate in candidates:
                    try:
                        return _validate(model, {**values, name: candidate})
                    except ValidationError:
                        continue
            raise AssertionError(
                f"stored_shapes cannot build a valid {model.__qualname__}: extend it\n{first}"
            ) from first


def _validate(model: type[BaseModel], values: Mapping[str, object]) -> BaseModel:
    return model.model_validate(dict(values), by_alias=False, by_name=True)


def _emptied(value: object) -> list[object]:
    if isinstance(value, tuple):
        return [()]
    if isinstance(value, dict):
        return [{}]
    return [None]


def _enumerable(annotation: object) -> bool:
    return typing.get_origin(annotation) is Literal or (
        isinstance(annotation, type) and issubclass(annotation, Enum)
    )


def _all_values(annotation: object) -> list[object]:
    if typing.get_origin(annotation) is Literal:
        return list(typing.get_args(annotation))
    assert isinstance(annotation, type)
    assert issubclass(annotation, Enum)
    return list(enum_values(annotation))


def _number(bounds: _Bounds, *, integral: bool) -> int | float:
    """A number inside the bounds; a fraction for a float, so it stays one in JSON."""
    low = bounds.low if bounds.low is not None else 0.0
    value = low + (1.0 if integral else 0.25)
    high = bounds.high
    if high is not None and (value > high or (bounds.high_open and value >= high)):
        value = low if integral else (low + high) / 2
    return int(value) if integral else value


def _shown(value: object) -> str:
    if isinstance(value, Enum):
        return str(value.value)
    if isinstance(value, BaseModel):
        return type(value).__name__
    if isinstance(value, tuple):
        return "(" + ", ".join(_shown(v) for v in value) + ")"
    return repr(value)


@dataclass(frozen=True)
class Shape:
    model: type[BaseModel]
    what: str
    instance: BaseModel


def stored_shapes() -> list[Shape]:
    """The records, model by model in a stable order (module, then name)."""
    generator = _Generator()
    shapes: list[Shape] = []
    for model in sorted(writable_models(), key=lambda m: (m.__module__, m.__qualname__)):
        shapes.append(Shape(model, "every field set", generator.model(model)))
        shapes.append(Shape(model, "only what it requires", generator.minimal(model)))
        shapes += [Shape(model, what, v) for what, v in generator.variants(model)]
    return shapes


def full_instance(model: type[BaseModel]) -> BaseModel:
    """A model with every field it stores set (as in the records)."""
    return _Generator().model(model)


def enum_positions(model: type[BaseModel]) -> dict[str, list[type[Enum] | tuple[object, ...]]]:
    """For each field of a model, the enums (and literals) it can store a value of, not
    counting those inside nested models (they have records of their own)."""
    found: dict[str, list[type[Enum] | tuple[object, ...]]] = {}
    for name, f in stored_fields(model).items():
        kinds = list(_enums_in(f.annotation))
        if kinds:
            found[name] = kinds
    return found


def _enums_in(annotation: object) -> Iterator[type[Enum] | tuple[object, ...]]:
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        return
    if isinstance(annotation, type) and issubclass(annotation, Enum):
        yield annotation
        return
    if typing.get_origin(annotation) is Literal:
        yield typing.get_args(annotation)
        return
    if isinstance(annotation, typing.TypeAliasType):
        yield from _enums_in(annotation.__value__)
        return
    for argument in typing.get_args(annotation):
        yield from _enums_in(argument)


def values_in(value: object) -> Iterator[object]:
    """The scalar values stored in a field's value, mapping keys included, not inside
    nested models."""
    if isinstance(value, BaseModel):
        return
    if isinstance(value, Mapping):
        for key, inner in value.items():
            yield key
            yield from values_in(inner)
    elif isinstance(value, tuple | list | frozenset | set):
        for inner in value:
            yield from values_in(inner)
    else:
        yield value


def union_branches(model: type[BaseModel]) -> dict[str, list[object]]:
    """For each union field of a model (beyond an optional), its branches but None."""
    found: dict[str, list[object]] = {}
    for name, f in stored_fields(model).items():
        annotation = f.annotation
        while typing.get_origin(annotation) is typing.Annotated:
            annotation = typing.get_args(annotation)[0]
        if typing.get_origin(annotation) in (typing.Union, UnionType):
            branches = [a for a in typing.get_args(annotation) if a is not NoneType]
            if len(branches) > 1:
                found[name] = branches
    return found


def branch_of(value: object, branches: Sequence[object]) -> object | None:
    for branch in branches:
        plain = branch
        while typing.get_origin(plain) is typing.Annotated:
            plain = typing.get_args(plain)[0]
        if isinstance(plain, type) and isinstance(value, plain):
            return branch
    return None


def instances(value: object) -> Iterator[BaseModel]:
    """Every model instance inside a value, the value itself included."""
    if isinstance(value, BaseModel):
        yield value
        for name, f in type(value).model_fields.items():
            if not f.exclude:
                yield from instances(getattr(value, name))
    elif isinstance(value, Mapping):
        for inner in value.values():
            yield from instances(inner)
    elif isinstance(value, tuple | list):
        for inner in value:
            yield from instances(inner)


def is_set(value: object) -> bool:
    return value is not None and value not in ((), {}, frozenset())
