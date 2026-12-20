from __future__ import annotations

import os
import sys
from typing import Iterable

from PyQt6.QtWidgets import QApplication

from ..journal import Journal
from .window import TITLE, RenamerWindow, make_icon


def application() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([sys.argv[0] if sys.argv else TITLE])
    app.setApplicationName(TITLE)
    app.setApplicationDisplayName(TITLE)
    app.setWindowIcon(make_icon())
    app.setStyle("Fusion")
    return app


def build_window(
    paths: Iterable[str | os.PathLike[str]] = (),
    *,
    journal: Journal | None = None,
    state_path: str | os.PathLike[str] | None = None,
) -> RenamerWindow:
    application()
    window = RenamerWindow(journal=journal, state_path=state_path)
    paths = list(paths)
    if paths:
        window.add_paths(paths)
    return window


def run_window(paths: Iterable[str | os.PathLike[str]] = ()) -> int:
    app = application()
    window = build_window(paths)
    window.show()
    return app.exec()


def launch() -> None:
    sys.exit(run_window(sys.argv[1:]))
