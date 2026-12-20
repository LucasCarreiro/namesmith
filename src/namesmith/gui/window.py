from __future__ import annotations

import os
from pathlib import Path
from typing import Iterable

from PyQt6.QtCore import QSize, Qt, QThread, QTimer
from PyQt6.QtGui import (
    QAction,
    QCloseEvent,
    QColor,
    QDragEnterEvent,
    QDropEvent,
    QFont,
    QIcon,
    QKeySequence,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QShortcut,
)
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QTableView,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..apply import CANCELLED, DONE, Outcome
from ..selection import folder_files
from ..errors import CollectError, JournalError, RuleError
from ..journal import Batch, Journal
from ..plan import Plan, build_plan, plan_moves
from ..rules import CASES, EXTENSIONS, MAX_PADDING, MAX_STEP, ORDERS, Rules
from ..template import FIELDS
from ..window_state import WindowState, load_window_state, save_window_state
from .model import CURRENT, NEW, NUMBER, STATUS, PlanModel, problem_color
from .worker import RenameWorker

TITLE = "namesmith"
REFRESH_DELAY_MS = 80
MIN_NAME_WIDTH = 140
MAX_NAME_WIDTH = 320
MAX_START_IN_WINDOW = 999_999
FILE_FILTERS = (
    "All files (*)",
    "Images (*.jpg *.jpeg *.png *.gif *.webp *.heic *.tif *.tiff *.bmp *.dng *.cr2 *.nef *.arw)",
    "Audio (*.mp3 *.flac *.wav *.ogg *.opus *.m4a *.aac)",
    "Video (*.mp4 *.mov *.mkv *.avi *.webm *.m4v)",
    "Documents (*.pdf *.txt *.md *.rtf *.doc *.docx *.odt *.xls *.xlsx *.ods *.ppt *.pptx *.odp)",
    "Code (*.py *.js *.ts *.html *.css *.json *.toml *.yaml *.yml)",
)
FIELD_LABELS = {
    "name": "{name}  current name",
    "n": "{n}  number",
    "date": "{date}  date modified",
    "parent": "{parent}  folder name",
}
RENAMING = "rename"
UNDOING = "undo"


def make_icon() -> QIcon:
    icon = QIcon()
    for size in (16, 32, 64, 128, 256):
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        unit = size / 16
        shape = QPainterPath()
        shape.addRoundedRect(unit * 0.5, unit * 0.5, size - unit, size - unit, unit * 3, unit * 3)
        painter.fillPath(shape, QColor(48, 98, 196))
        pen = QPen(QColor(255, 255, 255), max(unit * 1.4, 1.0))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.drawLine(int(unit * 4), int(unit * 5.5), int(unit * 9), int(unit * 5.5))
        painter.drawLine(int(unit * 4), int(unit * 10.5), int(unit * 12), int(unit * 10.5))
        accent = QPen(QColor(255, 200, 70), max(unit * 1.4, 1.0))
        accent.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(accent)
        painter.drawLine(int(unit * 11), int(unit * 3.8), int(unit * 11), int(unit * 7.2))
        painter.end()
        icon.addPixmap(pixmap)
    return icon


