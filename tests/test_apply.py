import os
import random

import pytest

from conftest import names_in
from namesmith.apply import CANCELLED, DONE, FAILED, Outcome, apply_plan
from namesmith.errors import PlanError
from namesmith.plan import build_plan, plan_moves
from namesmith.rules import Rules


def contents(folder):
    return {path.name: path.read_text() for path in folder.iterdir()}


def test_renames_files(make, folder):
    files = make("IMG_1.JPG", "IMG_2.JPG")
    plan = build_plan(files, Rules(template="trip-{n}", extension="lower"))
    outcome = apply_plan(plan)
    assert outcome.ok
    assert outcome.status == DONE
    assert names_in(folder) == ["trip-1.jpg", "trip-2.jpg"]
    assert (folder / "trip-1.jpg").read_text() == "content of IMG_1.JPG"
    assert [(old.name, new.name) for old, new in outcome.moves] == [("IMG_1.JPG", "trip-1.jpg"), ("IMG_2.JPG", "trip-2.jpg")]


def test_unchanged_files_are_left_alone(make, folder):
    files = make("a.txt", "keep.txt")
    outcome = apply_plan(build_plan(files, Rules(find="a", replace="b")))
    assert [old.name for old, _new in outcome.moves] == ["a.txt"]
    assert names_in(folder) == ["b.txt", "keep.txt"]


def test_swap(make, folder):
    first, second = make("a.txt", "b.txt")
    outcome = apply_plan(plan_moves([(first, second), (second, first)]))
    assert outcome.ok
    assert contents(folder) == {"a.txt": "content of b.txt", "b.txt": "content of a.txt"}


def test_shift_numbers_up(make, folder):
    files = make("1.txt", "2.txt", "3.txt")
    apply_plan(build_plan(files, Rules(template="{n}", start=2)))
    assert contents(folder) == {"2.txt": "content of 1.txt", "3.txt": "content of 2.txt", "4.txt": "content of 3.txt"}


def test_case_only_change(make, folder):
    (path,) = make("PHOTO.JPG")
    apply_plan(build_plan([path], Rules(case="lower", extension="lower")))
    assert names_in(folder) == ["photo.jpg"]


def test_no_spare_files_left_behind(make, folder):
    files = make(*[f"f{index}.txt" for index in range(20)])
    apply_plan(build_plan(files, Rules(template="g{n}", order="name", reverse=True)))
    assert not [name for name in names_in(folder) if name.startswith(".namesmith")]
    assert len(names_in(folder)) == 20


def test_progress_reports_every_step(make):
    files = make("a", "b", "c")
    seen = []
    apply_plan(build_plan(files, Rules(template="x{n}")), on_progress=lambda done, total: seen.append((done, total)))
    assert seen == [(step, 6) for step in range(1, 7)]


def test_refuses_plan_with_problems(make):
    plan = build_plan(make("a", "b", "c.png"), Rules(template="same"))
    with pytest.raises(PlanError, match="problems"):
        apply_plan(plan)


def test_refuses_plan_without_changes(make):
    with pytest.raises(PlanError, match="nothing to rename"):
        apply_plan(build_plan(make("a")))


def test_skipping_plan_renames_the_rest(make, folder):
    plan = build_plan(make("a.jpg", "b.jpg", "c.png"), Rules(template="photo"))
    outcome = apply_plan(plan.without_problems())
    assert outcome.ok
    assert names_in(folder) == ["a.jpg", "b.jpg", "photo.png"]


class FailingRename:
    def __init__(self, fail_at, error=None):
        self.calls = 0
        self.fail_at = fail_at
        self.error = error or PermissionError(13, "Permission denied")

    def __call__(self, source, target):
        self.calls += 1
        if self.calls == self.fail_at:
            raise self.error
        os.rename(source, target)


@pytest.mark.parametrize("fail_at", [1, 2, 3, 4, 5, 6])
def test_failure_at_any_step_puts_everything_back(make, folder, fail_at):
    files = make("a.txt", "b.txt", "c.txt")
    before = contents(folder)
    outcome = apply_plan(build_plan(files, Rules(template="new-{n}")), rename=FailingRename(fail_at))
    assert outcome.status == FAILED
    assert outcome.restored
    assert not outcome.moves
    assert "Permission denied" in outcome.error
    assert contents(folder) == before


def test_failure_message_in_first_phase(make):
    files = make("a.txt", "b.txt")
    outcome = apply_plan(build_plan(files, Rules(template="z{n}")), rename=FailingRename(2))
    assert outcome.error == "Could not rename 'b.txt': Permission denied"


def test_failure_message_in_second_phase(make):
    files = make("a.txt", "b.txt")
    outcome = apply_plan(build_plan(files, Rules(template="z{n}")), rename=FailingRename(4))
    assert outcome.error == "Could not rename 'b.txt' to 'z2.txt': Permission denied"


def test_os_error_without_text(make):
    outcome = apply_plan(build_plan(make("a.txt"), Rules(template="z")), rename=FailingRename(1, OSError("odd")))
    assert outcome.error == "Could not rename 'a.txt': odd"


def test_unexpected_error_is_caught_and_rolled_back(make, folder):
    files = make("a.txt", "b.txt")
    before = contents(folder)
    outcome = apply_plan(build_plan(files, Rules(template="z{n}")), rename=FailingRename(3, RuntimeError("boom")))
    assert outcome.status == FAILED
    assert outcome.error == "Unexpected error: boom"
    assert contents(folder) == before


