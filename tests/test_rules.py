from datetime import datetime

import pytest

from namesmith.errors import RuleError, TemplateError
from namesmith.rules import CASES, EXTENSIONS, ORDERS, Renamer, Rules

MOMENT = datetime(2025, 12, 31, 23, 59)


def rename(current, number=1, width=1, parent="pics", **rules):
    return Renamer(Rules(**rules)).new_name(current, number=number, width=width, modified=MOMENT, parent=parent)


def test_defaults_keep_the_name():
    assert rename("Holiday Photo.JPG") == "Holiday Photo.JPG"


def test_template_with_number_keeps_extension():
    assert rename("IMG_1.JPG", template="trip-{n}", number=3, width=2) == "trip-03.JPG"


def test_extension_lower_and_upper():
    assert rename("a.JpG", extension="lower") == "a.jpg"
    assert rename("a.JpG", extension="upper") == "a.JPG"


def test_extension_set_with_or_without_dot():
    assert rename("a.jpeg", extension="set", new_extension="jpg") == "a.jpg"
    assert rename("a.jpeg", extension="set", new_extension=".webp") == "a.webp"


def test_extension_set_empty_removes_it():
    assert rename("notes.txt", extension="set", new_extension="") == "notes"


def test_extension_rule_on_file_without_extension():
    assert rename("Makefile", extension="upper") == "Makefile"
    assert rename("Makefile", extension="set", new_extension="mk") == "Makefile.mk"


def test_double_extension_stays_together():
    assert rename("backup.tar.gz", template="{name}-old") == "backup-old.tar.gz"


def test_plain_find_and_replace():
    assert rename("IMG_0001.jpg", find="IMG_", replace="beach-") == "beach-0001.jpg"


def test_find_only_touches_the_stem():
    assert rename("jpg-list.jpg", find="jpg", replace="png") == "png-list.jpg"


def test_find_replaces_every_occurrence():
    assert rename("a_b_c.txt", find="_", replace=" ") == "a b c.txt"


def test_find_ignoring_case():
    assert rename("Draft DRAFT draft.md", find="draft", replace="final", match_case=False) == "final final final.md"


def test_find_matching_case_by_default():
    assert rename("Draft draft.md", find="draft", replace="final") == "Draft final.md"


def test_plain_replacement_is_not_a_regex_template():
    assert rename("a.txt", find="a", replace=r"\1\g<0>") == r"\1\g<0>.txt"


def test_plain_find_with_regex_characters():
    assert rename("cost (USD) [old].txt", find="(USD) [old]", replace="usd") == "cost usd.txt"


def test_regex_with_groups():
    assert rename("2024-05-17 party.jpg", find=r"(\d{4})-(\d\d)-(\d\d) (.*)", replace=r"\4 \3.\2.\1", regex=True) == "party 17.05.2024.jpg"


def test_regex_named_group():
    assert rename("track07.mp3", find=r"track(?P<no>\d+)", replace=r"song-\g<no>", regex=True) == "song-07.mp3"


def test_regex_ignoring_case():
    assert rename("IMG_12.jpg", find="^img_", replace="", regex=True, match_case=False) == "12.jpg"


def test_find_feeds_the_name_field():
    assert rename("IMG_5.jpg", find="IMG_", replace="", template="{parent}-{name}") == "pics-5.jpg"


@pytest.mark.parametrize(
    "case, expected",
    [
        ("keep", "My Trip_01.JPG"),
        ("lower", "my trip_01.JPG"),
        ("upper", "MY TRIP_01.JPG"),
        ("title", "My Trip_01.JPG"),
        ("slug", "my-trip-01.JPG"),
    ],
)
def test_cases_change_only_the_stem(case, expected):
    assert rename("My Trip_01.JPG", case=case) == expected


def test_case_applies_after_the_template():
    assert rename("x.png", template="{parent} {n}", parent="Beach Days", case="slug") == "beach-days-1.png"


def test_spaces_around_the_new_stem_are_trimmed():
    assert rename("photo.jpg", template="  {name}  ") == "photo.jpg"


def test_empty_result_gives_empty_name():
    assert rename("photo.jpg", find="photo", replace="") == ""
    assert rename("---.jpg", case="slug") == ""


def test_date_field():
    assert rename("a.jpg", template="{date:%Y}-{name}") == "2025-a.jpg"


def test_hidden_file_keeps_its_dot():
    assert rename(".env", case="upper") == ".ENV"


def test_bad_regex():
    with pytest.raises(RuleError, match="search pattern"):
        Renamer(Rules(find="([", regex=True))


def test_bad_group_reference_found_early():
    with pytest.raises(RuleError, match="replacement"):
        Renamer(Rules(find="(a)", replace=r"\2", regex=True))


def test_bad_named_group_found_early():
    with pytest.raises(RuleError, match="replacement"):
        Renamer(Rules(find="(?P<x>a)", replace=r"\g<y>", regex=True))


def test_global_flags_pattern_is_still_accepted():
    assert rename("ABC.txt", find="(?i)abc", replace="x", regex=True) == "x.txt"


def test_bad_replacement_with_global_flags_is_reported():
    with pytest.raises(RuleError, match="replacement"):
        Renamer(Rules(find="(?i)(a)", replace=r"\5", regex=True)).new_name(
            "a.txt", number=1, width=1, modified=None, parent="p"
        )


def test_template_errors_surface():
    with pytest.raises(TemplateError):
        Renamer(Rules(template="{nope}"))


def test_empty_find_does_nothing():
    assert rename("abc.txt", find="", replace="zzz") == "abc.txt"
    assert rename("abc.txt", find="", replace="zzz", regex=True) == "abc.txt"


@pytest.mark.parametrize(
    "changes, fragment",
    [
        ({"case": "shout"}, "not a valid case"),
        ({"extension": "drop"}, "not a valid extension"),
        ({"order": "random"}, "not a valid order"),
        ({"start": -1}, "'start' must be between"),
        ({"start": 1_000_000_001}, "'start' must be between"),
        ({"step": 0}, "'step' must be between"),
        ({"padding": 13}, "'padding' must be between"),
        ({"padding": -1}, "'padding' must be between"),
        ({"start": 1.5}, "whole number"),
        ({"step": True}, "whole number"),
        ({"template": 5}, "must be text"),
        ({"regex": "yes"}, "true or false"),
        ({"extension": "set", "new_extension": "j pg"}, "spaces"),
        ({"extension": "set", "new_extension": ".a/b"}, "'/'"),
    ],
)
def test_rule_validation(changes, fragment):
    with pytest.raises(RuleError, match=fragment):
        Rules(**changes)


def test_new_extension_is_ignored_unless_set():
    assert Rules(new_extension="a b").new_extension == "a b"


def test_round_trip_through_dict():
    rules = Rules(template="x-{n}", find="a", replace="b", regex=True, case="slug", padding=3, order="size", reverse=True)
    assert Rules.from_dict(rules.to_dict()) == rules


def test_from_dict_uses_defaults_for_missing_keys():
    assert Rules.from_dict({"template": "{n}"}) == Rules(template="{n}")


def test_from_dict_rejects_unknown_keys():
    with pytest.raises(RuleError, match="Unknown rule 'colour'"):
        Rules.from_dict({"colour": "blue"})


def test_from_dict_rejects_non_mappings():
    with pytest.raises(RuleError):
        Rules.from_dict(["template"])


def test_choice_tables_have_labels():
    assert set(CASES) == {"keep", "lower", "upper", "title", "slug"}
    assert set(EXTENSIONS) == {"keep", "lower", "upper", "set"}
    assert set(ORDERS) == {"added", "name", "modified", "size"}
