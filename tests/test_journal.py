import json

import pytest

from namesmith.errors import JournalError
from namesmith.journal import KEEP, Batch, Journal
from namesmith.storage import data_home, journal_path, window_path


@pytest.fixture
def journal(tmp_path):
    return Journal(tmp_path / "data" / "journal.json")


def test_empty_journal(journal):
    assert journal.batches() == []
    assert journal.last() is None


def test_record_and_read_back(journal, tmp_path):
    batch = journal.record([(tmp_path / "a.jpg", tmp_path / "b.jpg")])
    assert batch.id == 1
    assert batch.count == 1
    assert batch.moves == ((str(tmp_path / "a.jpg"), str(tmp_path / "b.jpg")),)
    assert not batch.undone
    assert journal.batches() == [batch]
    assert journal.last() == batch
    assert journal.get(1) == batch


def test_ids_keep_growing(journal):
    first = journal.record([("/x/a", "/x/b")])
    second = journal.record([("/x/c", "/x/d")])
    assert (first.id, second.id) == (1, 2)
    assert journal.last() == second


def test_record_needs_moves(journal):
    with pytest.raises(JournalError, match="at least one"):
        journal.record([])


def test_file_format(journal):
    journal.record([("/x/a", "/x/b")])
    data = json.loads(journal.path.read_text())
    assert data["format"] == 1
    assert data["batches"][0]["moves"] == [["/x/a", "/x/b"]]
    assert data["batches"][0]["undone"] is False


def test_get_unknown_batch(journal):
    journal.record([("/x/a", "/x/b")])
    with pytest.raises(JournalError, match="no batch 9"):
        journal.get(9)


def test_settle_undo_marks_batch_undone(journal):
    batch = journal.record([("/x/a", "/x/b"), ("/x/c", "/x/d")])
    updated = journal.settle_undo(batch.id, [("/x/b", "/x/a"), ("/x/d", "/x/c")])
    assert updated.undone
    assert updated.moves == batch.moves
    assert journal.last() is None


def test_partial_undo_keeps_the_rest(journal):
    batch = journal.record([("/x/a", "/x/b"), ("/x/c", "/x/d")])
    updated = journal.settle_undo(batch.id, [("/x/b", "/x/a")])
    assert not updated.undone
    assert updated.moves == (("/x/c", "/x/d"),)
    assert journal.last() == updated


def test_last_skips_undone_batches(journal):
    first = journal.record([("/x/a", "/x/b")])
    second = journal.record([("/x/c", "/x/d")])
    journal.settle_undo(second.id, [("/x/d", "/x/c")])
    assert journal.last() == first


def test_settle_unknown_batch(journal):
    with pytest.raises(JournalError):
        journal.settle_undo(4, [])


def test_keeps_only_recent_batches(journal):
    for index in range(KEEP + 5):
        journal.record([(f"/x/{index}", f"/x/{index}-new")])
    batches = journal.batches()
    assert len(batches) == KEEP
    assert batches[0].id == 6
    assert batches[-1].id == KEEP + 5


@pytest.mark.parametrize(
    "content",
    [
        "not json",
        "[]",
        '{"batches": 3}',
        '{"batches": [5]}',
        '{"batches": [{"id": "1", "when": "x", "moves": [["a", "b"]]}]}',
        '{"batches": [{"id": true, "when": "x", "moves": [["a", "b"]]}]}',
        '{"batches": [{"id": 1, "when": "x", "moves": []}]}',
        '{"batches": [{"id": 1, "when": "x", "moves": [["a"]]}]}',
        '{"batches": [{"id": 1, "when": "x", "moves": [["a", 2]]}]}',
        '{"batches": [{"id": 1, "when": "x", "undone": "no", "moves": [["a", "b"]]}]}',
        '{"batches": [{"id": 1, "moves": [["a", "b"]]}]}',
    ],
)
def test_damaged_journal_is_set_aside(journal, content):
    journal.path.parent.mkdir(parents=True)
    journal.path.write_text(content)
    assert journal.batches() == []
    assert "damaged" in journal.notice
    kept = list(journal.path.parent.glob("journal.damaged-*.json"))
    assert len(kept) == 1
    assert kept[0].read_text() == content
    assert not journal.path.exists()


def test_two_damaged_files_in_the_same_second(journal, monkeypatch):
    import namesmith.storage as storage

    class Frozen:
        @staticmethod
        def now():
            from datetime import datetime

            return datetime(2026, 1, 2, 3, 4, 5)

    monkeypatch.setattr(storage, "datetime", Frozen)
    journal.path.parent.mkdir(parents=True)
    for _ in range(2):
        journal.path.write_text("broken")
        journal.batches()
    assert sorted(path.name for path in journal.path.parent.iterdir()) == [
        "journal.damaged-20260102-030405-2.json",
        "journal.damaged-20260102-030405.json",
    ]


def test_record_after_damage_starts_fresh(journal):
    journal.path.parent.mkdir(parents=True)
    journal.path.write_text("{{{")
    batch = journal.record([("/x/a", "/x/b")])
    assert batch.id == 1
    assert len(journal.batches()) == 1


def test_unreadable_journal(journal):
    journal.path.mkdir(parents=True)
    with pytest.raises(JournalError, match="Could not read"):
        journal.batches()


def test_unwritable_journal(tmp_path):
    blocker = tmp_path / "blocker"
    blocker.write_text("a file where a folder should be")
    journal = Journal(blocker / "journal.json")
    with pytest.raises(JournalError, match="Could not save"):
        journal.record([("/x/a", "/x/b")])


def test_batch_helpers():
    batch = Batch(3, "2026-12-20T18:03:11", (("/p/a", "/p/b"), ("/q/c", "/q/d"), ("/p/e", "/p/f")))
    assert batch.folders == ("/p", "/q")
    assert batch.moment.hour == 18
    assert batch.reverse_pairs() == [("/p/b", "/p/a"), ("/q/d", "/q/c"), ("/p/f", "/p/e")]
    assert Batch(1, "yesterday", (("a", "b"),)).moment is None


def test_default_location_follows_the_environment(monkeypatch, tmp_path):
    monkeypatch.setenv("NAMESMITH_HOME", str(tmp_path / "custom"))
    assert data_home() == tmp_path / "custom"
    assert journal_path() == tmp_path / "custom" / "journal.json"
    assert window_path() == tmp_path / "custom" / "window.json"
    assert Journal().path == tmp_path / "custom" / "journal.json"


def test_default_location_without_override(monkeypatch, tmp_path):
    import namesmith.storage as storage

    monkeypatch.delenv("NAMESMITH_HOME")
    monkeypatch.setattr(storage.Path, "home", lambda: tmp_path)
    monkeypatch.setattr(storage.sys, "platform", "linux")
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    assert data_home() == tmp_path / ".local" / "share" / "namesmith"
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    assert data_home() == tmp_path / "xdg" / "namesmith"
    monkeypatch.setattr(storage.sys, "platform", "darwin")
    assert data_home() == tmp_path / "Library" / "Application Support" / "namesmith"
    monkeypatch.setattr(storage.sys, "platform", "win32")
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))
    assert data_home() == tmp_path / "roaming" / "namesmith"