def test_rollback_that_fails_reports_stranded_files(make, folder):
    files = make("a.txt", "b.txt")
    calls = []

    def rename(source, target):
        calls.append((os.path.basename(source), os.path.basename(target)))
        if len(calls) == 4:
            raise PermissionError(13, "Permission denied")
        if len(calls) == 5:
            raise PermissionError(13, "Still denied")
        os.rename(source, target)

    outcome = apply_plan(build_plan(files, Rules(template="z{n}")), rename=rename)
    assert outcome.status == FAILED
    assert not outcome.restored
    assert [(now.name, was.name) for now, was in outcome.stranded] == [("z1.txt", "a.txt")]
    assert "b.txt" in names_in(folder)
    assert "z1.txt" in names_in(folder)


def test_stranded_in_spare_name(make, folder):
    files = make("a.txt", "b.txt")
    calls = []

    def rename(source, target):
        calls.append(target)
        if len(calls) in (2, 3):
            raise PermissionError(13, "Permission denied")
        os.rename(source, target)

    outcome = apply_plan(build_plan(files, Rules(template="z{n}")), rename=rename)
    assert len(outcome.stranded) == 1
    now, was = outcome.stranded[0]
    assert now.name.startswith(".namesmith-")
    assert was.name == "a.txt"


@pytest.mark.parametrize("stop_after", [0, 1, 2, 3, 5])
def test_cancel_puts_everything_back(make, folder, stop_after):
    files = make("a.txt", "b.txt", "c.txt")
    before = contents(folder)
    checks = []

    def should_stop():
        checks.append(1)
        return len(checks) > stop_after

    outcome = apply_plan(build_plan(files, Rules(template="z{n}")), should_stop=should_stop)
    assert outcome.status == CANCELLED
    assert outcome.restored
    assert contents(folder) == before


def test_name_that_appears_while_renaming_is_never_overwritten(make, folder):
    files = make("a.txt", "b.txt")
    plan = build_plan(files, Rules(template="z{n}"))
    calls = []

    def rename(source, target):
        calls.append(1)
        os.rename(source, target)
        if len(calls) == 2:
            (folder / "z1.txt").write_text("someone else")

    outcome = apply_plan(plan, rename=rename)
    assert outcome.status == FAILED
    assert "'z1.txt' appeared in the folder" in outcome.error
    assert (folder / "z1.txt").read_text() == "someone else"
    assert (folder / "a.txt").read_text() == "content of a.txt"
    assert (folder / "b.txt").read_text() == "content of b.txt"


def test_spare_name_avoids_existing_files(make, folder, monkeypatch):
    import namesmith.apply as module

    monkeypatch.setattr(module.secrets, "token_hex", lambda _size: "feedf00d")
    (folder / ".namesmith-feedf00d-0.part").write_text("in the way")
    files = make("a.txt")
    outcome = apply_plan(build_plan(files, Rules(template="b")))
    assert outcome.ok
    assert (folder / ".namesmith-feedf00d-0.part").read_text() == "in the way"
    assert (folder / "b.txt").read_text() == "content of a.txt"


def test_outcome_to_dict(tmp_path):
    outcome = Outcome(DONE, moves=((tmp_path / "a", tmp_path / "b"),))
    assert outcome.to_dict() == {
        "status": "done",
        "renamed": [{"source": str(tmp_path / "a"), "target": str(tmp_path / "b")}],
        "error": "",
        "stranded": [],
    }
    assert not outcome.restored
    stuck = Outcome(FAILED, error="x", stranded=((tmp_path / "c", tmp_path / "d"),))
    assert stuck.to_dict()["stranded"] == [{"now": str(tmp_path / "c"), "was": str(tmp_path / "d")}]


@pytest.mark.parametrize("seed", range(25))
def test_random_permutations_land_where_planned(tmp_path, seed):
    chooser = random.Random(seed)
    folder = tmp_path / f"case{seed}"
    folder.mkdir()
    count = chooser.randint(1, 9)
    pool = [f"n{index}.dat" for index in range(count + chooser.randint(0, 4))]
    present = chooser.sample(pool, count)
    for name in present:
        (folder / name).write_text(name)
    wanted = chooser.sample(pool, count)
    plan = plan_moves([(folder / old, folder / new) for old, new in zip(present, wanted)])
    if not plan.ready:
        assert all(old == new for old, new in zip(present, wanted)) or plan.problems
        return
    outcome = apply_plan(plan)
    assert outcome.ok
    assert {path.name: path.read_text() for path in folder.iterdir()} == dict(zip(wanted, present))


@pytest.mark.parametrize("seed", range(15))
def test_random_failures_always_restore(tmp_path, seed):
    chooser = random.Random(1000 + seed)
    folder = tmp_path / f"case{seed}"
    folder.mkdir()
    count = chooser.randint(2, 8)
    names = [f"f{index}.txt" for index in range(count)]
    for name in names:
        (folder / name).write_text(name)
    shuffled = names[:]
    while shuffled == names:
        chooser.shuffle(shuffled)
    plan = plan_moves([(folder / old, folder / new) for old, new in zip(names, shuffled)])
    fail_at = chooser.randint(1, len(plan.changes) * 2)
    outcome = apply_plan(plan, rename=FailingRename(fail_at))
    assert outcome.status == FAILED
    assert outcome.restored
    assert {path.name: path.read_text() for path in folder.iterdir()} == {name: name for name in names}
