"""Typed input for the catalogue. Never round monetary values through JSON floats."""

import re
from datetime import UTC
from decimal import Decimal, InvalidOperation
from typing import Annotated, Literal

from fastapi import HTTPException
from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictStr,
    StringConstraints,
    field_validator,
)


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


# Require valid Unicode text without NULs for every stored catalogue name.
CatalogueName = Annotated[StrictStr, StringConstraints(pattern=r"^[^\x00]*$")]


def has_text(value):
    return any(char.isprintable() and not char.isspace() for char in value)


class NamedInput(Input):
    name: CatalogueName

    def stored_name(self, previous=None):
        # Legacy records can be unnamed. Editing values must not rename them.
        if self.name == previous:
            return self.name
        name = self.name.strip()
        if len(name) > 200 or not has_text(name):
            raise HTTPException(422, "Укажите название длиной от 1 до 200 символов.")
        return name


class FieldInput(Input):
    name: CatalogueName
    kind: Literal["int", "decimal", "bool"]


class TypeInput(NamedInput):
    fields: list[FieldInput]

    def schema_fields(self, existing=()):
        schema = {}
        names = {}
        for field in self.fields:
            # Existing fields can include surrounding spaces. The platform
            # associates descriptions with the exact stored key.
            name = field.name.strip()
            key = field.name if field.name in existing else name
            if not name or (key not in existing and not has_text(name)):
                raise HTTPException(422, "У каждого поля должно быть название.")
            if key in schema or (
                name in names and (key not in existing or names[name] not in existing)
            ):
                raise HTTPException(422, f"Название поля «{key}» повторяется.")
            names[name] = key
            schema[key] = field.kind
        return schema


class PlanInput(NamedInput):
    published_at: AwareDatetime | None = None
    values: dict[str, StrictStr | StrictBool]
    confirm_accounts: Annotated[int, Field(strict=True, ge=0)] | None = None
    confirm_change: StrictBool = False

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
        if self.values.keys() != schema.keys():
            raise HTTPException(422, "Заполните все поля выбранного типа и уберите лишние.")
        return {key: parse(key, kind, self.values[key]) for key, kind in schema.items()}


def parse(key, kind, raw):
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
    raise HTTPException(422, f"Укажите {label[kind]} для поля «{key}».")
