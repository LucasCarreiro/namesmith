import os
import time

import pytest

from namesmith.errors import TemplateError
from namesmith.plan import (
    DUPLICATE,
    EXISTS,
    INVALID,
    MISSING,
    RENAME,
    SAME,
    Plan,
    build_plan,
    plan_moves,
)
from namesmith.rules import Rules


def targets(plan):
    return [item.target.name for item in plan.items]


def statuses(plan):
    return [item.status for item in plan.items]


def test_empty_plan():
    plan = build_plan([], Rules())
    assert plan.items == ()
    assert not plan.ready
    assert plan.summary() == "No files"


def test_default_rules_change_nothing(make):
    plan = build_plan(make("a.txt", "b.txt"))
    assert statuses(plan) == [SAME, SAME]
    assert not plan.ready
    assert plan.summary() == "0 to rename, 2 unchanged"


def test_numbered_names(make):
    files = make("IMG_1.JPG", "IMG_2.JPG", "IMG_3.JPG")
    plan = build_plan(files, Rules(template="trip-{n}", extension="lower"))
    assert targets(plan) == ["trip-1.jpg", "trip-2.jpg", "trip-3.jpg"]
    assert statuses(plan) == [RENAME] * 3
    assert plan.ready
    assert plan.summary() == "3 to rename"
    assert all(item.target.parent == item.source.parent for item in plan.items)


def test_auto_padding_fits_the_largest_number(make):
    files = make(*[f"f{index}.txt" for index in range(12)])
    plan = build_plan(files, Rules(template="{n}"))
    assert targets(plan)[0] == "01.txt"
    assert targets(plan)[-1] == "12.txt"


def test_auto_padding_counts_start_and_step(make):
    files = make("a", "b", "c")
    plan = build_plan(files, Rules(template="{n}", start=95, step=5))
    assert targets(plan) == ["095", "100", "105"]


def test_fixed_padding_and_no_padding(make):
    files = make(*[f"f{index}" for index in range(10)])
    assert targets(build_plan(files, Rules(template="{n}", padding=4)))[:2] == ["0001", "0002"]
    assert targets(build_plan(files, Rules(template="{n}", padding=0)))[:2] == ["1", "2"]


def test_start_at_zero(make):
    files = make("a", "b")
    assert targets(build_plan(files, Rules(template="x{n}", start=0))) == ["x0", "x1"]


def test_order_added_is_the_given_order(make):
    files = make("b.txt", "a.txt", "c.txt")
    plan = build_plan(files, Rules(template="{n}-{name}"))
    assert targets(plan) == ["1-b.txt", "2-a.txt", "3-c.txt"]


def test_order_by_natural_name(make):
    files = make("img10.jpg", "img9.jpg", "IMG1.jpg")
    plan = build_plan(files, Rules(template="{n}", order="name"))
    assert [item.source.name for item in plan.items] == ["IMG1.jpg", "img9.jpg", "img10.jpg"]
    assert targets(plan) == ["1.jpg", "2.jpg", "3.jpg"]


def test_order_reversed(make):
    files = make("a", "b", "c")
    plan = build_plan(files, Rules(template="{n}", order="name", reverse=True))
    assert [item.source.name for item in plan.items] == ["c", "b", "a"]


def test_order_by_modified_time(make):
    files = make("old", "new", "middle")
    now = time.time()
    for path, age in zip(files, [300, 10, 100]):
        os.utime(path, (now - age, now - age))
    plan = build_plan(files, Rules(template="{n}", order="modified"))
    assert [item.source.name for item in plan.items] == ["old", "middle", "new"]


def test_order_by_size_then_name(folder):
    for name, size in [("big", 30), ("small", 1), ("b-mid", 10), ("a-mid", 10)]:
        (folder / name).write_bytes(b"x" * size)
    files = [folder / name for name in ("big", "small", "b-mid", "a-mid")]
    plan = build_plan(files, Rules(template="{n}-{name}", order="size"))
    assert targets(plan) == ["1-small", "2-a-mid", "3-b-mid", "4-big"]


def test_numbers_restart_in_each_folder(make, folder):
    first = make("a.jpg", "b.jpg", where=folder / "one")
    second = make("c.jpg", where=folder / "two")
    plan = build_plan(first + second, Rules(template="{parent}-{n}", per_folder=True))
    assert targets(plan) == ["one-1.jpg", "one-2.jpg", "two-1.jpg"]


def test_numbers_run_on_across_folders_by_default(make, folder):
    first = make("a.jpg", where=folder / "one")
    second = make("b.jpg", where=folder / "two")
    plan = build_plan(first + second, Rules(template="{parent}-{n}"))
    assert targets(plan) == ["one-1.jpg", "two-2.jpg"]


def test_same_files_from_different_folders_do_not_clash(make, folder):
    first = make("x.jpg", where=folder / "one")
    second = make("y.jpg", where=folder / "two")
    plan = build_plan(first + second, Rules(template="photo", per_folder=True))
    assert statuses(plan) == [RENAME, RENAME]


