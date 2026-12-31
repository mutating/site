"""Typed input for the catalogue. Never round monetary values through JSON floats."""

import re
from datetime import UTC
from decimal import Decimal, InvalidOperation
from typing import Annotated

from fastapi import HTTPException
from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictStr,
    field_validator,
)

from throng_api.tariff_variations import (
    MAX_VARIATION_NAME_BYTES,
    CatalogueName,
    FixedField,
    FreeField,
    Option,
    OptionKey,
    ScalarField,
    StrictRecord,
    has_text,
)


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NamedInput(Input):
    name: CatalogueName

    def stored_name(self):
        name = self.name.strip()
        if len(name) > 200 or not has_text(name):
            raise HTTPException(422, "Укажите название длиной от 1 до 200 символов.")
        return name


class TypeInput(NamedInput):
    fields: list[ScalarField | FixedField | FreeField]

    def schema_fields(self):
        schema = {}
        for field in self.fields:
            name = field.name.strip()
            if not has_text(name):
                raise HTTPException(422, "У каждого поля должно быть название.")
            if name in schema:
                raise HTTPException(422, f"Название поля «{name}» повторяется.")
            if not isinstance(field, ScalarField) and len(name.encode()) > MAX_VARIATION_NAME_BYTES:
                raise HTTPException(
                    422, f"Сократите название вариации до {MAX_VARIATION_NAME_BYTES} байт в UTF-8."
                )
            schema[name] = (
                field.kind if isinstance(field, ScalarField) else field.model_dump(exclude={"name"})
            )
        return schema


ScalarInput = StrictStr | StrictBool
OptionValues = dict[CatalogueName, ScalarInput] | list[ScalarInput]


class FixedValues(StrictRecord):
    key: OptionKey
    values: OptionValues


class FreeValues(Option):
    values: OptionValues


class VariationInput(StrictRecord):
    options: list[FixedValues | FreeValues] = Field(min_length=1)
    default: OptionKey | None = None

    def typed_options(self, variation, definition):
        by_key = {item.key: item for item in self.options}
        if len(by_key) != len(self.options):
            raise HTTPException(422, "Ключи опций в одной вариации должны различаться.")
        if definition["mode"] == "fixed":
            names = {item["key"]: item["name"] for item in definition["options"]}
            if names.keys() != by_key.keys() or not all(
                isinstance(o, FixedValues) for o in self.options
            ):
                raise HTTPException(
                    422, "Заполните все опции типа без изменения их состава и названий."
                )
        else:
            if not all(isinstance(o, FreeValues) for o in self.options):
                raise HTTPException(422, "Укажите название каждой опции.")
            names = {item.key: item.name for item in self.options}
        default = self.default if "default" in self.model_fields_set else definition.get("default")
        if default not in names:
            raise HTTPException(422, "Выберите одну из опций по умолчанию.")
        schema = {field["name"]: field["kind"] for field in definition["fields"]}
        options = []
        for key, name in names.items():
            try:
                values = typed_values(schema, by_key[key].values)
            except HTTPException as error:
                raise HTTPException(
                    422, f"Вариация {variation}, опция «{name}» ({key}). {error.detail}"
                ) from error
            options.append({"name": name, "key": key, "values": values})
        return {"default": default, "options": options}


class PlanInput(NamedInput):
    published_at: AwareDatetime | None = None
    values: dict[CatalogueName, ScalarInput | VariationInput]
    confirm_accounts: Annotated[int, Field(strict=True, ge=0)] | None = None
    # Tabs opened before editing was removed send this flag on every creation.
    confirm_change: StrictBool = False

    @field_validator("confirm_change")
    @classmethod
    def creation_only(cls, value):
        if value:
            raise ValueError("Tariffs cannot be edited")
        return value

    @field_validator("published_at", mode="before")
    @classmethod
    def publication_format(cls, value):
        # AwareDatetime accepts timestamps and truncates excess precision.
        # Only accept calendar instants representable by the publication column.
        if value is not None and (
            not isinstance(value, str)
            or not re.fullmatch(
                r"\d{4}-\d{2}-\d{2}[Tt ]\d{2}:\d{2}(?::\d{2}(?:[.,]\d{1,6})?)?"
                r"(?:[Zz]|[+-]\d{2}:?\d{2})",
                value,
            )
        ):
            raise ValueError(
                "Expected an ISO date and time with offset and at most six fractional digits"
            )
        return value

    @field_validator("published_at")
    @classmethod
    def publication_in_utc(cls, value):
        try:
            return value.astimezone(UTC) if value is not None else None
        except OverflowError as error:
            raise ValueError("Publication is outside the UTC datetime range") from error

    def typed_values(self, schema):
        return typed_values(schema, self.values)


def typed_values(schema, values):
    # The immutable variation defines the order for compact rows from Intra.
    if isinstance(values, list):
        if len(values) != len(schema):
            raise HTTPException(422, "Укажите по одному значению для каждого поля опции.")
        values = dict(zip(schema, values, strict=True))
    if values.keys() != schema.keys():
        raise HTTPException(422, "Заполните все поля выбранного типа и уберите лишние.")
    result = {}
    for position, (key, kind) in enumerate(schema.items(), 1):
        # Keep the position outside the literal name. Another field may be named "Цена · №1".
        label = f"№{position} «{key}»"
        raw = values[key]
        if isinstance(kind, dict):
            if not isinstance(raw, VariationInput):
                raise HTTPException(422, f"Заполните опции вариации {label}.")
            result[key] = raw.typed_options(label, kind)
        else:
            result[key] = parse(label, kind, raw)
    return result


def parse(field, kind, raw):
    if kind == "bool" and isinstance(raw, bool):
        return raw
    if isinstance(raw, str):
        value = raw.strip()
        try:
            if kind == "int" and re.fullmatch(r"[+-]?[0-9]+", value):
                return int(value)
            if kind == "decimal" and re.fullmatch(
                r"[+-]?(?:[0-9]+(?:[.,][0-9]*)?|[.,][0-9]+)(?:[eE][+-]?[0-9]+)?", value
            ):
                number = Decimal(value.replace(",", "."))
                if number.is_finite():
                    return number
        except (ValueError, InvalidOperation):
            pass
    label = {"int": "целое число", "decimal": "десятичное число", "bool": "«Да» или «Нет»"}
    raise HTTPException(422, f"Укажите {label[kind]} для поля {field}.")