class RenamerWindow(QMainWindow):
    def __init__(
        self,
        *,
        journal: Journal | None = None,
        state: WindowState | None = None,
        state_path: str | os.PathLike[str] | None = None,
    ) -> None:
        super().__init__()
        self.journal = journal if journal is not None else Journal()
        self._state_path = state_path
        state = state if state is not None else load_window_state(state_path)
        self._files: list[Path] = []
        self._plan: Plan | None = None
        self._rule_error = ""
        self._folder = state.folder
        self._thread: QThread | None = None
        self._worker: RenameWorker | None = None
        self._mode = ""
        self._undo_target: Batch | None = None
        self._undoable: Batch | None = None
        self.last_outcome: Outcome | None = None
        self.setWindowTitle(TITLE)
        self.setWindowIcon(make_icon())
        self.setAcceptDrops(True)
        self._build()
        self.set_rules(state.rules)
        self.skip_box.setChecked(state.skip_problems)
        self._refresh_timer = QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.setInterval(REFRESH_DELAY_MS)
        self._refresh_timer.timeout.connect(self.refresh_plan)
        self._connect()
        self._read_journal()
        self.refresh_plan()
        self.resize(1040, 620)

    @property
    def busy(self) -> bool:
        return self._thread is not None

    @property
    def files(self) -> list[Path]:
        return list(self._files)

    @property
    def plan(self) -> Plan | None:
        return self._plan

    @property
    def rule_error(self) -> str:
        return self._rule_error

    @property
    def folder(self) -> str:
        return self._folder

    def _build(self) -> None:
        self.add_files_button = QPushButton("Add Files…")
        self.add_folder_button = QPushButton("Add Folder…")
        self.remove_button = QPushButton("Remove")
        self.clear_button = QPushButton("Clear")
        self.count_label = QLabel()
        self.add_files_button.setToolTip("Choose files to rename (Ctrl+O)")
        self.add_folder_button.setToolTip("Add every file directly inside a folder")
        self.remove_button.setToolTip("Take the selected files off the list (Delete)")
        self.clear_button.setToolTip("Empty the list")
        top = QHBoxLayout()
        for button in (self.add_files_button, self.add_folder_button, self.remove_button, self.clear_button):
            top.addWidget(button)
        top.addStretch(1)
        top.addWidget(self.count_label)

        self.model = PlanModel(self)
        self.table = QTableView()
        self.table.setModel(self.model)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.setWordWrap(False)
        self.table.verticalHeader().setVisible(False)
        self.table.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(NUMBER, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(CURRENT, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(NEW, QHeaderView.ResizeMode.Interactive)
        header.setStretchLastSection(True)
        self.drop_hint = QLabel("Drop files or folders here,\nor use Add Files…")
        self.drop_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hint_font = QFont(self.drop_hint.font())
        hint_font.setPointSizeF(hint_font.pointSizeF() * 1.25)
        self.drop_hint.setFont(hint_font)
        self.drop_hint.setEnabled(False)
        self.files_stack = QStackedWidget()
        self.files_stack.addWidget(self.drop_hint)
        self.files_stack.addWidget(self.table)

        self.rules_panel = self._build_rules()
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(self.files_stack)
        splitter.addWidget(self.rules_panel)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 0)
        splitter.setChildrenCollapsible(False)

        self.summary_label = QLabel()
        self.skip_box = QCheckBox("Skip files with problems")
        self.skip_box.setToolTip("Rename the other files and leave the ones with problems as they are")
        self.progress = QProgressBar()
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        self.progress.setMaximumWidth(220)
        self.undo_button = QPushButton("Undo Last Batch")
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.setVisible(False)
        self.rename_button = QPushButton("Rename")
        self.rename_button.setDefault(True)
        self.rename_button.setToolTip("Rename the files in the list (Ctrl+Enter)")
        bottom = QHBoxLayout()
        bottom.addWidget(self.summary_label)
        bottom.addSpacing(12)
        bottom.addWidget(self.skip_box)
        bottom.addStretch(1)
        bottom.addWidget(self.progress)
        bottom.addWidget(self.undo_button)
        bottom.addWidget(self.cancel_button)
        bottom.addWidget(self.rename_button)

        central = QWidget()
        layout = QVBoxLayout(central)
        layout.addLayout(top)
        layout.addWidget(splitter, 1)
        layout.addLayout(bottom)
        self.setCentralWidget(central)

        self.message_label = QLabel()
        self.message_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.statusBar().addWidget(self.message_label, 1)

    def _build_rules(self) -> QGroupBox:
        panel = QGroupBox("Naming")
        form = QFormLayout(panel)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)

        self.pattern_edit = QLineEdit()
        self.pattern_edit.setPlaceholderText("{name}")
        self.pattern_edit.setToolTip("The new name without the extension. Fields in braces are filled in for each file.")
        self.insert_button = QToolButton()
        self.insert_button.setText("Insert")
        self.insert_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.insert_menu = QMenu(self.insert_button)
        for field, label in FIELD_LABELS.items():
            action = QAction(label, self.insert_menu)
            action.setData("{" + field + "}")
            action.setToolTip(FIELDS[field])
            self.insert_menu.addAction(action)
        self.insert_button.setMenu(self.insert_menu)
        pattern_row = QHBoxLayout()
        pattern_row.addWidget(self.pattern_edit, 1)
        pattern_row.addWidget(self.insert_button)
        form.addRow("Pattern", pattern_row)

        self.find_edit = QLineEdit()
        self.find_edit.setPlaceholderText("text to look for")
        self.replace_edit = QLineEdit()
        self.replace_edit.setPlaceholderText("replace with")
        form.addRow("Find", self.find_edit)
        form.addRow("Replace", self.replace_edit)
        self.regex_box = QCheckBox("Regular expression")
        self.match_case_box = QCheckBox("Match case")
        options = QHBoxLayout()
        options.addWidget(self.regex_box)
        options.addWidget(self.match_case_box)
        options.addStretch(1)
        form.addRow("", options)

        self.case_combo = QComboBox()
        for value, label in CASES.items():
            self.case_combo.addItem(label, value)
        form.addRow("Letter case", self.case_combo)

        self.ext_combo = QComboBox()
        for value, label in EXTENSIONS.items():
            self.ext_combo.addItem(label, value)
        self.ext_edit = QLineEdit()
        self.ext_edit.setPlaceholderText(".jpg, or empty to remove")
        extension_row = QHBoxLayout()
        extension_row.addWidget(self.ext_combo)
        extension_row.addWidget(self.ext_edit, 1)
        form.addRow("Extension", extension_row)

        self.start_spin = QSpinBox()
        self.start_spin.setRange(0, MAX_START_IN_WINDOW)
        self.start_spin.setToolTip("First number")
        self.step_spin = QSpinBox()
        self.step_spin.setRange(1, min(MAX_STEP, 1000))
        self.step_spin.setToolTip("Add this much for each file")
        self.digits_spin = QSpinBox()
        self.digits_spin.setRange(0, MAX_PADDING)
        self.digits_spin.setSpecialValueText("Auto")
        self.digits_spin.setToolTip("Zero-pad numbers to this many digits; Auto uses enough for the largest number")
        numbers = QHBoxLayout()
        for label, spin in (("Start", self.start_spin), ("Step", self.step_spin), ("Digits", self.digits_spin)):
            numbers.addWidget(QLabel(label))
            numbers.addWidget(spin)
        numbers.addStretch(1)
        form.addRow("Numbers", numbers)
        self.per_folder_box = QCheckBox("Restart in each folder")
        form.addRow("", self.per_folder_box)

        self.order_combo = QComboBox()
        for value, label in ORDERS.items():
            self.order_combo.addItem(label, value)
        self.reverse_box = QCheckBox("Reverse")
        order_row = QHBoxLayout()
        order_row.addWidget(self.order_combo, 1)
        order_row.addWidget(self.reverse_box)
        form.addRow("Order", order_row)

        self.rules_message = QLabel()
        self.rules_message.setWordWrap(True)
        self.rules_message.setMinimumWidth(260)
        self.reset_button = QPushButton("Reset Rules")
        form.addRow(self.rules_message)
        form.addRow("", self.reset_button)
        panel.setMinimumWidth(340)
        return panel

    def _connect(self) -> None:
        self.add_files_button.clicked.connect(self.add_files)
        self.add_folder_button.clicked.connect(self.add_folder)
        self.remove_button.clicked.connect(self.remove_selected)
        self.clear_button.clicked.connect(self.clear_files)
        self.rename_button.clicked.connect(self.start_rename)
        self.undo_button.clicked.connect(self.start_undo)
        self.cancel_button.clicked.connect(self.cancel)
        self.reset_button.clicked.connect(lambda: self.set_rules(Rules(), refresh=True))
        self.insert_menu.triggered.connect(lambda action: self.insert_field(action.data()))
        self.skip_box.toggled.connect(lambda _checked: self._update_controls())
        self.table.selectionModel().selectionChanged.connect(lambda *_args: self._update_controls())
        for edit in (self.pattern_edit, self.find_edit, self.replace_edit, self.ext_edit):
            edit.textChanged.connect(self.schedule_refresh)
        for box in (self.regex_box, self.match_case_box, self.per_folder_box, self.reverse_box):
            box.toggled.connect(self.schedule_refresh)
        for combo in (self.case_combo, self.ext_combo, self.order_combo):
            combo.currentIndexChanged.connect(self.schedule_refresh)
        for spin in (self.start_spin, self.step_spin, self.digits_spin):
            spin.valueChanged.connect(self.schedule_refresh)
        self.ext_combo.currentIndexChanged.connect(lambda _index: self._update_extension_edit())
        QShortcut(QKeySequence(QKeySequence.StandardKey.Open), self, activated=self.add_files)
        QShortcut(QKeySequence("Ctrl+Return"), self, activated=self.start_rename)
        QShortcut(QKeySequence("Ctrl+Enter"), self, activated=self.start_rename)
        QShortcut(QKeySequence(Qt.Key.Key_Escape), self, activated=self.cancel)
        for key in (QKeySequence.StandardKey.Delete, QKeySequence(Qt.Key.Key_Backspace)):
            shortcut = QShortcut(QKeySequence(key), self.table, activated=self.remove_selected)
            shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)

    def set_rules(self, rules: Rules, *, refresh: bool = False) -> None:
        widgets = (
            self.pattern_edit, self.find_edit, self.replace_edit, self.regex_box, self.match_case_box,
            self.case_combo, self.ext_combo, self.ext_edit, self.start_spin, self.step_spin,
            self.digits_spin, self.per_folder_box, self.order_combo, self.reverse_box,
        )
        for widget in widgets:
            widget.blockSignals(True)
        try:
            self.pattern_edit.setText(rules.template)
            self.find_edit.setText(rules.find)
            self.replace_edit.setText(rules.replace)
            self.regex_box.setChecked(rules.regex)
            self.match_case_box.setChecked(rules.match_case)
            self.case_combo.setCurrentIndex(max(self.case_combo.findData(rules.case), 0))
            self.ext_combo.setCurrentIndex(max(self.ext_combo.findData(rules.extension), 0))
            self.ext_edit.setText(rules.new_extension)
            self.start_spin.setValue(min(rules.start, MAX_START_IN_WINDOW))
            self.step_spin.setValue(min(rules.step, self.step_spin.maximum()))
            self.digits_spin.setValue(0 if rules.padding is None else max(rules.padding, 1))
            self.per_folder_box.setChecked(rules.per_folder)
            self.order_combo.setCurrentIndex(max(self.order_combo.findData(rules.order), 0))
            self.reverse_box.setChecked(rules.reverse)
        finally:
            for widget in widgets:
                widget.blockSignals(False)
        self._update_extension_edit()
        if refresh:
            self.refresh_plan()

    def current_rules(self) -> Rules:
        digits = self.digits_spin.value()
        return Rules(
            template=self.pattern_edit.text() or "{name}",
            find=self.find_edit.text(),
            replace=self.replace_edit.text(),
            regex=self.regex_box.isChecked(),
            match_case=self.match_case_box.isChecked(),
            case=self.case_combo.currentData(),
            extension=self.ext_combo.currentData(),
            new_extension=self.ext_edit.text(),
            start=self.start_spin.value(),
            step=self.step_spin.value(),
            padding=None if digits == 0 else digits,
            per_folder=self.per_folder_box.isChecked(),
            order=self.order_combo.currentData(),
            reverse=self.reverse_box.isChecked(),
        )

    def insert_field(self, field: str) -> None:
        self.pattern_edit.insert(field)
        self.pattern_edit.setFocus()

    def _update_extension_edit(self) -> None:
        self.ext_edit.setEnabled(self.ext_combo.currentData() == "set" and not self.busy)

    def schedule_refresh(self, *_args) -> None:
        self._refresh_timer.start()

    def refresh_plan(self) -> None:
        self._refresh_timer.stop()
        self._rule_error = ""
        try:
            rules = self.current_rules()
            self._plan = build_plan(self._files, rules) if self._files else Plan()
        except RuleError as error:
            self._plan = None
            self._rule_error = str(error)
        self._show()

    def _show(self) -> None:
        if self._plan is not None:
            self.model.show_plan(self._plan)
        else:
            self.model.show_files(self._files, "—")
        self._fit_columns()
        self.files_stack.setCurrentIndex(1 if self._files else 0)
        if self._rule_error:
            self.rules_message.setText(self._rule_error)
            self.rules_message.setStyleSheet(f"color: {problem_color().name()};")
        else:
            self.rules_message.setText("Fields: " + "  ".join("{" + field + "}" for field in FIELDS))
            self.rules_message.setStyleSheet("")
        count = len(self._files)
        self.count_label.setText("" if not count else f"{count} file" + ("" if count == 1 else "s"))
        if not self._files:
            self.summary_label.setText("")
        elif self._plan is None:
            self.summary_label.setText("Fix the naming rules to see the new names")
        else:
            self.summary_label.setText(self._plan.summary())
        self._update_controls()

    def _fit_columns(self) -> None:
        for column in (CURRENT, NEW):
            self.table.resizeColumnToContents(column)
            width = self.table.columnWidth(column)
            self.table.setColumnWidth(column, max(MIN_NAME_WIDTH, min(width + 16, MAX_NAME_WIDTH)))

    def _update_controls(self) -> None:
        busy = self.busy
        has_files = bool(self._files)
        for widget in (self.add_files_button, self.add_folder_button, self.rules_panel, self.skip_box):
            widget.setEnabled(not busy)
        self.setAcceptDrops(not busy)
        selected = bool(self.table.selectionModel().selectedRows())
        self.remove_button.setEnabled(not busy and selected)
        self.clear_button.setEnabled(not busy and has_files)
        changes = len(self._plan.changes) if self._plan is not None else 0
        problems = bool(self._plan.problems) if self._plan is not None else False
        allowed = changes > 0 and (not problems or self.skip_box.isChecked())
        self.rename_button.setEnabled(not busy and allowed)
        self.rename_button.setText(f"Rename {changes} File{'' if changes == 1 else 's'}" if changes else "Rename")
        self.undo_button.setEnabled(not busy and self._undoable is not None)
        if self._undoable is not None:
            batch = self._undoable
            files = f"{batch.count} file" + ("" if batch.count == 1 else "s")
            self.undo_button.setToolTip(f"Put back the old names of batch {batch.id} ({files}, {_short_when(batch)})")
        else:
            self.undo_button.setToolTip("Nothing to undo yet")
        self.cancel_button.setVisible(busy)
        self.rename_button.setVisible(not busy)
        self.progress.setVisible(busy)
        self._update_extension_edit()

    def _read_journal(self) -> None:
        try:
            self._undoable = self.journal.last()
        except JournalError as error:
            self._undoable = None
            self.say(str(error), error=True)
            return
        if self.journal.notice:
            self.say(self.journal.notice, error=True)
            self.journal.notice = ""

    def say(self, text: str, *, error: bool = False) -> None:
        self.message_label.setText(text)
        self.message_label.setStyleSheet(f"color: {problem_color().name()};" if error else "")

    def choose_files(self) -> list[str]:
        start = self._folder if self._folder and os.path.isdir(self._folder) else str(Path.home())
        chosen, _filter = QFileDialog.getOpenFileNames(self, "Choose files to rename", start, ";;".join(FILE_FILTERS))
        return chosen

    def choose_folder(self) -> str:
        start = self._folder if self._folder and os.path.isdir(self._folder) else str(Path.home())
        return QFileDialog.getExistingDirectory(self, "Choose a folder", start)

    def ask(self, title: str, text: str) -> bool:
        buttons = QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        answer = QMessageBox.question(self, title, text, buttons, QMessageBox.StandardButton.No)
        return answer == QMessageBox.StandardButton.Yes

    def add_files(self) -> None:
        if not self.busy:
            chosen = self.choose_files()
            if chosen:
                self.add_paths(chosen)

    def add_folder(self) -> None:
        if not self.busy:
            chosen = self.choose_folder()
            if chosen:
                self.add_paths([chosen])

    def add_paths(self, paths: Iterable[str | os.PathLike[str]]) -> int:
        if self.busy:
            return 0
        found: list[str] = []
        troubles: list[str] = []
        for path in paths:
            text = os.path.abspath(os.fspath(path))
            if os.path.isdir(text):
                try:
                    found.extend(folder_files(text))
                except CollectError as error:
                    troubles.append(str(error))
                self._folder = text
            elif os.path.lexists(text):
                found.append(text)
                self._folder = os.path.dirname(text)
            else:
                troubles.append(f"No such file: {text}")
        known = {str(path) for path in self._files}
        added = 0
        for text in found:
            if text not in known:
                known.add(text)
                self._files.append(Path(text))
                added += 1
        self.refresh_plan()
        if troubles:
            self.say(troubles[0], error=True)
        elif found and not added:
            self.say("Those files are already in the list.")
        elif added:
            repeated = len(found) - added
            note = f" ({repeated} already in the list)" if repeated else ""
            self.say(f"Added {added} file" + ("" if added == 1 else "s") + note + ".")
        else:
            self.say("No files there to add.")
        return added

    def remove_selected(self) -> None:
        if self.busy:
            return
        rows = sorted({index.row() for index in self.table.selectionModel().selectedRows()})
        if not rows:
            return
        doomed = {str(self.model.row(row).source) for row in rows}
        self._files = [path for path in self._files if str(path) not in doomed]
        self.table.clearSelection()
        self.refresh_plan()
        self.say(f"Removed {len(doomed)} file" + ("" if len(doomed) == 1 else "s") + " from the list.")

    def clear_files(self) -> None:
        if self.busy:
            return
        self._files = []
        self.refresh_plan()
        self.say("")

    def start_rename(self) -> bool:
        if self.busy:
            return False
        self.refresh_plan()
        plan = self._plan
        if plan is None or not plan.changes:
            return False
        if plan.problems:
            if not self.skip_box.isChecked():
                self.say("Fix the problems first, or tick “Skip files with problems”.", error=True)
                return False
            plan = plan.without_problems()
            if not plan.changes:
                self.say("Every change depends on a file with a problem, so nothing can be renamed.", error=True)
                return False
        self._launch(plan, RENAMING)
        return True

    def start_undo(self) -> bool:
        if self.busy:
            return False
        try:
            batch = self.journal.last()
        except JournalError as error:
            self.say(str(error), error=True)
            return False
        if batch is None:
            self.say("Nothing to undo.")
            return False
        plan = plan_moves(batch.reverse_pairs())
        if plan.problems:
            first = plan.problems[0]
            if not self.skip_box.isChecked():
                self.say(f"Batch {batch.id} can't be undone: {first.source.name}: {first.reason}", error=True)
                return False
            plan = plan.without_problems()
        if not plan.changes:
            self.say("Nothing to put back.")
            return False
        count = len(plan.changes)
        files = f"{count} file" + ("" if count == 1 else "s")
        question = f"Give {files} from batch {batch.id} ({_short_when(batch)}) their old names back?"
        if not self.ask("Undo last batch", question):
            return False
        self._undo_target = batch
        self._launch(plan, UNDOING)
        return True

    def cancel(self) -> None:
        if self._worker is not None:
            self._worker.stop()
            self.cancel_button.setEnabled(False)
            self.say("Cancelling…")

    def _launch(self, plan: Plan, mode: str) -> None:
        self._mode = mode
        self.last_outcome = None
        self.progress.setRange(0, len(plan.changes) * 2)
        self.progress.setValue(0)
        self._worker = RenameWorker(plan)
        self._thread = QThread(self)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.progressed.connect(self._on_progress)
        self._worker.done.connect(self._on_done)
        self._worker.done.connect(self._thread.quit)
        self._thread.finished.connect(self._on_thread_finished)
        self.cancel_button.setEnabled(True)
        self.say("Renaming…" if mode == RENAMING else "Putting back the old names…")
        self._update_controls()
        self._thread.start()

    def _on_progress(self, done: int, total: int) -> None:
        self.progress.setMaximum(max(total, 1))
        self.progress.setValue(done)

    def _on_done(self, outcome: Outcome) -> None:
        self.last_outcome = outcome
        count = len(outcome.moves)
        files = f"{count} file" + ("" if count == 1 else "s")
        if outcome.status == DONE:
            self._follow(outcome.moves)
            if self._mode == RENAMING:
                try:
                    batch = self.journal.record(outcome.moves)
                except JournalError as error:
                    self.say(f"Renamed {files}, but the batch could not be saved for undo. {error}", error=True)
                else:
                    self.say(f"Renamed {files} (batch {batch.id}).")
            else:
                target = self._undo_target
                try:
                    if target is not None:
                        self.journal.settle_undo(target.id, outcome.moves)
                except JournalError as error:
                    self.say(f"Put back {files}, but the journal could not be updated. {error}", error=True)
                else:
                    label = f" from batch {target.id}" if target is not None else ""
                    self.say(f"Put back the old names of {files}{label}.")
            return
        lead = "Cancelled." if outcome.status == CANCELLED else f"Renaming stopped: {outcome.error}"
        if outcome.restored:
            self.say(f"{lead} Every file still has its old name.", error=outcome.status != CANCELLED)
        else:
            stuck = ", ".join(f"{now.name} (was {was.name})" for now, was in outcome.stranded)
            self.say(f"{lead} These files could not be given their old names back: {stuck}", error=True)

    def _on_thread_finished(self) -> None:
        thread, worker = self._thread, self._worker
        self._thread = None
        self._worker = None
        self._mode = ""
        self._undo_target = None
        if worker is not None:
            worker.deleteLater()
        if thread is not None:
            thread.deleteLater()
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        self.cancel_button.setEnabled(True)
        self._read_journal()
        self.refresh_plan()

    def _follow(self, moves: Iterable[tuple[Path, Path]]) -> None:
        mapping = {str(old): Path(new) for old, new in moves}
        self._files = [mapping.get(str(path), path) for path in self._files]

    def state(self) -> WindowState:
        try:
            rules = self.current_rules()
        except RuleError:
            rules = Rules()
        return WindowState(rules=rules, folder=self._folder, skip_problems=self.skip_box.isChecked())

    def closeEvent(self, event: QCloseEvent) -> None:
        if self.busy:
            self.say("Wait until renaming finishes, or press Cancel.", error=True)
            event.ignore()
            return
        save_window_state(self.state(), self._state_path)
        event.accept()

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if not self.busy and _local_paths(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:
        if not self.busy and _local_paths(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:
        paths = _local_paths(event.mimeData())
        if paths and not self.busy:
            self.add_paths(paths)
            event.acceptProposedAction()
        else:
            event.ignore()

    def sizeHint(self) -> QSize:
        return QSize(1040, 620)


def _local_paths(mime) -> list[str]:
    if mime is None or not mime.hasUrls():
        return []
    return [url.toLocalFile() for url in mime.urls() if url.isLocalFile() and url.toLocalFile()]


def _short_when(batch: Batch) -> str:
    moment = batch.moment
    return moment.strftime("%Y-%m-%d %H:%M") if moment else batch.when

