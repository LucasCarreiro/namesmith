from __future__ import annotations

import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .errors import PlanError
from .plan import Plan

DONE = "done"
FAILED = "failed"
CANCELLED = "cancelled"

Progress = Callable[[int, int], None]
StopCheck = Callable[[], bool]
RenameCall = Callable[[str, str], None]


@dataclass(frozen=True)
class Outcome:
    status: str
    moves: tuple[tuple[Path, Path], ...] = ()
    error: str = ""
    stranded: tuple[tuple[Path, Path], ...] = field(default=())

    @property
    def ok(self) -> bool:
        return self.status == DONE

    @property
    def restored(self) -> bool:
        return self.status != DONE and not self.stranded

    def to_dict(self) -> dict[str, object]:
        return {
            "status": self.status,
            "renamed": [{"source": str(old), "target": str(new)} for old, new in self.moves],
            "error": self.error,
            "stranded": [{"now": str(now), "was": str(was)} for now, was in self.stranded],
        }


class _Stop(Exception):
    pass


class _Taken(Exception):
    pass


def apply_plan(
    plan: Plan,
    *,
    on_progress: Progress | None = None,
    should_stop: StopCheck | None = None,
    rename: RenameCall | None = None,
) -> Outcome:
    if not plan.ready:
        if not plan.changes:
            raise PlanError("There is nothing to rename")
        raise PlanError("The plan has problems; fix them or skip those files first")
    rename = rename or os.rename
    moves = [(str(item.source), str(item.target)) for item in plan.changes]
    total = len(moves) * 2
    token = secrets.token_hex(4)
    steps: list[tuple[int, str, str]] = []
    holding: list[str] = []

    def report() -> None:
        if on_progress is not None:
            on_progress(len(steps), total)

    def check() -> None:
        if should_stop is not None and should_stop():
            raise _Stop

    try:
        for index, (source, _target) in enumerate(moves):
            check()
            spare = _spare_name(source, token, index)
            rename(source, spare)
            steps.append((index, source, spare))
            holding.append(spare)
            report()
        for index, (_source, target) in enumerate(moves):
            check()
            if os.path.lexists(target):
                raise _Taken(target)
            rename(holding[index], target)
            steps.append((index, holding[index], target))
            report()
    except _Stop:
        return Outcome(CANCELLED, stranded=_roll_back(steps, moves, rename))
    except _Taken as taken:
        name = os.path.basename(str(taken))
        message = f"'{name}' appeared in the folder while renaming, so nothing was overwritten"
        return Outcome(FAILED, error=message, stranded=_roll_back(steps, moves, rename))
    except OSError as error:
        return Outcome(FAILED, error=_describe(error, moves, steps), stranded=_roll_back(steps, moves, rename))
    except Exception as error:
        message = f"Unexpected error: {str(error) or error.__class__.__name__}"
        return Outcome(FAILED, error=message, stranded=_roll_back(steps, moves, rename))
    return Outcome(DONE, moves=tuple((Path(source), Path(target)) for source, target in moves))


def _spare_name(source: str, token: str, index: int) -> str:
    folder = os.path.dirname(source)
    attempt = 0
    while True:
        suffix = f"-{attempt}" if attempt else ""
        spare = os.path.join(folder, f".namesmith-{token}-{index}{suffix}.part")
        if not os.path.lexists(spare):
            return spare
        attempt += 1


def _describe(error: OSError, moves: list[tuple[str, str]], steps: list[tuple[int, str, str]]) -> str:
    reason = error.strerror or str(error)
    finished = len(steps)
    if finished < len(moves):
        source = moves[finished][0]
        return f"Could not rename '{os.path.basename(source)}': {reason}"
    if finished < 2 * len(moves):
        source, target = moves[finished - len(moves)]
        return f"Could not rename '{os.path.basename(source)}' to '{os.path.basename(target)}': {reason}"
    return f"Renaming failed: {reason}"


def _roll_back(
    steps: list[tuple[int, str, str]],
    moves: list[tuple[str, str]],
    rename: RenameCall,
) -> tuple[tuple[Path, Path], ...]:
    stuck: dict[int, str] = {}
    for index, old, new in reversed(steps):
        if index in stuck:
            continue
        try:
            rename(new, old)
        except OSError:
            stuck[index] = new
    return tuple((Path(stuck[index]), Path(moves[index][0])) for index in sorted(stuck))
