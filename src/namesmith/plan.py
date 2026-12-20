from __future__ import annotations

import os
import stat
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Iterable

from . import names
from .rules import Renamer, Rules

RENAME = "rename"
SAME = "same"
DUPLICATE = "duplicate"
EXISTS = "exists"
INVALID = "invalid"
MISSING = "missing"
PROBLEMS = frozenset({DUPLICATE, EXISTS, INVALID, MISSING})


@dataclass(frozen=True)
class Item:
    source: Path
    target: Path
    status: str
    reason: str = ""
    new_name: str = ""

    def __post_init__(self) -> None:
        if not self.new_name:
            object.__setattr__(self, "new_name", self.target.name)

    @property
    def problem(self) -> bool:
        return self.status in PROBLEMS

    @property
    def changes(self) -> bool:
        return self.status == RENAME

    def to_dict(self) -> dict[str, str]:
        return {
            "source": str(self.source),
            "target": str(self.target),
            "new_name": self.new_name,
            "status": self.status,
            "reason": self.reason,
        }


@dataclass(frozen=True)
class Plan:
    items: tuple[Item, ...] = ()
    skipping: bool = False

    @property
    def changes(self) -> tuple[Item, ...]:
        return tuple(item for item in self.items if item.changes)

    @property
    def problems(self) -> tuple[Item, ...]:
        return tuple(item for item in self.items if item.problem)

    @property
    def unchanged(self) -> tuple[Item, ...]:
        return tuple(item for item in self.items if item.status == SAME)

    @property
    def ready(self) -> bool:
        return bool(self.changes) and (self.skipping or not self.problems)

    def counts(self) -> dict[str, int]:
        return {
            "rename": len(self.changes),
            "same": len(self.unchanged),
            "problems": len(self.problems),
        }

    def summary(self) -> str:
        counts = self.counts()
        if not self.items:
            return "No files"
        pieces = [f"{counts['rename']} to rename"]
        if counts["same"]:
            pieces.append(f"{counts['same']} unchanged")
        if counts["problems"]:
            word = "problem" if counts["problems"] == 1 else "problems"
            verb = "skipped" if self.skipping else ""
            pieces.append(f"{counts['problems']} {word}" + (f" {verb}" if verb else ""))
        return ", ".join(pieces)

    def find(self, source: str | os.PathLike[str]) -> Item | None:
        wanted = os.path.abspath(source)
        for item in self.items:
            if str(item.source) == wanted:
                return item
        return None

    def without_problems(self) -> Plan:
        entries = [
            _Entry(str(item.source), str(item.target), item.status, item.reason, item.new_name) for item in self.items
        ]
        _settle(entries, check_disk=False, iterate=True)
        return Plan(tuple(entry.item() for entry in entries), skipping=True)


@dataclass(eq=False)
class _Entry:
    source: str
    target: str
    status: str
    reason: str = ""
    name: str = ""

    def item(self) -> Item:
        return Item(Path(self.source), Path(self.target), self.status, self.reason, self.name)


@dataclass(frozen=True)
class _Info:
    path: str
    present: bool
    is_folder: bool = False
    modified: float = 0.0
    size: int = 0
    stamp: datetime | None = field(default=None, compare=False)


def build_plan(paths: Iterable[str | os.PathLike[str]], rules: Rules | None = None) -> Plan:
    rules = rules or Rules()
    renamer = Renamer(rules)
    infos = _arrange([_inspect(path) for path in _unique(paths)], rules)
    numbers = _numbers(infos, rules)
    width = _width(numbers, rules.padding)
    entries = []
    for info, number in zip(infos, numbers):
        entries.append(_entry_for(info, number, width, renamer))
    _settle(entries, check_disk=True, iterate=False)
    return Plan(tuple(entry.item() for entry in entries))


def plan_moves(pairs: Iterable[tuple[str | os.PathLike[str], str | os.PathLike[str]]]) -> Plan:
    entries = []
    seen = set()
    for source, target in pairs:
        source_text = os.path.abspath(source)
        target_text = os.path.abspath(target)
        if source_text in seen:
            continue
        seen.add(source_text)
        if not os.path.lexists(source_text):
            entries.append(_Entry(source_text, source_text, MISSING, "The file is no longer there"))
            continue
        if source_text == target_text:
            entries.append(_Entry(source_text, target_text, SAME))
            continue
        problem = names.name_problem(os.path.basename(target_text))
        if problem:
            entries.append(_Entry(source_text, target_text, INVALID, problem))
        else:
            entries.append(_Entry(source_text, target_text, RENAME))
    _settle(entries, check_disk=True, iterate=False)
    return Plan(tuple(entry.item() for entry in entries))


def _unique(paths: Iterable[str | os.PathLike[str]]) -> list[str]:
    seen: dict[str, None] = {}
    for path in paths:
        seen.setdefault(os.path.abspath(os.fspath(path)), None)
    return list(seen)


