import io
import json
import subprocess
import sys

import pytest

from conftest import names_in
from namesmith import __version__, cli
from namesmith.journal import Journal


def run(capsys, *args):
    code = cli.main([str(arg) for arg in args])
    captured = capsys.readouterr()
    return code, captured.out, captured.err


@pytest.fixture
def answer(monkeypatch):
    def give(text):
        monkeypatch.setattr(cli, "interactive", lambda: True)
        monkeypatch.setattr(sys, "stdin", io.StringIO(text))

    return give


@pytest.fixture
def photos(make):
    return make("IMG_2041.JPG", "IMG_2042.JPG", "IMG_2043.JPG")


def test_version(capsys):
    with pytest.raises(SystemExit) as stop:
        cli.main(["--version"])
    assert stop.value.code == 0
    assert capsys.readouterr().out.strip() == f"namesmith {__version__}"


def test_help_mentions_the_commands(capsys):
    with pytest.raises(SystemExit):
        cli.main(["--help"])
    out = capsys.readouterr().out
    for command in ("preview", "apply", "undo", "log", "gui"):
        assert command in out


def test_pattern_help_shows_percent_signs(capsys):
    with pytest.raises(SystemExit):
        cli.main(["preview", "--help"])
    assert "{date:%Y%m%d}" in capsys.readouterr().out


def test_preview_shows_the_plan_and_changes_nothing(capsys, photos, folder):
    code, out, _err = run(capsys, "preview", folder, "-p", "trip-{n}", "--ext", "lower")
    assert code == 0
    assert "IMG_2041.JPG" in out and "trip-1.jpg" in out
    assert "3 to rename" in out
    assert f"Folder: {folder}" in out
    assert names_in(folder) == ["IMG_2041.JPG", "IMG_2042.JPG", "IMG_2043.JPG"]


def test_preview_marks_unchanged_files(capsys, make, folder):
    make("a.txt", "b.txt")
    code, out, _err = run(capsys, "preview", folder, "--find", "a", "--replace", "c")
    assert code == 0
    assert "unchanged" in out
    assert "1 to rename, 1 unchanged" in out


def test_preview_with_problems_exits_with_one(capsys, make, folder):
    make("a.jpg", "b.jpg")
    code, out, _err = run(capsys, "preview", folder, "-p", "same")
    assert code == 1
    assert "Same new name as 'b.jpg'" in out
    assert "2 problems" in out
    assert "--skip-problems" in out


def test_preview_json(capsys, photos, folder):
    code, out, _err = run(capsys, "preview", folder, "-p", "x{n}", "--json")
    data = json.loads(out)
    assert code == 0
    assert data["ready"] is True
    assert data["summary"] == {"rename": 3, "same": 0, "problems": 0}
    assert data["items"][0]["target"].endswith("x1.JPG")


def test_preview_json_with_problems(capsys, make, folder):
    make("a.jpg", "b.jpg")
    code, out, _err = run(capsys, "preview", folder, "-p", "?", "--json")
    assert code == 1
    assert json.loads(out)["summary"]["problems"] == 2


def test_preview_several_folders_shows_a_folder_column(capsys, make, folder):
    make("a.txt", where=folder / "one")
    make("b.txt", where=folder / "two")
    code, out, _err = run(capsys, "preview", folder / "one", folder / "two", "-p", "{parent}-{name}")
    assert code == 0
    assert "Folder" in out.splitlines()[0]
    assert "one-a.txt" in out and "two-b.txt" in out


def test_options_reach_the_rules(capsys, make, folder):
    make("Holiday Photo 3.JPEG", "Holiday Photo 1.JPEG", "Holiday Photo 2.JPEG")
    code, out, _err = run(
        capsys, "preview", folder, "--find", "holiday photo ", "--replace", "", "-i",
        "-p", "{n}-{name}", "--set-ext", "jpg", "--start", "10", "--step", "10", "--pad", "4",
        "--sort", "name", "--reverse", "--case", "upper",
    )
    assert code == 0
    assert "0010-3.jpg" in out and "0030-1.jpg" in out


