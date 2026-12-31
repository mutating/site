"""Shared tariff schema, storage validation and lossless wire representation."""

from copy import deepcopy
from decimal import Decimal
from typing import Annotated, Generic, Literal, TypeVar
from unicodedata import category

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, TypeAdapter, model_validator

SCALARS = {"int": int, "decimal": Decimal, "bool": bool}
ScalarKind = Literal["int", "decimal", "bool"]
OptionKey = Annotated[str, StringConstraints(pattern=r"^[a-z0-9_]+$")]
CatalogueName = Annotated[str, StringConstraints(pattern=r"^[^\x00]*$")]
# The two assignment UUIDs and this name must fit in a PostgreSQL B-tree entry.
MAX_VARIATION_NAME_BYTES = 2048


class VariationEncodingError(ValueError):
    """A stored variation would have a different name when used as a selection key."""


def has_text(value):
    # Marks (including variation selectors) need a visible base. Standalone
    # Hangul fillers and the blank Braille pattern are printable but empty.
    return any(
        char.isprintable()
        and not char.isspace()
        and not category(char).startswith("M")
        and char not in "\u115f\u1160\u3164\uffa0\u2800"
        for char in value
    )


class StrictRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class ScalarField(StrictRecord):
    name: CatalogueName
    kind: ScalarKind


class OptionIdentity(StrictRecord):
    key: OptionKey
    name: CatalogueName


class Option(OptionIdentity):
    @model_validator(mode="after")
    def named(self):
        self.name = self.name.strip()
        if not has_text(self.name):
            raise ValueError("Option name is required")
        return self


class VariationSchema(StrictRecord):
    kind: Literal["variation"]
    fields: list[ScalarField] = Field(min_length=1)


class Variation(VariationSchema):
    @model_validator(mode="after")
    def unique_fields(self):
        names = set()
        for field in self.fields:
            field.name = field.name.strip()
            if not has_text(field.name) or field.name in names:
                raise ValueError("Expected distinct non-empty option fields")
            names.add(field.name)
        return self


OptionType = TypeVar("OptionType", bound=OptionIdentity)


class OptionList(StrictRecord, Generic[OptionType]):
    options: list[OptionType] = Field(min_length=1)
    default: OptionKey

    @model_validator(mode="after")
    def unique_options(self):
        keys = {item.key for item in self.options}
        if len(keys) != len(self.options) or self.default not in keys:
            raise ValueError("Expected distinct options including the default key")
        return self


class Fixed(Variation, OptionList[Option]):
    mode: Literal["fixed"]


class Free(Variation):
    mode: Literal["free"]


class FixedField(Fixed):
    name: CatalogueName


class FreeField(Free):
    name: CatalogueName


DEFINITION = TypeAdapter(Fixed | Free)


class StoredOption(OptionIdentity):
    values: dict[CatalogueName, int | Decimal | bool]


StoredVariation = OptionList[StoredOption]


def _immutable(*args, **kwargs):
    raise TypeError("Published tariff variations are immutable")


class _StoredRecord(dict):
    __setitem__ = __delitem__ = __ior__ = clear = pop = popitem = setdefault = update = _immutable

    def __deepcopy__(self, memo):
        return deepcopy(dict(self), memo)

    def __reduce__(self):
        return type(self), (dict(self),)


class _StoredList(list):
    __setitem__ = __delitem__ = __iadd__ = __imul__ = append = extend = insert = _immutable
    clear = pop = remove = reverse = sort = _immutable

    def __deepcopy__(self, memo):
        return deepcopy(list(self), memo)

    def __reduce__(self):
        return type(self), (list(self),)


def stored_terms(value):
    """Detach published terms from the draft. A deep copy is editable for a new plan."""
    if isinstance(value, dict):
        return _StoredRecord({k: stored_terms(v) for k, v in value.items()})
    if isinstance(value, list):
        return _StoredList(stored_terms(item) for item in value)
    return value


def same_values(x, y):
    """Compare JSON recursively without treating False, 0 and Decimal('0') as equal."""
    if isinstance(x, dict) and isinstance(y, dict):
        return x.keys() == y.keys() and all(same_values(x[k], y[k]) for k in x)
    if isinstance(x, list) and isinstance(y, list):
        return len(x) == len(y) and all(same_values(a, b) for a, b in zip(x, y, strict=True))
    if isinstance(x, Decimal) and isinstance(y, Decimal):
        return x.as_tuple() == y.as_tuple()
    return type(x) is type(y) and x == y


def validate_values(schema, values):
    if values.keys() != schema.keys():
        raise ValueError("Tariff values must include exactly the declared fields")
    for name, kind in schema.items():
        value = values[name]
        if isinstance(kind, dict):
            if not isinstance(value, dict):
                raise ValueError(f"Tariff field {name!r} must be a variation")
            if kind["mode"] == "fixed" and kind["options"] != [
                {"name": option["name"], "key": option["key"]} for option in value["options"]
            ]:
                raise ValueError("Fixed options must match the tariff type")
            fields = {field["name"]: field["kind"] for field in kind["fields"]}
            for option in value["options"]:
                # Fixed names have already been checked against the immutable
                # type, possibly published with a newer Unicode database.
                label = option["name"]
                if kind["mode"] == "free" and (label != label.strip() or not has_text(label)):
                    raise ValueError("Free option names must be nonempty and trimmed")
                validate_values(fields, option["values"])
        elif type(value) is not SCALARS[kind]:
            raise ValueError(f"Tariff field {name!r} must be {kind}")
        elif isinstance(value, Decimal) and not value.is_finite():
            raise ValueError(f"Tariff field {name!r} must be finite")


def map_option(option, scalar):
    return {**option, "values": {k: scalar(v) for k, v in option["values"].items()}}


def map_variation(item, scalar):
    return {**item, "options": [map_option(option, scalar) for option in item["options"]]}


def map_values(values, scalar):
    """Transform only scalar slots, never option names, keys or defaults."""
    return {
        name: map_variation(item, scalar) if isinstance(item, dict) else scalar(item)
        for name, item in values.items()
    }


def wire_value(value):
    if isinstance(value, bool):
        return value
    # Preserve fixed-point prices without expanding extreme exponents.
    if isinstance(value, Decimal) and -100 <= value.as_tuple().exponent <= 0:
        return format(value, "f")
    return str(value)


def wire_fields(schema):
    return [
        {"name": name, **(kind if isinstance(kind, dict) else {"kind": kind})}
        for name, kind in schema.items()
    ]
