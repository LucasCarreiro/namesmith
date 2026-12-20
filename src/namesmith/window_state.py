from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from .errors import RuleError
from .rules import Rules
from .storage import window_path, write_json


@dataclass
class WindowState:
    rules: Rules = field(default_factory=Rules)
    folder: str = ""
    skip_problems: bool = False

    def to_dict(self) -> dict[str, object]:
        return {"rules": self.rules.to_dict(), "folder": self.folder, "skip_problems": self.skip_problems}


def load_window_state(path: str | os.PathLike[str] | None = None) -> WindowState:
    target = Path(path) if path is not None else window_path()
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return WindowState()
    if not isinstance(data, dict):
        return WindowState()
    state = WindowState()
    try:
        state.rules = Rules.from_dict(data.get("rules", {}))
    except (RuleError, TypeError):
        state.rules = Rules()
    folder = data.get("folder", "")
    if isinstance(folder, str):
        state.folder = folder
    skip = data.get("skip_problems", False)
    if isinstance(skip, bool):
        state.skip_problems = skip
    return state


def save_window_state(state: WindowState, path: str | os.PathLike[str] | None = None) -> bool:
    target = Path(path) if path is not None else window_path()
    try:
        write_json(target, state.to_dict())
    except OSError:
        return False
    return True