def test_paths_are_deduplicated(make, folder):
    (path,) = make("a.txt")
    plan = build_plan([path, str(path), folder / "." / "a.txt"], Rules(template="b"))
    assert len(plan.items) == 1


def test_relative_paths_become_absolute(make, folder, monkeypatch):
    make("a.txt")
    monkeypatch.chdir(folder)
    plan = build_plan(["a.txt"], Rules(template="b"))
    assert plan.items[0].source == folder / "a.txt"


def test_date_field_uses_modification_time(make):
    (path,) = make("a.txt")
    stamp = time.mktime((2024, 3, 9, 12, 0, 0, 0, 0, -1))
    os.utime(path, (stamp, stamp))
    plan = build_plan([path], Rules(template="{date}-{name}"))
    assert targets(plan) == ["2024-03-09-a.txt"]


def test_missing_file(make, folder):
    files = make("a.txt") + [folder / "gone.txt"]
    plan = build_plan(files, Rules(template="x{n}"))
    assert statuses(plan) == [RENAME, MISSING]
    assert plan.items[1].reason == "The file is no longer there"
    assert plan.items[1].target == plan.items[1].source
    assert not plan.ready


def test_folder_is_not_renamed(folder):
    sub = folder / "sub"
    sub.mkdir()
    plan = build_plan([sub], Rules(template="x"))
    assert statuses(plan) == [INVALID]
    assert "Folders" in plan.items[0].reason


def test_empty_new_name_is_invalid(make):
    plan = build_plan(make("photo.jpg"), Rules(find="photo"))
    assert statuses(plan) == [INVALID]
    assert plan.items[0].reason == "The new name would be empty"


def test_bad_characters_are_invalid(make):
    plan = build_plan(make("a.txt"), Rules(template="what?"))
    assert statuses(plan) == [INVALID]
    assert "Windows" in plan.items[0].reason
    assert plan.items[0].target.name == "what?.txt"


def test_slash_cannot_move_files(make):
    plan = build_plan(make("a.txt"), Rules(find="a", replace="sub/a"))
    assert statuses(plan) == [INVALID]
    assert "separates folders" in plan.items[0].reason


def test_unchanged_name_with_odd_characters_is_fine(folder):
    (folder / "odd:name.txt").write_text("x")
    plan = build_plan([folder / "odd:name.txt"])
    assert statuses(plan) == [SAME]


def test_two_files_getting_the_same_name(make):
    plan = build_plan(make("a.jpg", "b.jpg", "c.png"), Rules(template="photo"))
    assert statuses(plan) == [DUPLICATE, DUPLICATE, RENAME]
    assert plan.items[0].reason == "Same new name as 'b.jpg'"
    assert plan.items[1].reason == "Same new name as 'a.jpg'"
    assert plan.summary() == "1 to rename, 2 problems"


def test_duplicates_ignore_letter_case(make):
    first, second = make("a.txt", "b.txt")
    plan = plan_moves([(first, first.with_name("Note.txt")), (second, second.with_name("note.TXT"))])
    assert statuses(plan) == [DUPLICATE, DUPLICATE]


def test_name_kept_by_another_file_ignoring_case(make):
    plan = build_plan(make("x.txt", "y.txt"), Rules(find="x", replace="Y"))
    assert statuses(plan) == [EXISTS, SAME]
    assert plan.items[0].reason == "Taken by 'y.txt', which keeps its name"


def test_name_taken_by_a_file_outside_the_batch(make):
    make("b.txt")
    plan = build_plan(make("a.txt"), Rules(template="b"))
    assert statuses(plan) == [EXISTS]
    assert plan.items[0].reason == "'b.txt' already exists in this folder"


def test_name_taken_ignoring_case(make):
    make("B.TXT")
    plan = build_plan(make("a.txt"), Rules(template="b", extension="upper"))
    assert statuses(plan) == [EXISTS]
    assert "'B.TXT'" in plan.items[0].reason


def test_name_taken_by_a_file_that_keeps_its_name(make):
    plan = build_plan(make("a.txt", "b.txt"), Rules(find="a", replace="b"))
    assert statuses(plan) == [EXISTS, SAME]
    assert plan.items[0].reason == "Taken by 'b.txt', which keeps its name"


def test_name_taken_by_a_file_with_a_problem(make):
    first, second = make("a.txt", "b.txt")
    plan = plan_moves([(first, second), (second, second.with_name("bad?.txt"))])
    assert statuses(plan) == [EXISTS, INVALID]
    assert plan.items[0].reason == "Taken by 'b.txt', which keeps its name"


def test_swapping_two_names_is_allowed(make):
    files = make("a.txt", "b.txt")
    swap = plan_moves([(files[0], files[1]), (files[1], files[0])])
    assert statuses(swap) == [RENAME, RENAME]
    assert swap.ready


def test_shifting_numbers_up_is_allowed(make):
    files = make("1.txt", "2.txt", "3.txt")
    plan = build_plan(files, Rules(template="{n}", start=2))
    assert targets(plan) == ["2.txt", "3.txt", "4.txt"]
    assert statuses(plan) == [RENAME] * 3


