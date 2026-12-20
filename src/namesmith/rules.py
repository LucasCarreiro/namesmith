from __future__ import annotations

import re
import warnings
from dataclasses import asdict, dataclass, fields
from datetime import datetime
from typing import Any, Mapping

from . import names
from .errors import RuleError
from .template import Template, Values

CASES = {
    "keep": "Keep as is",
    "lower": "lowercase",
    "upper": "UPPERCASE",
    "title": "Title Case",
    "slug": "slug-style",
}
EXTENSIONS = {
    "keep": "Keep",
    "lower": "lowercase",
    "upper": "UPPERCASE",
    "set": "Change to",
}
ORDERS = {
    "added": "Order added",
    "name": "Name",
    "modified": "Date modified",
    "size": "Size",
}
MAX_START = 1_000_000_000
MAX_STEP = 1_000_000
MAX_PADDING = 12


@dataclass(frozen=True)
class Rules:
    template: str = "{name}"
    find: str = ""
    replace: str = ""
    regex: bool = False
    match_case: bool = True
    case: str = "keep"
    extension: str = "keep"
    new_extension: str = ""
    start: int = 1
    step: int = 1
    padding: int | None = None
    per_folder: bool = False
    order: str = "added"
    reverse: bool = False

    def __post_init__(self) -> None:
        for name in ("template", "find", "replace", "new_extension"):
            if not isinstance(getattr(self, name), str):
                raise RuleError(f"'{name}' must be text")
        for name in ("regex", "match_case", "per_folder", "reverse"):
            if not isinstance(getattr(self, name), bool):
                raise RuleError(f"'{name}' must be true or false")
        _choose("case", self.case, CASES)
        _choose("extension", self.extension, EXTENSIONS)
        _choose("order", self.order, ORDERS)
        _whole("start", self.start, 0, MAX_START)
        _whole("step", self.step, 1, MAX_STEP)
        if self.padding is not None:
            _whole("padding", self.padding, 0, MAX_PADDING)
        if self.extension == "set":
            problem = names.extension_problem(names.normalize_extension(self.new_extension))
            if problem:
                raise RuleError(problem)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Rules:
        if not isinstance(data, Mapping):
            raise RuleError("Rules must be a mapping of names to values")
        known = {field.name for field in fields(cls)}
        unknown = sorted(set(data) - known)
        if unknown:
            raise RuleError(f"Unknown rule '{unknown[0]}'")
        return cls(**dict(data))


def _choose(label: str, value: object, options: Mapping[str, str]) -> None:
    if value not in options:
        raise RuleError(f"'{value}' is not a valid {label}; use one of: {', '.join(options)}")


def _whole(label: str, value: object, low: int, high: int) -> None:
    if isinstance(value, bool) or not isinstance(value, int):
        raise RuleError(f"'{label}' must be a whole number")
    if not low <= value <= high:
        raise RuleError(f"'{label}' must be between {low:,} and {high:,}")


class Renamer:
    def __init__(self, rules: Rules) -> None:
        self.rules = rules
        self.template = Template(rules.template)
        self.pattern = _compile_find(rules)
        self.new_extension = names.normalize_extension(rules.new_extension)

    def new_name(
        self,
        current: str,
        *,
        number: int,
        width: int,
        modified: datetime | None,
        parent: str,
    ) -> str:
        stem, extension = names.split_name(current)
        values = Values(
            name=self._replace(stem),
            number=number,
            width=width,
            modified=modified,
            parent=parent,
        )
        new_stem = _apply_case(self.template.render(values), self.rules.case).strip()
        if not new_stem:
            return ""
        return new_stem + self._extension(extension)

    def _replace(self, stem: str) -> str:
        if self.pattern is None:
            return stem
        replacement = self.rules.replace
        try:
            if self.rules.regex:
                return self.pattern.sub(replacement, stem)
            return self.pattern.sub(lambda match: replacement, stem)
        except (re.error, IndexError) as error:
            raise RuleError(f"The replacement '{replacement}' can't be used: {error}") from None

    def _extension(self, extension: str) -> str:
        mode = self.rules.extension
        if mode == "lower":
            return extension.lower()
        if mode == "upper":
            return extension.upper()
        if mode == "set":
            return self.new_extension
        return extension


def _compile_find(rules: Rules) -> re.Pattern[str] | None:
    if not rules.find:
        return None
    flags = 0 if rules.match_case else re.IGNORECASE
    if not rules.regex:
        return re.compile(re.escape(rules.find), flags)
    try:
        pattern = re.compile(rules.find, flags)
    except re.error as error:
        raise RuleError(f"The search pattern '{rules.find}' is not valid: {error}") from None
    _check_replacement(pattern, rules.replace)
    return pattern


def _check_replacement(pattern: re.Pattern[str], replacement: str) -> None:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            probe = re.compile(f"(?:{pattern.pattern})|", pattern.flags)
    except re.error:
        return
    try:
        probe.sub(replacement, "")
    except (re.error, IndexError) as error:
        raise RuleError(f"The replacement '{replacement}' can't be used: {error}") from None


def _apply_case(text: str, case: str) -> str:
    if case == "lower":
        return text.lower()
    if case == "upper":
        return text.upper()
    if case == "title":
        return names.title_case(text)
    if case == "slug":
        return names.slugify(text)
    return text