def test_regex_option(capsys, make, folder):
    make("2024-05-17 party.jpg")
    code, out, _err = run(capsys, "preview", folder, "--regex", "--find", r"(\d+)-(\d+)-(\d+) (.*)", "--replace", r"\4 \3.\2.\1")
    assert code == 0
    assert "party 17.05.2024.jpg" in out


def test_only_and_recursive(capsys, make, folder):
    make("a.jpg", "b.txt")
    make("c.jpg", where=folder / "sub")
    code, out, _err = run(capsys, "preview", folder, "-r", "--only", "jpg", "-p", "p{n}", "--per-folder")
    assert code == 0
    assert "a.jpg" in out and "c.jpg" in out and "b.txt" not in out


def test_pad_auto_and_bad_pad(capsys, photos, folder):
    assert run(capsys, "preview", folder, "-p", "{n}", "--pad", "auto")[0] == 0
    with pytest.raises(SystemExit) as stop:
        cli.main(["preview", str(folder), "--pad", "lots"])
    assert stop.value.code == 2
    with pytest.raises(SystemExit):
        cli.main(["preview", str(folder), "--pad", "40"])


def test_ext_and_set_ext_are_exclusive(capsys, photos, folder):
    with pytest.raises(SystemExit) as stop:
        cli.main(["preview", str(folder), "--ext", "lower", "--set-ext", "png"])
    assert stop.value.code == 2


def test_bad_pattern_is_a_usage_error(capsys, photos, folder):
    code, _out, err = run(capsys, "preview", folder, "-p", "{nmae}")
    assert code == 2
    assert "did you mean {name}?" in err


def test_bad_rule_value_is_a_usage_error(capsys, photos, folder):
    code, _out, err = run(capsys, "preview", folder, "--step", "0")
    assert code == 2
    assert "'step' must be between" in err


def test_missing_path_is_a_usage_error(capsys, folder):
    code, _out, err = run(capsys, "preview", folder / "nothing.txt")
    assert code == 2
    assert "No such file or folder" in err


def test_empty_folder(capsys, folder):
    code, _out, err = run(capsys, "preview", folder)
    assert code == 2
    assert "No files to rename" in err


def test_apply_with_yes(capsys, photos, folder):
    code, out, _err = run(capsys, "apply", folder, "-p", "trip-{n}", "--ext", "lower", "--yes")
    assert code == 0
    assert "Renamed 3 files (batch 1)." in out
    assert "namesmith undo" in out
    assert names_in(folder) == ["trip-1.jpg", "trip-2.jpg", "trip-3.jpg"]
    assert Journal().last().count == 3


def test_apply_asks_first(capsys, photos, folder, answer):
    answer("y\n")
    code, out, _err = run(capsys, "apply", folder, "-p", "x{n}")
    assert code == 0
    assert "Rename 3 files? [y/N]" in out
    assert names_in(folder) == ["x1.JPG", "x2.JPG", "x3.JPG"]


@pytest.mark.parametrize("reply", ["n\n", "\n", "maybe\n", ""])
def test_apply_declined(capsys, photos, folder, answer, reply):
    answer(reply)
    code, out, _err = run(capsys, "apply", folder, "-p", "x{n}")
    assert code == 1
    assert "Nothing was changed." in out
    assert names_in(folder) == ["IMG_2041.JPG", "IMG_2042.JPG", "IMG_2043.JPG"]


def test_apply_without_terminal_needs_yes(capsys, photos, folder, monkeypatch):
    monkeypatch.setattr(cli, "interactive", lambda: False)
    code, _out, err = run(capsys, "apply", folder, "-p", "x{n}")
    assert code == 1
    assert "Add --yes" in err
    assert names_in(folder) == ["IMG_2041.JPG", "IMG_2042.JPG", "IMG_2043.JPG"]


