import os
import threading
import time

import pytest
from PyQt6.QtCore import QMimeData, QPoint, QPointF, Qt, QUrl
from PyQt6.QtGui import QDragEnterEvent, QDropEvent
from PyQt6.QtTest import QTest

from conftest import names_in
from namesmith.apply import CANCELLED, DONE, FAILED
from namesmith.journal import Journal
from namesmith.plan import DUPLICATE, RENAME
from namesmith.rules import Rules
from namesmith.window_state import WindowState, load_window_state
from namesmith.gui.app import build_window
from namesmith.gui.model import HEADERS, PlanModel
from namesmith.gui.window import TITLE, RenamerWindow, make_icon


@pytest.fixture
def state_path(tmp_path):
    return tmp_path / "window.json"


@pytest.fixture
def journal(tmp_path):
    return Journal(tmp_path / "journal.json")


@pytest.fixture
def window(qapp, journal, state_path):
    created = RenamerWindow(journal=journal, state=WindowState(), state_path=state_path)
    created.ask = lambda _title, _text: True
    created.show()
    qapp.processEvents()
    yield created
    wait_idle(qapp, created)
    created.close()
    created.deleteLater()
    qapp.processEvents()


def wait_idle(qapp, window, timeout=10.0):
    deadline = time.monotonic() + timeout
    while window.busy:
        if time.monotonic() > deadline:
            raise AssertionError("the window stayed busy")
        qapp.processEvents()
        time.sleep(0.005)
    qapp.processEvents()


def table(window):
    return [(row.source.name, row.target, row.note) for row in window.model.rows()]


def rename_now(qapp, window):
    assert window.start_rename()
    wait_idle(qapp, window)
    return window.last_outcome


def test_window_basics(window):
    assert window.windowTitle() == TITLE
    assert not window.windowIcon().isNull()
    assert window.files_stack.currentWidget() is window.drop_hint
    assert not window.rename_button.isEnabled()
    assert not window.undo_button.isEnabled()
    assert not window.remove_button.isEnabled()
    assert not window.clear_button.isEnabled()
    assert not window.progress.isVisible()
    assert window.rename_button.text() == "Rename"
    assert "{name}" in window.rules_message.text()


def test_icon_has_several_sizes():
    icon = make_icon()
    assert len(icon.availableSizes()) == 5


def test_adding_files_shows_them(window, make):
    files = make("IMG_1.JPG", "IMG_2.JPG")
    assert window.add_paths(files) == 2
    assert window.files_stack.currentWidget() is window.table
    assert window.count_label.text() == "2 files"
    assert window.message_label.text() == "Added 2 files."
    assert table(window) == [("IMG_1.JPG", "IMG_1.JPG", "Unchanged"), ("IMG_2.JPG", "IMG_2.JPG", "Unchanged")]
    assert window.summary_label.text() == "0 to rename, 2 unchanged"
    assert window.clear_button.isEnabled()


def test_adding_a_folder(window, make, folder):
    make("b.txt", "a.txt", ".hidden")
    make("inner.txt", where=folder / "sub")
    assert window.add_paths([folder]) == 2
    assert [path.name for path in window.files] == ["a.txt", "b.txt"]
    assert window.folder == str(folder)


def test_adding_the_same_files_twice(window, make):
    files = make("a.txt", "b.txt")
    window.add_paths(files[:1])
    assert window.add_paths(files) == 1
    assert window.message_label.text() == "Added 1 file (1 already in the list)."
    assert window.add_paths(files) == 0
    assert window.message_label.text() == "Those files are already in the list."


def test_adding_a_missing_file(window, folder):
    assert window.add_paths([folder / "ghost.txt"]) == 0
    assert "No such file" in window.message_label.text()


def test_adding_an_empty_folder(window, folder):
    assert window.add_paths([folder]) == 0
    assert window.message_label.text() == "No files there to add."


def test_pattern_changes_the_preview(qapp, window, make):
    window.add_paths(make("IMG_1.JPG", "IMG_2.JPG"))
    window.pattern_edit.setText("trip-{n}")
    window.ext_combo.setCurrentIndex(window.ext_combo.findData("lower"))
    QTest.qWait(150)
    assert table(window) == [("IMG_1.JPG", "trip-1.jpg", "Rename"), ("IMG_2.JPG", "trip-2.jpg", "Rename")]
    assert window.rename_button.isEnabled()
    assert window.rename_button.text() == "Rename 2 Files"
    assert window.summary_label.text() == "2 to rename"


