from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from PyQt6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PyQt6.QtGui import QBrush, QColor, QFont, QPalette
from PyQt6.QtWidgets import QApplication

from ..plan import PROBLEMS, RENAME, SAME, Plan

NUMBER, CURRENT, NEW, STATUS = range(4)
HEADERS = ("#", "Current name", "New name", "Status")


@dataclass(frozen=True)
class Row:
    source: Path
    target: str
    status: str
    note: str


def _dark() -> bool:
    app = QApplication.instance()
    if app is None:
        return False
    return app.palette().color(QPalette.ColorRole.Window).lightness() < 128


def problem_color() -> QColor:
    return QColor(239, 110, 107) if _dark() else QColor(190, 33, 33)


def change_color() -> QColor:
    return QColor(110, 200, 130) if _dark() else QColor(25, 120, 55)


def quiet_color() -> QColor:
    app = QApplication.instance()
    if app is None:
        return QColor(128, 128, 128)
    return app.palette().color(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text)


class PlanModel(QAbstractTableModel):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._rows: list[Row] = []

    def show_plan(self, plan: Plan) -> None:
        rows = []
        for item in plan.items:
            if item.status == RENAME:
                note = "Rename"
            elif item.status == SAME:
                note = "Unchanged"
            else:
                note = item.reason
            target = item.new_name if item.target != item.source or item.status == SAME else ""
            rows.append(Row(item.source, target, item.status, note))
        self._replace(rows)

    def show_files(self, files: Iterable[Path], note: str) -> None:
        self._replace([Row(Path(path), "", "", note) for path in files])

    def row(self, position: int) -> Row:
        return self._rows[position]

    def rows(self) -> list[Row]:
        return list(self._rows)

    def _replace(self, rows: list[Row]) -> None:
        self.beginResetModel()
        self._rows = rows
        self.endResetModel()

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(HEADERS)

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return HEADERS[section]
        return None

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < len(self._rows):
            return None
        row = self._rows[index.row()]
        column = index.column()
        if role == Qt.ItemDataRole.DisplayRole:
            return (str(index.row() + 1), row.source.name, row.target, row.note)[column]
        if role == Qt.ItemDataRole.ToolTipRole:
            lines = [str(row.source)]
            if row.target and row.status == RENAME:
                lines.append(f"New name: {row.target}")
            if row.status in PROBLEMS:
                lines.append(row.note)
            return "\n".join(lines)
        if role == Qt.ItemDataRole.TextAlignmentRole and column == NUMBER:
            return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        if role == Qt.ItemDataRole.ForegroundRole:
            return self._color(row, column)
        if role == Qt.ItemDataRole.FontRole and column == NEW and row.status == RENAME:
            font = QFont()
            font.setBold(True)
            return font
        return None

    def _color(self, row: Row, column: int) -> QBrush | None:
        if column == NUMBER:
            return QBrush(quiet_color())
        if row.status in PROBLEMS and column in (NEW, STATUS):
            return QBrush(problem_color())
        if row.status == RENAME and column == NEW:
            return QBrush(change_color())
        if row.status in (SAME, "") and column in (NEW, STATUS):
            return QBrush(quiet_color())
        return None