def test_interactive_check_survives_odd_stdin(monkeypatch):
    monkeypatch.setattr(sys, "stdin", None)
    assert cli.interactive() is False


def test_apply_with_problems_changes_nothing(capsys, make, folder):
    make("a.jpg", "b.jpg", "c.png")
    code, out, _err = run(capsys, "apply", folder, "-p", "photo", "--yes")
    assert code == 1
    assert "Nothing was renamed" in out
    assert names_in(folder) == ["a.jpg", "b.jpg", "c.png"]


def test_apply_skipping_problems(capsys, make, folder):
    make("a.jpg", "b.jpg", "c.png")
    code, out, _err = run(capsys, "apply", folder, "-p", "photo", "--yes", "--skip-problems")
    assert code == 0
    assert "Leaving 2 files with problems as they are." in out
    assert "Renamed 1 file (batch 1)." in out
    assert names_in(folder) == ["a.jpg", "b.jpg", "photo.png"]


def test_apply_when_every_file_has_a_problem(capsys, make, folder):
    make("a.jpg", "b.jpg")
    code, out, _err = run(capsys, "apply", folder, "-p", "photo", "--yes", "--skip-problems")
    assert code == 1
    assert "Nothing to rename." in out


def test_apply_with_nothing_to_change(capsys, photos, folder):
    code, out, _err = run(capsys, "apply", folder, "--yes")
    assert code == 0
    assert "Nothing to rename." in out
    assert Journal().batches() == []


def test_apply_json(capsys, photos, folder):
    code, out, _err = run(capsys, "apply", folder, "-p", "x{n}", "--yes", "--json")
    data = json.loads(out)
    assert code == 0
    assert data["batch"] == 1
    assert data["outcome"]["status"] == "done"
    assert len(data["outcome"]["renamed"]) == 3


def test_apply_json_with_problems(capsys, make, folder):
    make("a.jpg", "b.jpg")
    code, out, _err = run(capsys, "apply", folder, "-p", "photo", "--yes", "--json")
    data = json.loads(out)
    assert code == 1
    assert data["outcome"] is None
    assert data["summary"]["problems"] == 2


def test_apply_json_with_nothing_to_do(capsys, photos, folder):
    code, out, _err = run(capsys, "apply", folder, "--yes", "--json")
    assert code == 0
    assert json.loads(out)["outcome"] is None


def test_apply_json_needs_yes(capsys, photos, folder):
    code, _out, err = run(capsys, "apply", folder, "-p", "x{n}", "--json")
    assert code == 2
    assert "--json needs --yes" in err


def test_apply_failure_is_reported(capsys, photos, folder, monkeypatch):
    import namesmith.apply as module

    calls = []

    def flaky(source, target):
        calls.append(1)
        if len(calls) == 4:
            raise PermissionError(13, "Permission denied")
        module_rename(source, target)

    module_rename = module.os.rename
    monkeypatch.setattr(module.os, "rename", flaky)
    code, _out, err = run(capsys, "apply", folder, "-p", "x{n}", "--yes")
    assert code == 1
    assert "Renaming stopped: Could not rename 'IMG_2041.JPG' to 'x1.JPG': Permission denied" in err
    assert "Every file is back under its old name." in err
    assert names_in(folder) == ["IMG_2041.JPG", "IMG_2042.JPG", "IMG_2043.JPG"]
    assert Journal().batches() == []


def test_apply_reports_stranded_files(capsys, photos, folder, monkeypatch):
    import namesmith.apply as module

    calls = []
    real = module.os.rename

    def flaky(source, target):
        calls.append(1)
        if len(calls) in (4, 5):
            raise PermissionError(13, "Permission denied")
        real(source, target)

    monkeypatch.setattr(module.os, "rename", flaky)
    code, _out, err = run(capsys, "apply", folder, "-p", "x{n}", "--yes")
    assert code == 1
    assert "could not be given their old names back" in err
    assert "(was IMG_2043.JPG)" in err