def test_rules_from_widgets(window):
    window.pattern_edit.setText("{parent}-{n}")
    window.find_edit.setText("a")
    window.replace_edit.setText("b")
    window.regex_box.setChecked(True)
    window.match_case_box.setChecked(False)
    window.case_combo.setCurrentIndex(window.case_combo.findData("slug"))
    window.ext_combo.setCurrentIndex(window.ext_combo.findData("set"))
    window.ext_edit.setText("png")
    window.start_spin.setValue(5)
    window.step_spin.setValue(2)
    window.digits_spin.setValue(3)
    window.per_folder_box.setChecked(True)
    window.order_combo.setCurrentIndex(window.order_combo.findData("modified"))
    window.reverse_box.setChecked(True)
    assert window.current_rules() == Rules(
        template="{parent}-{n}", find="a", replace="b", regex=True, match_case=False, case="slug",
        extension="set", new_extension="png", start=5, step=2, padding=3, per_folder=True,
        order="modified", reverse=True,
    )


def test_empty_pattern_means_keep_names(window):
    window.pattern_edit.setText("")
    assert window.current_rules().template == "{name}"


def test_digits_auto(window):
    window.digits_spin.setValue(0)
    assert window.digits_spin.text() == "Auto"
    assert window.current_rules().padding is None


def test_set_rules_fills_widgets(window):
    rules = Rules(template="x{n}", case="upper", extension="set", new_extension=".webp", padding=None, order="size")
    window.set_rules(rules)
    assert window.current_rules() == rules
    assert window.ext_edit.isEnabled()
    window.set_rules(Rules(padding=0))
    assert window.digits_spin.value() == 1


def test_extension_box_only_for_change_to(window):
    assert not window.ext_edit.isEnabled()
    window.ext_combo.setCurrentIndex(window.ext_combo.findData("set"))
    assert window.ext_edit.isEnabled()


def test_template_error_is_shown(window, make):
    window.add_paths(make("a.txt"))
    window.pattern_edit.setText("{nmae}")
    window.refresh_plan()
    assert window.plan is None
    assert "did you mean {name}?" in window.rules_message.text()
    assert "did you mean" in window.rule_error
    assert window.summary_label.text() == "Fix the naming rules to see the new names"
    assert table(window) == [("a.txt", "", "—")]
    assert not window.rename_button.isEnabled()
    assert not window.start_rename()


def test_bad_regex_is_shown(window, make):
    window.add_paths(make("a.txt"))
    window.regex_box.setChecked(True)
    window.find_edit.setText("([")
    window.refresh_plan()
    assert "search pattern" in window.rules_message.text()


def test_insert_menu_adds_fields(window):
    window.pattern_edit.setText("trip-")
    window.pattern_edit.setCursorPosition(5)
    actions = window.insert_menu.actions()
    assert [action.data() for action in actions] == ["{name}", "{n}", "{date}", "{parent}"]
    actions[1].trigger()
    assert window.pattern_edit.text() == "trip-{n}"


def test_reset_rules(window):
    window.pattern_edit.setText("x{n}")
    window.reset_button.click()
    assert window.current_rules() == Rules()


def test_problems_block_renaming_until_skipped(qapp, window, make, folder):
    window.add_paths(make("a.jpg", "b.jpg", "c.png"))
    window.pattern_edit.setText("photo")
    window.refresh_plan()
    assert [row.status for row in window.model.rows()] == [DUPLICATE, DUPLICATE, RENAME]
    assert window.summary_label.text() == "1 to rename, 2 problems"
    assert not window.rename_button.isEnabled()
    window.skip_box.setChecked(True)
    assert window.rename_button.isEnabled()
    outcome = rename_now(qapp, window)
    assert outcome.status == DONE
    assert names_in(folder) == ["a.jpg", "b.jpg", "photo.png"]


def test_start_rename_refuses_problems_without_skip(window, make):
    window.add_paths(make("a.jpg", "b.jpg", "c.png"))
    window.pattern_edit.setText("photo")
    assert not window.start_rename()
    assert "Fix the problems first" in window.message_label.text()


