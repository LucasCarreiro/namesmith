from __future__ import annotations

import json
import os
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Iterable

from .errors import JournalError
from .storage import journal_path, set_aside, write_json

FORMAT = 1
KEEP = 200


@dataclass(frozen=True)
class Batch:
    id: int
    when: str
    moves: tuple[tuple[str, str], ...]
    undone: bool = False

    @property
    def count(self) -> int:
        return len(self.moves)

    @property
    def folders(self) -> tuple[str, ...]:
        seen: dict[str, None] = {}
        for _old, new in self.moves:
            seen.setdefault(os.path.dirname(new), None)
        return tuple(seen)

    @property
    def moment(self) -> datetime | None:
        try:
            return datetime.fromisoformat(self.when)
        except ValueError:
            return None

    def reverse_pairs(self) -> list[tuple[str, str]]:
        return [(new, old) for old, new in self.moves]

    def to_dict(self) -> dict[str, object]:
        return {
            "id": self.id,
            "when": self.when,
            "undone": self.undone,
            "moves": [[old, new] for old, new in self.moves],
        }


class Journal:
    def __init__(self, path: str | os.PathLike[str] | None = None) -> None:
        self.path = Path(path) if path is not None else journal_path()
        self.notice = ""

    def batches(self) -> list[Batch]:
        try:
            raw = self.path.read_text(encoding="utf-8")
        except (FileNotFoundError, NotADirectoryError):
            return []
        except OSError as error:
            raise JournalError(f"Could not read the journal at {self.path}: {error.strerror or error}") from None
        try:
            return _decode(json.loads(raw))
        except (ValueError, TypeError, KeyError):
            spare = set_aside(self.path)
            self.notice = f"The journal file was damaged and has been kept as {spare.name}; starting a new one"
            return []

    def record(self, moves: Iterable[tuple[str | os.PathLike[str], str | os.PathLike[str]]]) -> Batch:
        batches = self.batches()
        number = max((batch.id for batch in batches), default=0) + 1
        batch = Batch(
            id=number,
            when=datetime.now().replace(microsecond=0).isoformat(),
            moves=tuple((os.fspath(old), os.fspath(new)) for old, new in moves),
        )
        if not batch.moves:
            raise JournalError("A batch needs at least one renamed file")
        self._save((batches + [batch])[-KEEP:])
        return batch

    def get(self, batch_id: int) -> Batch:
        for batch in self.batches():
            if batch.id == batch_id:
                return batch
        raise JournalError(f"There is no batch {batch_id} in the journal")

    def last(self) -> Batch | None:
        for batch in reversed(self.batches()):
            if not batch.undone:
                return batch
        return None

    def settle_undo(self, batch_id: int, restored: Iterable[tuple[str | os.PathLike[str], str | os.PathLike[str]]]) -> Batch:
        back = {(os.fspath(new), os.fspath(old)) for new, old in restored}
        batches = self.batches()
        for position, batch in enumerate(batches):
            if batch.id != batch_id:
                continue
            remaining = tuple((old, new) for old, new in batch.moves if (new, old) not in back)
            updated = replace(batch, moves=remaining or batch.moves, undone=not remaining)
            batches[position] = updated
            self._save(batches)
            return updated
        raise JournalError(f"There is no batch {batch_id} in the journal")

    def _save(self, batches: list[Batch]) -> None:
        data = {"format": FORMAT, "batches": [batch.to_dict() for batch in batches]}
        try:
            write_json(self.path, data)
        except OSError as error:
            raise JournalError(f"Could not save the journal at {self.path}: {error.strerror or error}") from None


def _decode(data: object) -> list[Batch]:
    if not isinstance(data, dict) or not isinstance(data.get("batches"), list):
        raise ValueError("not a journal")
    batches = []
    for entry in data["batches"]:
        if not isinstance(entry, dict):
            raise ValueError("bad batch")
        number, when, undone, moves = entry["id"], entry["when"], entry.get("undone", False), entry["moves"]
        if isinstance(number, bool) or not isinstance(number, int) or not isinstance(when, str):
            raise ValueError("bad batch")
        if not isinstance(undone, bool) or not isinstance(moves, list) or not moves:
            raise ValueError("bad batch")
        pairs = []
        for move in moves:
            if not isinstance(move, list) or len(move) != 2 or not all(isinstance(part, str) for part in move):
                raise ValueError("bad move")
            pairs.append((move[0], move[1]))
        batches.append(Batch(number, when, tuple(pairs), undone))
    return batches
