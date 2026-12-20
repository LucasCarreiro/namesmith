from __future__ import annotations

import threading

from PyQt6.QtCore import QObject, pyqtSignal, pyqtSlot

from ..apply import FAILED, Outcome, apply_plan
from ..plan import Plan


class RenameWorker(QObject):
    progressed = pyqtSignal(int, int)
    done = pyqtSignal(object)

    def __init__(self, plan: Plan) -> None:
        super().__init__()
        self._plan = plan
        self._stop = threading.Event()

    @property
    def stopping(self) -> bool:
        return self._stop.is_set()

    def stop(self) -> None:
        self._stop.set()

    @pyqtSlot()
    def run(self) -> None:
        try:
            outcome = apply_plan(self._plan, on_progress=self.progressed.emit, should_stop=self._stop.is_set)
        except Exception as error:
            outcome = Outcome(FAILED, error=str(error) or error.__class__.__name__)
        self.done.emit(outcome)