def test_skip_with_nothing_left(window, make):
    files = make("1.txt", "2.txt", "3.txt")
    window.add_paths(files[:2])
    window.pattern_edit.setText("{n}")
    window.start_spin.setValue(2)
    window.skip_box.setChecked(True)
    window.refresh_plan()
    assert window.summary_label.text() == "1 to rename, 1 problem"
    assert not window.start_rename()
    assert "nothing can be renamed" in window.message_label.text()


def test_rename_runs_in_the_background_and_follows_the_files(qapp, window, make, folder, journal):
    window.add_paths(make("IMG_1.JPG", "IMG_2.JPG", "notes.txt"))
    window.pattern_edit.setText("trip-{n}")
    window.ext_combo.setCurrentIndex(window.ext_combo.findData("lower"))
    outcome = rename_now(qapp, window)
    assert outcome.status == DONE
    assert names_in(folder) == ["trip-1.jpg", "trip-2.jpg", "trip-3.txt"]
    assert [path.name for path in window.files] == ["trip-1.jpg", "trip-2.jpg", "trip-3.txt"]
    assert window.message_label.text() == "Renamed 3 files (batch 1)."
    assert [row.note for row in window.model.rows()] == ["Unchanged"] * 3
    assert journal.last().count == 3
    assert window.undo_button.isEnabled()
    assert "batch 1 (3 files" in window.undo_button.toolTip()
    assert not window.progress.isVisible()
    assert window.rename_button.isVisible()


def test_controls_are_locked_while_busy(qapp, window, make, monkeypatch):
    window.add_paths(make("a.txt"))
    window.pattern_edit.setText("b")
    gate = threading.Event()
    entered = threading.Event()
    real = os.rename

    def slow(source, target):
        entered.set()
        gate.wait(5)
        real(source, target)

    monkeypatch.setattr(os, "rename", slow)
    assert window.start_rename()
    assert entered.wait(5)
    qapp.processEvents()
    assert window.busy
    assert window.cancel_button.isVisible()
    assert not window.rename_button.isVisible()
    assert window.progress.isVisible()
    assert not window.rules_panel.isEnabled()
    assert not window.add_files_button.isEnabled()
    assert not window.clear_button.isEnabled()
    assert not window.acceptDrops()
    assert not window.start_rename()
    assert not window.start_undo()
    assert window.add_paths(["/whatever"]) == 0
    window.clear_files()
    assert len(window.files) == 1
    gate.set()
    wait_idle(qapp, window)
    assert window.last_outcome.ok


def test_close_waits_for_the_work(qapp, window, make, monkeypatch, state_path):
    window.add_paths(make("a.txt"))
    window.pattern_edit.setText("b")
    gate = threading.Event()
    entered = threading.Event()
    real = os.rename

    def slow(source, target):
        entered.set()
        gate.wait(5)
        real(source, target)

    monkeypatch.setattr(os, "rename", slow)
    window.start_rename()
    assert entered.wait(5)
    assert not window.close()
    assert "Wait until renaming finishes" in window.message_label.text()
    gate.set()
    wait_idle(qapp, window)
    assert window.close()
    assert state_path.exists()


def test_cancel_puts_names_back(qapp, window, make, folder, monkeypatch):
    window.add_paths(make("a.txt", "b.txt", "c.txt"))
    window.pattern_edit.setText("z{n}")
    gate = threading.Event()
    entered = threading.Event()
    real = os.rename

    def slow(source, target):
        real(source, target)
        if not entered.is_set():
            entered.set()
            gate.wait(5)

    monkeypatch.setattr(os, "rename", slow)
    assert window.start_rename()
    assert entered.wait(5)
    window.cancel_button.click()
    assert window.message_label.text() == "Cancelling…"
    assert not window.cancel_button.isEnabled()
    gate.set()
    wait_idle(qapp, window)
    assert window.last_outcome.status == CANCELLED
    assert names_in(folder) == ["a.txt", "b.txt", "c.txt"]
    assert window.message_label.text() == "Cancelled. Every file still has its old name."
    assert window.cancel_button.isEnabled()
    assert window.journal.last() is None


def test_escape_cancels(qapp, window, make, monkeypatch):
    window.add_paths(make("a.txt", "b.txt"))
    window.pattern_edit.setText("z{n}")
    gate = threading.Event()
    entered = threading.Event()
    real = os.rename

    def slow(source, target):
        real(source, target)
        if not entered.is_set():
            entered.set()
            gate.wait(5)

    monkeypatch.setattr(os, "rename", slow)
    window.start_rename()
    assert entered.wait(5)
    QTest.keyClick(window, Qt.Key.Key_Escape)
    gate.set()
    wait_idle(qapp, window)
    assert window.last_outcome.status == CANCELLED


