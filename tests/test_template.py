from datetime import datetime

import pytest

from namesmith.errors import TemplateError
from namesmith.template import FIELDS, Field, Template, Text, Values, field_list

MOMENT = datetime(2026, 7, 4, 9, 30, 15)


def values(**changes):
    base = {"name": "IMG_0042", "number": 7, "width": 1, "modified": MOMENT, "parent": "Holiday"}
    base.update(changes)
    return Values(**base)


def render(source, **changes):
    return Template(source).render(values(**changes))


def test_plain_text_is_kept():
    assert render("summer") == "summer"


def test_every_field():
    assert render("{parent}-{name}-{n}-{date}") == "Holiday-IMG_0042-7-2026-07-04"


def test_number_uses_the_width_given_by_the_plan():
    assert render("{n}", width=3) == "007"


def test_number_with_its_own_width():
    assert render("{n:4}", width=2) == "0007"


def test_number_wider_than_the_width():
    assert render("{n:2}", number=12345) == "12345"


def test_number_width_zero_means_plain():
    assert render("{n}", width=0) == "7"


def test_number_width_option_keeps_leading_zeros_out_of_the_option():
    template = Template("{n:03}")
    assert template.parts == (Field("n", "3", 0),)


def test_date_with_custom_format():
    assert render("{date:%Y%m%d_%H%M%S}") == "20260704_093015"


def test_date_of_missing_file_is_empty():
    assert render("x{date}y", modified=None) == "xy"


def test_doubled_braces_are_literal():
    assert render("{{{n}}}") == "{7}"
    assert render("a}}b{{c") == "a}b{c"


def test_field_can_repeat():
    assert render("{n}-{n:3}-{name}{name}") == "7-007-IMG_0042IMG_0042"


def test_parts():
    template = Template("trip-{n}.{date:%d}")
    assert template.parts == (Text("trip-"), Field("n", None, 5), Text("."), Field("date", "%d", 9))


def test_uses():
    template = Template("trip-{n}")
    assert template.uses("n")
    assert not template.uses("name")


def test_repr():
    assert repr(Template("{name}")) == "Template('{name}')"


def test_field_list_mentions_every_field():
    assert field_list() == ", ".join("{" + name + "}" for name in FIELDS)


@pytest.mark.parametrize("source", ["", "   "])
def test_empty_pattern(source):
    with pytest.raises(TemplateError, match="empty"):
        Template(source)


@pytest.mark.parametrize(
    "source, fragment, position",
    [
        ("trip-{n", "position 6 is never closed", 5),
        ("{name{n}", "position 1 is never closed", 0),
        ("a}b", "position 2 has no opening brace", 1),
        ("{}", "Empty field at position 1", 0),
        ("x{:3}", "Empty field at position 2", 1),
        ("{nmae}", "did you mean {name}?", 0),
        ("{Name}", "did you mean {name}?", 0),
        ("{counter}", "use one of {name}, {n}, {date}, {parent}", 0),
        ("{n:x}", "whole number from 1 to 12", 0),
        ("{n:0}", "whole number from 1 to 12", 0),
        ("{n:13}", "whole number from 1 to 12", 0),
        ("{n:-2}", "whole number from 1 to 12", 0),
        ("{n:٣}", "whole number from 1 to 12", 0),
        ("{date:}", "needs a format", 0),
        ("{name:upper}", "{name} takes no options", 0),
        ("{parent:2}", "{parent} takes no options", 0),
    ],
)
def test_errors(source, fragment, position):
    with pytest.raises(TemplateError) as caught:
        Template(source)
    assert fragment in str(caught.value)
    assert caught.value.position == position


def test_date_format_that_strftime_rejects(monkeypatch):
    import namesmith.template as module

    class Picky:
        def strftime(self, format):
            raise ValueError("Invalid format string")

    monkeypatch.setattr(module, "_SAMPLE_MOMENT", Picky())
    with pytest.raises(TemplateError, match="not valid"):
        Template("{date:%Q}")


def test_template_error_is_a_rule_error():
    from namesmith.errors import RuleError

    assert issubclass(TemplateError, RuleError)
