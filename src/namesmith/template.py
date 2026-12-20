from __future__ import annotations

import difflib
from dataclasses import dataclass
from datetime import datetime

from .errors import TemplateError

FIELDS = {
    "name": "current name without the extension",
    "n": "running number",
    "date": "date the file was last modified",
    "parent": "name of the folder the file is in",
}
DEFAULT_DATE_FORMAT = "%Y-%m-%d"
WIDEST_NUMBER = 12
_SAMPLE_MOMENT = datetime(2001, 2, 3, 4, 5, 6)


@dataclass(frozen=True)
class Text:
    value: str


@dataclass(frozen=True)
class Field:
    name: str
    option: str | None
    position: int


@dataclass(frozen=True)
class Values:
    name: str
    number: int
    width: int
    modified: datetime | None
    parent: str


class Template:
    def __init__(self, source: str) -> None:
        if not source.strip():
            raise TemplateError("The pattern is empty; use {name} to keep the current names", 0)
        self.source = source
        self.parts = tuple(_parse(source))

    def uses(self, field: str) -> bool:
        return any(isinstance(part, Field) and part.name == field for part in self.parts)

    def render(self, values: Values) -> str:
        pieces = []
        for part in self.parts:
            if isinstance(part, Text):
                pieces.append(part.value)
            else:
                pieces.append(_value_of(part, values))
        return "".join(pieces)

    def __repr__(self) -> str:
        return f"Template({self.source!r})"


def field_list() -> str:
    return ", ".join("{" + name + "}" for name in FIELDS)


def _value_of(field: Field, values: Values) -> str:
    if field.name == "name":
        return values.name
    if field.name == "parent":
        return values.parent
    if field.name == "n":
        width = int(field.option) if field.option else values.width
        return f"{values.number:0{max(width, 1)}d}"
    if values.modified is None:
        return ""
    return values.modified.strftime(field.option or DEFAULT_DATE_FORMAT)


def _parse(source: str) -> list[Text | Field]:
    parts: list[Text | Field] = []
    text: list[str] = []
    index = 0
    while index < len(source):
        char = source[index]
        if char == "{":
            if source.startswith("{{", index):
                text.append("{")
                index += 2
                continue
            close = source.find("}", index + 1)
            if close == -1:
                raise TemplateError(
                    f"The '{{' at position {index + 1} is never closed; write '{{{{' for a literal brace",
                    index,
                )
            inner = source.find("{", index + 1, close)
            if inner != -1:
                raise TemplateError(
                    f"The '{{' at position {index + 1} is never closed; write '{{{{' for a literal brace",
                    index,
                )
            if text:
                parts.append(Text("".join(text)))
                text = []
            parts.append(_field(source[index + 1 : close], index))
            index = close + 1
            continue
        if char == "}":
            if source.startswith("}}", index):
                text.append("}")
                index += 2
                continue
            raise TemplateError(
                f"The '}}' at position {index + 1} has no opening brace; write '}}}}' for a literal brace",
                index,
            )
        text.append(char)
        index += 1
    if text:
        parts.append(Text("".join(text)))
    return parts


def _field(body: str, position: int) -> Field:
    name, colon, option = body.partition(":")
    if not name:
        raise TemplateError(
            f"Empty field at position {position + 1}; use one of {field_list()}", position
        )
    if name not in FIELDS:
        guess = difflib.get_close_matches(name.lower(), list(FIELDS), n=1, cutoff=0.5)
        hint = f"did you mean {{{guess[0]}}}?" if guess else f"use one of {field_list()}"
        raise TemplateError(f"Unknown field {{{name}}} at position {position + 1}; {hint}", position)
    if name in {"name", "parent"}:
        if colon:
            raise TemplateError(f"{{{name}}} takes no options", position)
        return Field(name, None, position)
    if name == "n":
        if not colon:
            return Field(name, None, position)
        if not (option.isascii() and option.isdigit()) or not 1 <= int(option) <= WIDEST_NUMBER:
            raise TemplateError(
                f"The width in {{n:{option}}} must be a whole number from 1 to {WIDEST_NUMBER}", position
            )
        return Field(name, str(int(option)), position)
    if not colon:
        return Field(name, None, position)
    if not option:
        raise TemplateError(
            "{date:} needs a format after the colon, such as {date:%Y-%m-%d}", position
        )
    try:
        _SAMPLE_MOMENT.strftime(option)
    except (ValueError, UnicodeError) as error:
        raise TemplateError(f"The date format '{option}' is not valid: {error}", position) from None
    return Field(name, option, position)