def test_failure_is_reported_and_rolled_back(qapp, window, make, folder, monkeypatch):
    window.add_paths(make("a.txt", "b.txt"))
    window.pattern_edit.setText("z{n}")
    calls = []
    real = os.rename

    def flaky(source, target):
        calls.append(1)
        if len(calls) == 3:
            raise PermissionError(13, "Permission denied")
        real(source, target)

    monkeypatch.setattr(os, "rename", flaky)
    outcome = rename_now(qapp, window)
    assert outcome.status == FAILED
    assert names_in(folder) == ["a.txt", "b.txt"]
    assert "Renaming stopped: Could not rename 'a.txt' to 'z1.txt': Permission denied" in window.message_label.text()
    assert "Every file still has its old name." in window.message_label.text()


def test_stranded_files_are_listed(qapp, window, make, monkeypatch):
    window.add_paths(make("a.txt", "b.txt"))
    window.pattern_edit.setText("z{n}")
    calls = []
    real = os.rename

    def flaky(source, target):
        calls.append(1)
        if len(calls) in (4, 5):
            raise PermissionError(13, "Permission denied")
        real(source, target)

    monkeypatch.setattr(os, "rename", flaky)
    rename_now(qapp, window)
    assert "could not be given their old names back: z1.txt (was a.txt)" in window.message_label.text()


def test_worker_turns_crashes_into_failures(qapp, window, make, monkeypatch):
    import namesmith.gui.worker as worker

    def explode(*_args, **_kwargs):
        raise RuntimeError("kaboom")

    monkeypatch.setattr(worker, "apply_plan", explode)
    window.add_paths(make("a.txt"))
    window.pattern_edit.setText("b")
    outcome = rename_now(qapp, window)
    assert outcome.status == FAILED
    assert outcome.error == "kaboom"


def test_journal_failure_after_rename(qapp, window, make, folder, tmp_path):
    blocker = tmp_path / "blocker"
    blocker.write_text("x")
    window.journal = Journal(blocker / "journal.json")
    window.add_paths(make("a.txt"))
    window.pattern_edit.setText("b")
    rename_now(qapp, window)
    assert names_in(folder) == ["b.txt"]
    assert "could not be saved for undo" in window.message_label.text()


def test_undo_last_batch(qapp, window, make, folder, journal):
    window.add_paths(make("IMG_1.JPG", "IMG_2.JPG"))
    window.pattern_edit.setText("trip-{n}")
    rename_now(qapp, window)
    questions = []
    window.ask = lambda title, text: questions.append((title, text)) or True
    assert window.start_undo()
    wait_idle(qapp, window)
    assert questions[0][0] == "Undo last batch"
    assert "Give 2 files from batch 1" in questions[0][1]
    assert names_in(folder) == ["IMG_1.JPG", "IMG_2.JPG"]
    assert [path.name for path in window.files] == ["IMG_1.JPG", "IMG_2.JPG"]
    assert window.message_label.text() == "Put back the old names of 2 files from batch 1."
    assert journal.get(1).undone
    assert not window.undo_button.isEnabled()


def test_undo_declined(qapp, window, make, folder):
    window.add_paths(make("a.txt"))
    window.pattern_edit.setText("b")
    rename_now(qapp, window)
    window.ask = lambda _title, _text: False
    assert not window.start_undo()
    assert names_in(folder) == ["b.txt"]


def test_undo_with_nothing_to_undo(window):
    assert not window.start_undo()
    assert window.message_label.text() == "Nothing to undo."


def test_undo_blocked_by_a_problem(qapp, window, make, folder):
    window.add_paths(make("a.txt", "b.txt"))
    window.pattern_edit.setText("z{n}")
    rename_now(qapp, window)
    (folder / "z1.txt").unlink()
    assert not window.start_undo()
    assert window.message_label.text() == "Batch 1 can't be undone: z1.txt: The file is no longer there"


