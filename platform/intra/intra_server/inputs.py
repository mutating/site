"""Typed input for the catalogue. Never round monetary values through JSON floats."""

import re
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
)

Name = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=200, pattern=r"^[^\x00]+$"),
]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class FieldInput(Input):
    name: Annotated[str, StringConstraints(min_length=1, pattern=r"^[^\x00]+$")]
    kind: Literal["int", "decimal", "bool"]


class TypeInput(Input):
    name: Name
    fields: list[FieldInput]

    def schema_fields(self):
        schema = {}
        for field in self.fields:
            key = field.name.strip()
            if not key:
                raise HTTPException(422, "У каждого поля должно быть название.")
            if key in schema:
                raise HTTPException(422, f"Название поля «{key}» повторяется.")
            schema[key] = field.kind
        return schema


class PlanInput(Input):
    name: Name
    published_at: AwareDatetime | None = None
    values: dict[str, StrictStr | StrictBool]
    confirm_accounts: Annotated[int, Field(strict=True, ge=0)] | None = None
    confirm_change: StrictBool = False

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