def test_apply_cancelled_by_interrupt(capsys, photos, folder, monkeypatch):
    import namesmith.cli as module

    def interrupted(plan, **options):
        from namesmith.apply import apply_plan

        return apply_plan(plan, should_stop=lambda: True)

    monkeypatch.setattr(module, "apply_plan", interrupted)
    code, _out, err = run(capsys, "apply", folder, "-p", "x{n}", "--yes")
    assert code == 130
    assert "Cancelled." in err
    assert "Every file is back under its old name." in err


def test_apply_when_journal_cannot_be_saved(capsys, photos, folder, monkeypatch, tmp_path):
    blocker = tmp_path / "blocker"
    blocker.write_text("x")
    monkeypatch.setenv("NAMESMITH_HOME", str(blocker))
    code, out, err = run(capsys, "apply", folder, "-p", "x{n}", "--yes")
    assert code == 0
    assert "Renamed 3 files." in out
    assert "could not be saved for undo" in err


def test_sigint_handler_is_restored(capsys, photos, folder):
    import signal

    before = signal.getsignal(signal.SIGINT)
    run(capsys, "apply", folder, "-p", "x{n}", "--yes")
    assert signal.getsignal(signal.SIGINT) is before


def test_undo_last_batch(capsys, photos, folder):
    run(capsys, "apply", folder, "-p", "trip-{n}", "--yes")
    code, out, _err = run(capsys, "undo", "--yes")
    assert code == 0
    assert "Undo batch 1" in out
    assert "Put back 3 old names from batch 1." in out
    assert names_in(folder) == ["IMG_2041.JPG", "IMG_2042.JPG", "IMG_2043.JPG"]
    assert Journal().get(1).undone


def test_undo_twice(capsys, photos, folder):
    run(capsys, "apply", folder, "-p", "trip-{n}", "--yes")
    run(capsys, "undo", "--yes")
    code, _out, err = run(capsys, "undo", "--yes")
    assert code == 1
    assert "Nothing to undo" in err
    code, _out, err = run(capsys, "undo", "1", "--yes")
    assert code == 1
    assert "Batch 1 was already undone." in err


def test_undo_specific_batch(capsys, make, folder):
    make("a.txt", "b.txt")
    run(capsys, "apply", folder / "a.txt", "-p", "first", "--yes")
    run(capsys, "apply", folder / "b.txt", "-p", "second", "--yes")
    code, _out, _err = run(capsys, "undo", "1", "--yes")
    assert code == 0
    assert names_in(folder) == ["a.txt", "second.txt"]


def test_undo_unknown_batch(capsys):
    code, _out, err = run(capsys, "undo", "7", "--yes")
    assert code == 1
    assert "There is no batch 7" in err


def test_undo_with_nothing_recorded(capsys):
    code, _out, err = run(capsys, "undo", "--yes")
    assert code == 1
    assert "Nothing to undo" in err


def test_undo_blocked_by_a_missing_file(capsys, photos, folder):
    run(capsys, "apply", folder, "-p", "trip-{n}", "--yes")
    (folder / "trip-2.JPG").rename(folder / "elsewhere.JPG")
    code, out, _err = run(capsys, "undo", "--yes")
    assert code == 1
    assert "The file is no longer there" in out
    assert "Nothing was changed" in out
    assert "trip-1.JPG" in names_in(folder)