def test_partial_undo_with_skip(qapp, window, make, folder, journal):
    window.add_paths(make("a.txt", "b.txt"))
    window.pattern_edit.setText("z{n}")
    rename_now(qapp, window)
    (folder / "z1.txt").unlink()
    window.skip_box.setChecked(True)
    assert window.start_undo()
    wait_idle(qapp, window)
    assert names_in(folder) == ["b.txt"]
    assert not journal.get(1).undone
    assert journal.get(1).count == 1


def test_undo_with_only_problems(qapp, window, make, folder):
    window.add_paths(make("a.txt"))
    window.pattern_edit.setText("z")
    rename_now(qapp, window)
    (folder / "z.txt").unlink()
    window.skip_box.setChecked(True)
    assert not window.start_undo()
    assert window.message_label.text() == "Nothing to put back."


def test_undo_when_journal_cannot_be_updated(qapp, window, make, folder, monkeypatch):
    from namesmith.errors import JournalError

    window.add_paths(make("a.txt"))
    window.pattern_edit.setText("z")
    rename_now(qapp, window)

    def refuse(*_args):
        raise JournalError("disk full")

    monkeypatch.setattr(window.journal, "settle_undo", refuse)
    window.start_undo()
    wait_idle(qapp, window)
    assert names_in(folder) == ["a.txt"]
    assert "the journal could not be updated. disk full" in window.message_label.text()


def test_unreadable_journal_is_reported(qapp, tmp_path, state_path):
    folder = tmp_path / "journal-folder"
    folder.mkdir()
    broken = RenamerWindow(journal=Journal(folder), state=WindowState(), state_path=state_path)
    assert "Could not read the journal" in broken.message_label.text()
    assert not broken.undo_button.isEnabled()
    assert not broken.start_undo()
    broken.deleteLater()


def test_damaged_journal_notice(qapp, tmp_path, state_path):
    path = tmp_path / "journal.json"
    path.write_text("nonsense")
    damaged = RenamerWindow(journal=Journal(path), state=WindowState(), state_path=state_path)
    assert "damaged" in damaged.message_label.text()
    damaged.deleteLater()


def test_remove_selected_rows(qapp, window, make):
    window.add_paths(make("a.txt", "b.txt", "c.txt"))
    window.table.selectRow(1)
    assert window.remove_button.isEnabled()
    window.remove_button.click()
    assert [path.name for path in window.files] == ["a.txt", "c.txt"]
    assert window.message_label.text() == "Removed 1 file from the list."
    window.remove_selected()
    assert len(window.files) == 2


def test_delete_key_removes_rows(qapp, window, make):
    window.add_paths(make("a.txt", "b.txt"))
    window.table.setFocus()
    window.table.selectRow(0)
    QTest.keyClick(window.table, Qt.Key.Key_Delete)
    assert [path.name for path in window.files] == ["b.txt"]


def test_clear(window, make):
    window.add_paths(make("a.txt"))
    window.clear_button.click()
    assert window.files == []
    assert window.files_stack.currentWidget() is window.drop_hint
    assert window.summary_label.text() == ""


def test_add_buttons_use_the_dialogs(window, make, folder, monkeypatch):
    files = make("a.txt", "b.txt")
    monkeypatch.setattr(window, "choose_files", lambda: [str(files[0])])
    window.add_files_button.click()
    assert [path.name for path in window.files] == ["a.txt"]
    monkeypatch.setattr(window, "choose_folder", lambda: str(folder))
    window.add_folder_button.click()
    assert [path.name for path in window.files] == ["a.txt", "b.txt"]
    monkeypatch.setattr(window, "choose_files", lambda: [])
    window.add_files()
    monkeypatch.setattr(window, "choose_folder", lambda: "")
    window.add_folder()
    assert len(window.files) == 2


def drop_event(window, urls, kind):
    data = QMimeData()
    data.setUrls(urls)
    point = QPoint(10, 10)
    if kind == "enter":
        return QDragEnterEvent(point, Qt.DropAction.CopyAction, data, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier), data
    return QDropEvent(QPointF(point), Qt.DropAction.CopyAction, data, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier), data


def test_drag_and_drop(window, make, folder):
    files = make("a.txt", "b.txt")
    urls = [QUrl.fromLocalFile(str(path)) for path in files]
    enter, _data = drop_event(window, urls, "enter")
    window.dragEnterEvent(enter)
    assert enter.isAccepted()
    drop, _data = drop_event(window, urls, "drop")
    window.dropEvent(drop)
    assert [path.name for path in window.files] == ["a.txt", "b.txt"]