def _inspect(path: str) -> _Info:
    try:
        details = os.lstat(path)
    except OSError:
        return _Info(path, present=False)
    try:
        stamp = datetime.fromtimestamp(details.st_mtime)
    except (OverflowError, OSError, ValueError):
        stamp = None
    return _Info(
        path,
        present=True,
        is_folder=stat.S_ISDIR(details.st_mode),
        modified=details.st_mtime,
        size=details.st_size,
        stamp=stamp,
    )


def _arrange(infos: list[_Info], rules: Rules) -> list[_Info]:
    def by_name(info: _Info) -> tuple:
        return names.natural_key(os.path.basename(info.path)), info.path

    if rules.order == "name":
        arranged = sorted(infos, key=by_name)
    elif rules.order == "modified":
        arranged = sorted(infos, key=lambda info: (info.modified, by_name(info)))
    elif rules.order == "size":
        arranged = sorted(infos, key=lambda info: (info.size, by_name(info)))
    else:
        arranged = list(infos)
    if rules.reverse:
        arranged.reverse()
    return arranged


def _numbers(infos: list[_Info], rules: Rules) -> list[int]:
    counters: dict[str, int] = defaultdict(int)
    numbers = []
    for position, info in enumerate(infos):
        if rules.per_folder:
            folder = os.path.dirname(info.path)
            position = counters[folder]
            counters[folder] += 1
        numbers.append(rules.start + rules.step * position)
    return numbers


def _width(numbers: list[int], padding: int | None) -> int:
    if padding is None:
        return len(str(max(numbers))) if numbers else 1
    return max(padding, 1)


def _entry_for(info: _Info, number: int, width: int, renamer: Renamer) -> _Entry:
    if not info.present:
        return _Entry(info.path, info.path, MISSING, "The file is no longer there")
    if info.is_folder:
        return _Entry(info.path, info.path, INVALID, "Folders are not renamed, only files")
    folder, current = os.path.split(info.path)
    new = renamer.new_name(
        current,
        number=number,
        width=width,
        modified=info.stamp,
        parent=os.path.basename(folder),
    )
    target = os.path.join(folder, new)
    if new == current:
        return _Entry(info.path, target, SAME, name=new)
    if not new:
        return _Entry(info.path, info.path, INVALID, "The new name would be empty", name="")
    problem = names.name_problem(new)
    if problem:
        return _Entry(info.path, target, INVALID, problem, name=new)
    return _Entry(info.path, target, RENAME, name=new)


def _spot(path: str) -> tuple[str, str]:
    folder, name = os.path.split(path)
    return os.path.normcase(folder), names.name_key(name)


def _settle(entries: list[_Entry], *, check_disk: bool, iterate: bool) -> None:
    moving = {entry for entry in entries if entry.status == RENAME}
    if check_disk:
        _check_disk(entries, moving)
    while True:
        verdicts = _check_spots(entries, moving)
        for entry, status, reason in verdicts:
            entry.status = status
            entry.reason = reason
        if not iterate or not verdicts:
            return
        moving = {entry for entry in entries if entry.status == RENAME}


def _check_spots(entries: list[_Entry], moving: set[_Entry]) -> list[tuple[_Entry, str, str]]:
    spots: dict[tuple[str, str], list[_Entry]] = defaultdict(list)
    for entry in entries:
        spots[_spot(entry.target if entry in moving else entry.source)].append(entry)
    verdicts = []
    for entry in entries:
        if entry not in moving or entry.status != RENAME:
            continue
        others = [other for other in spots[_spot(entry.target)] if other is not entry]
        if not others:
            continue
        movers = [other for other in others if other in moving]
        if movers:
            name = os.path.basename(movers[0].source)
            verdicts.append((entry, DUPLICATE, f"Same new name as '{name}'"))
        else:
            name = os.path.basename(others[0].source)
            verdicts.append((entry, EXISTS, f"Taken by '{name}', which keeps its name"))
    return verdicts


def _check_disk(entries: list[_Entry], moving: set[_Entry]) -> None:
    in_batch: dict[str, set[str]] = defaultdict(set)
    for entry in entries:
        folder, name = os.path.split(entry.source)
        in_batch[os.path.normcase(folder)].add(name)
    listings: dict[str, dict[str, list[str]] | None] = {}
    for entry in entries:
        if entry not in moving:
            continue
        folder, name = os.path.split(entry.target)
        folder_key = os.path.normcase(folder)
        if folder_key not in listings:
            listings[folder_key] = _listing(folder)
        listing = listings[folder_key]
        if listing is None:
            clashes = [name] if os.path.lexists(entry.target) else []
        else:
            clashes = listing.get(names.name_key(name), [])
        clashes = [clash for clash in clashes if clash not in in_batch[folder_key]]
        if clashes:
            entry.status = EXISTS
            entry.reason = f"'{clashes[0]}' already exists in this folder"


def _listing(folder: str) -> dict[str, list[str]] | None:
    try:
        found = os.listdir(folder)
    except OSError:
        return None
    listing: dict[str, list[str]] = defaultdict(list)
    for name in found:
        listing[names.name_key(name)].append(name)
    return listing