def test_partial_undo_then_the_rest(capsys, photos, folder):
    run(capsys, "apply", folder, "-p", "trip-{n}", "--yes")
    (folder / "trip-2.JPG").rename(folder / "elsewhere.JPG")
    code, out, _err = run(capsys, "undo", "--yes", "--skip-problems")
    assert code == 0
    assert "Put back 2 old names" in out
    assert names_in(folder) == ["IMG_2041.JPG", "IMG_2043.JPG", "elsewhere.JPG"]
    batch = Journal().get(1)
    assert not batch.undone
    assert batch.count == 1
    (folder / "elsewhere.JPG").rename(folder / "trip-2.JPG")
    code, _out, _err = run(capsys, "undo", "--yes")
    assert code == 0
    assert names_in(folder) == ["IMG_2041.JPG", "IMG_2042.JPG", "IMG_2043.JPG"]
    assert Journal().get(1).undone


def test_undo_with_only_problems_left(capsys, photos, folder):
    run(capsys, "apply", folder, "-p", "trip-{n}", "--yes")
    for path in folder.iterdir():
        path.unlink()
    code, out, _err = run(capsys, "undo", "--yes", "--skip-problems")
    assert code == 1
    assert "Nothing to put back." in out


def test_undo_asks_first(capsys, photos, folder, answer):
    run(capsys, "apply", folder, "-p", "trip-{n}", "--yes")
    answer("no\n")
    code, out, _err = run(capsys, "undo")
    assert code == 1
    assert "Put back 3 old names? [y/N]" in out
    assert Journal().last() is not None


def test_undo_json(capsys, photos, folder):
    run(capsys, "apply", folder, "-p", "trip-{n}", "--yes")
    code, out, _err = run(capsys, "undo", "--yes", "--json")
    data = json.loads(out)
    assert code == 0
    assert data["batch"] == 1
    assert data["outcome"]["status"] == "done"


def test_undo_json_needs_yes(capsys):
    code, _out, err = run(capsys, "undo", "--json")
    assert code == 2


def test_undo_json_with_problem(capsys, photos, folder):
    run(capsys, "apply", folder, "-p", "trip-{n}", "--yes")
    (folder / "trip-1.JPG").unlink()
    code, out, _err = run(capsys, "undo", "--yes", "--json")
    assert code == 1
    assert json.loads(out)["outcome"] is None


def test_undo_json_with_nothing_left(capsys, photos, folder):
    run(capsys, "apply", folder, "-p", "trip-{n}", "--yes")
    for path in folder.iterdir():
        path.unlink()
    code, out, _err = run(capsys, "undo", "--yes", "--json", "--skip-problems")
    assert code == 1
    assert json.loads(out)["outcome"] is None


def test_log_when_empty(capsys):
    code, out, _err = run(capsys, "log")
    assert code == 0
    assert "The journal is empty" in out


def test_log_lists_newest_first(capsys, make, folder):
    make("a.txt", "b.txt")
    run(capsys, "apply", folder / "a.txt", "-p", "first", "--yes")
    run(capsys, "apply", folder / "b.txt", "-p", "second", "--yes")
    run(capsys, "undo", "--yes")
    code, out, _err = run(capsys, "log")
    lines = [line for line in out.splitlines() if line.strip()[:1].isdigit()]
    assert code == 0
    assert lines[0].split()[0] == "2" and "undone" in lines[0]
    assert lines[1].split()[0] == "1" and "undone" not in lines[1]


def test_log_limit(capsys, make, folder):
    make("a.txt", "b.txt")
    run(capsys, "apply", folder / "a.txt", "-p", "first", "--yes")
    run(capsys, "apply", folder / "b.txt", "-p", "second", "--yes")
    code, out, _err = run(capsys, "log", "-n", "1", "--json")
    assert [batch["id"] for batch in json.loads(out)] == [2]
    with pytest.raises(SystemExit):
        cli.main(["log", "-n", "0"])
    with pytest.raises(SystemExit):
        cli.main(["log", "-n", "many"])


def test_log_one_batch(capsys, photos, folder):
    run(capsys, "apply", folder, "-p", "trip-{n}", "--yes")
    code, out, _err = run(capsys, "log", "1")
    assert code == 0
    assert "Batch 1 from" in out
    assert "IMG_2041.JPG" in out and "trip-1.JPG" in out