def test_drag_of_web_links_is_refused(window):
    enter, _data = drop_event(window, [QUrl("https://example.com/a.txt")], "enter")
    window.dragEnterEvent(enter)
    assert not enter.isAccepted()
    drop, _data = drop_event(window, [QUrl("https://example.com/a.txt")], "drop")
    window.dropEvent(drop)
    assert window.files == []


def test_closing_saves_rules_and_folder(window, make, folder, state_path):
    window.add_paths(make("a.txt"))
    window.pattern_edit.setText("keep-{n}")
    window.skip_box.setChecked(True)
    assert window.close()
    saved = load_window_state(state_path)
    assert saved.rules.template == "keep-{n}"
    assert saved.folder == str(folder)
    assert saved.skip_problems


def test_state_with_bad_rules_falls_back(window):
    window.ext_combo.setCurrentIndex(window.ext_combo.findData("set"))
    window.ext_edit.setText("a b")
    assert window.state().rules == Rules()


def test_window_restores_saved_state(qapp, journal, state_path):
    saved = WindowState(rules=Rules(template="old-{n}", padding=2), folder="/tmp", skip_problems=True)
    restored = RenamerWindow(journal=journal, state=saved, state_path=state_path)
    assert restored.pattern_edit.text() == "old-{n}"
    assert restored.digits_spin.value() == 2
    assert restored.skip_box.isChecked()
    assert restored.folder == "/tmp"
    restored.deleteLater()


def test_build_window_loads_paths(qapp, make, folder, state_path, journal):
    make("a.txt", "b.txt")
    built = build_window([folder], journal=journal, state_path=state_path)
    assert [path.name for path in built.files] == ["a.txt", "b.txt"]
    assert built.sizeHint().width() > 600
    built.deleteLater()


def test_model_headers_and_tooltips(qapp, window, make):
    window.add_paths(make("a.txt", "b.txt"))
    window.pattern_edit.setText("same")
    window.refresh_plan()
    model = window.model
    assert [model.headerData(column, Qt.Orientation.Horizontal) for column in range(4)] == list(HEADERS)
    assert model.headerData(0, Qt.Orientation.Vertical) is None
    tip = model.data(model.index(0, 1), Qt.ItemDataRole.ToolTipRole)
    assert "a.txt" in tip and "Same new name as 'b.txt'" in tip
    assert model.data(model.index(0, 0)) == "1"
    assert model.data(model.index(0, 3), Qt.ItemDataRole.ForegroundRole) is not None
    assert model.data(model.index(5, 0)) is None
    assert model.rowCount(model.index(0, 0)) == 0
    assert model.columnCount(model.index(0, 0)) == 0


def test_model_marks_new_names(qapp, window, make):
    window.add_paths(make("a.txt"))
    window.pattern_edit.setText("b")
    window.refresh_plan()
    model = window.model
    assert model.data(model.index(0, 2), Qt.ItemDataRole.FontRole).bold()
    assert "New name: b.txt" in model.data(model.index(0, 1), Qt.ItemDataRole.ToolTipRole)
    assert model.data(model.index(0, 0), Qt.ItemDataRole.TextAlignmentRole) is not None
    assert model.data(model.index(0, 1), Qt.ItemDataRole.ForegroundRole) is None


def test_model_without_application(monkeypatch):
    import namesmith.gui.model as model

    monkeypatch.setattr(model.QApplication, "instance", staticmethod(lambda: None))
    assert model.quiet_color().name() == "#808080"
    assert model.problem_color().name() == "#be2121"


def test_model_standalone(qapp, tmp_path):
    model = PlanModel()
    model.show_files([tmp_path / "x.txt"], "—")
    assert model.row(0).note == "—"
    assert model.rowCount() == 1


def test_name_columns_fit_their_contents_within_limits(qapp, window, make):
    from namesmith.gui.window import MAX_NAME_WIDTH, MIN_NAME_WIDTH

    window.add_paths(make("a.txt", "x" * 120 + ".txt"))
    assert window.table.columnWidth(1) == MAX_NAME_WIDTH
    window.clear_files()
    window.add_paths(make("b.txt"))
    assert window.table.columnWidth(1) == MIN_NAME_WIDTH
    assert window.table.horizontalHeader().stretchLastSection()