def test_case_only_rename(make):
    plan = build_plan(make("PHOTO.JPG"), Rules(case="lower", extension="lower"))
    assert statuses(plan) == [RENAME]
    assert targets(plan) == ["photo.jpg"]


def test_case_only_rename_next_to_a_twin(make):
    make("photo.jpg")
    plan = build_plan(make("PHOTO.JPG"), Rules(case="lower", extension="lower"))
    assert statuses(plan) == [EXISTS]


def test_unreadable_folder_falls_back_to_exists_check(make, monkeypatch):
    make("b.txt")
    files = make("a.txt", "c.txt")
    import namesmith.plan as module

    def refuse(_folder):
        raise PermissionError("no")

    monkeypatch.setattr(module.os, "listdir", refuse)
    plan = build_plan(files, Rules(find="a", replace="b"))
    assert statuses(plan) == [EXISTS, SAME]


def test_rule_errors_raise(make):
    with pytest.raises(TemplateError):
        build_plan(make("a.txt"), Rules(template="{oops}"))


def test_counts_and_find(make, folder):
    files = make("a.txt", "b.txt") + [folder / "zz.txt"]
    plan = build_plan(files, Rules(find="a", replace="c"))
    assert plan.counts() == {"rename": 1, "same": 1, "problems": 1}
    assert plan.find(files[0]).target.name == "c.txt"
    assert plan.find(folder / "nothing") is None
    assert [item.source.name for item in plan.changes] == ["a.txt"]
    assert [item.source.name for item in plan.unchanged] == ["b.txt"]
    assert [item.source.name for item in plan.problems] == ["zz.txt"]


def test_item_to_dict(make):
    plan = build_plan(make("a.txt"), Rules(template="b"))
    assert plan.items[0].to_dict() == {
        "source": str(plan.items[0].source),
        "target": str(plan.items[0].target),
        "new_name": "b.txt",
        "status": "rename",
        "reason": "",
    }


def test_without_problems_keeps_the_good_ones(make):
    plan = build_plan(make("a.jpg", "b.jpg", "c.png"), Rules(template="photo"))
    skipping = plan.without_problems()
    assert skipping.skipping
    assert skipping.ready
    assert statuses(skipping) == [DUPLICATE, DUPLICATE, RENAME]
    assert skipping.summary() == "1 to rename, 2 problems skipped"


def test_without_problems_follows_the_chain(make):
    files = make("a.txt", "b.txt", "c.txt")
    moves = plan_moves([(files[0], files[1].with_name("x.txt")), (files[1], files[1].with_name("x.txt")), (files[2], files[0])])
    assert statuses(moves) == [DUPLICATE, DUPLICATE, RENAME]
    assert moves.items[2].status == RENAME
    skipping = moves.without_problems()
    assert statuses(skipping) == [DUPLICATE, DUPLICATE, EXISTS]
    assert skipping.items[2].reason == "Taken by 'a.txt', which keeps its name"
    assert not skipping.ready


def test_without_problems_with_nothing_left(make):
    plan = build_plan(make("a.txt"), Rules(template="?"))
    assert not plan.without_problems().ready


def test_without_problems_on_a_clean_plan(make):
    plan = build_plan(make("a.txt"), Rules(template="b"))
    assert plan.without_problems().items == plan.items


def test_plan_moves_missing_and_same(make, folder):
    (path,) = make("a.txt")
    plan = plan_moves([(folder / "gone.txt", folder / "back.txt"), (path, path)])
    assert statuses(plan) == [MISSING, SAME]


def test_plan_moves_checks_names(make):
    (path,) = make("a.txt")
    plan = plan_moves([(path, path.with_name("bad|name.txt"))])
    assert statuses(plan) == [INVALID]


def test_plan_moves_checks_the_disk(make):
    first, second = make("a.txt", "taken.txt")
    plan = plan_moves([(first, second)])
    assert statuses(plan) == [EXISTS]


def test_plan_moves_ignores_repeated_sources(make):
    (path,) = make("a.txt")
    plan = plan_moves([(path, path.with_name("b.txt")), (path, path.with_name("c.txt"))])
    assert targets(plan) == ["b.txt"]


def test_plan_moves_cycle_of_three(make):
    a, b, c = make("a", "b", "c")
    plan = plan_moves([(a, b), (b, c), (c, a)])
    assert plan.ready


def test_plan_is_not_ready_without_changes():
    assert not Plan().ready


def test_new_name_with_a_slash_is_shown_whole(make):
    plan = build_plan(make("a.txt"), Rules(template="trip 12/06"))
    item = plan.items[0]
    assert item.status == INVALID
    assert item.new_name == "trip 12/06.txt"
    assert item.to_dict()["new_name"] == "trip 12/06.txt"


def test_new_name_survives_skipping(make):
    plan = build_plan(make("a.txt", "b.txt"), Rules(template="x/{n}"))
    assert [item.new_name for item in plan.without_problems().items] == ["x/1.txt", "x/2.txt"]


def test_new_name_defaults_to_the_target_name(tmp_path):
    from namesmith.plan import Item

    assert Item(tmp_path / "a", tmp_path / "b", RENAME).new_name == "b"