def test_log_one_batch_in_several_folders(capsys, make, folder):
    make("a.txt", where=folder / "one")
    make("b.txt", where=folder / "two")
    run(capsys, "apply", folder / "one", folder / "two", "-p", "x", "--yes")
    code, out, _err = run(capsys, "log", "1")
    assert "Folder" in out
    code, out, _err = run(capsys, "log")
    assert "2 folders" in out


def test_log_one_batch_json_and_unknown(capsys, photos, folder):
    run(capsys, "apply", folder, "-p", "trip-{n}", "--yes")
    code, out, _err = run(capsys, "log", "1", "--json")
    assert json.loads(out)["id"] == 1
    code, _out, err = run(capsys, "log", "5")
    assert code == 1
    assert "There is no batch 5" in err


def test_log_reports_a_damaged_journal(capsys, isolated_home):
    isolated_home.mkdir(parents=True, exist_ok=True)
    (isolated_home / "journal.json").write_text("garbage")
    code, _out, err = run(capsys, "log")
    assert code == 0
    assert "damaged" in err


def test_gui_command_passes_files(monkeypatch, capsys, photos, folder):
    import namesmith.gui.app as app

    seen = []
    monkeypatch.setattr(app, "run_window", lambda files: seen.append(files) or 0)
    assert cli.main(["gui", str(folder), "--only", "jpg"]) == 0
    assert [path.name for path in seen[0]] == ["IMG_2041.JPG", "IMG_2042.JPG", "IMG_2043.JPG"]


def test_no_command_opens_the_window(monkeypatch):
    import namesmith.gui.app as app

    seen = []
    monkeypatch.setattr(app, "run_window", lambda files: seen.append(files) or 0)
    assert cli.main([]) == 0
    assert seen == [[]]


def test_gui_without_qt(monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "namesmith.gui.app", None)
    code, _out, err = run(capsys, "gui")
    assert code == 1
    assert "needs PyQt6" in err


def test_display_folder_uses_tilde(monkeypatch, tmp_path):
    from pathlib import Path

    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    assert cli.display_folder(tmp_path / "pics") == "~/pics"
    assert cli.display_folder(tmp_path) == "~"
    assert cli.display_folder("/elsewhere") == "/elsewhere"


def test_arrow_falls_back_to_ascii():
    from rich.console import Console

    assert cli._arrow(Console(file=io.StringIO())) in {"→", "->"}

    class Narrow:
        encoding = "cp1252"

    assert cli._arrow(Narrow()) == "->"


def test_run_exits_with_the_code(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["namesmith", "log", "--json"])
    with pytest.raises(SystemExit) as stop:
        cli.run()
    assert stop.value.code == 0


def test_module_entry_point(tmp_path, make, folder):
    make("one.txt")
    env = {"NAMESMITH_HOME": str(tmp_path / "home"), "PATH": "", "COLUMNS": "120"}
    result = subprocess.run(
        [sys.executable, "-m", "namesmith", "apply", str(folder), "-p", "two", "--yes"],
        capture_output=True,
        text=True,
        env={**env, "SYSTEMROOT": ""},
    )
    assert result.returncode == 0, result.stderr
    assert "Renamed 1 file (batch 1)." in result.stdout
    assert names_in(folder) == ["two.txt"]


def test_progress_bar_for_large_batches(capsys, make, folder, monkeypatch):
    from rich.console import Console as RealConsole

    make(*[f"f{index}.txt" for index in range(25)])
    monkeypatch.setattr(cli, "Console", lambda **options: RealConsole(force_terminal=not options.get("stderr"), **options))
    code, out, _err = run(capsys, "apply", folder, "-p", "g{n}", "--yes")
    assert code == 0
    assert "Renamed 25 files" in out
    assert all(name.startswith("g") for name in names_in(folder))
