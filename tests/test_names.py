import pytest

from namesmith import names


@pytest.mark.parametrize(
    "name, expected",
    [
        ("photo.jpg", ("photo", ".jpg")),
        ("photo.JPG", ("photo", ".JPG")),
        ("archive.tar.gz", ("archive", ".tar.gz")),
        ("backup.TAR.XZ", ("backup", ".TAR.XZ")),
        ("data.tar", ("data", ".tar")),
        ("README", ("README", "")),
        (".bashrc", (".bashrc", "")),
        (".config.json", (".config", ".json")),
        ("ends-with-dot.", ("ends-with-dot.", "")),
        ("two.dots.txt", ("two.dots", ".txt")),
        ("Report v1.2 final", ("Report v1.2 final", "")),
        ("version 1.2", ("version 1", ".2")),
        ("weird.extensionthatiswaytoolong", ("weird.extensionthatiswaytoolong", "")),
        (".tar.gz", (".tar", ".gz")),
    ],
)
def test_split_name(name, expected):
    assert names.split_name(name) == expected


def test_split_name_keeps_everything():
    for name in ["a.b.c", "x.tar.bz2", "plain", ".hidden", "Résumé.PDF"]:
        stem, extension = names.split_name(name)
        assert stem + extension == name


@pytest.mark.parametrize(
    "text, expected",
    [("jpg", ".jpg"), (".png", ".png"), ("  .webp ", ".webp"), ("", ""), ("   ", ""), ("tar.gz", ".tar.gz")],
)
def test_normalize_extension(text, expected):
    assert names.normalize_extension(text) == expected


@pytest.mark.parametrize(
    "extension, fragment",
    [
        (".", "at least one character"),
        (".j pg", "spaces"),
        ("..jpg", "two dots"),
        (".jp/g", "The extension contains '/'"),
        (".jp?g", "The extension contains '?'"),
    ],
)
def test_extension_problem(extension, fragment):
    assert fragment in names.extension_problem(extension)


@pytest.mark.parametrize("extension", ["", ".jpg", ".tar.gz", ".JPEG"])
def test_extension_without_problem(extension):
    assert names.extension_problem(extension) is None


@pytest.mark.parametrize(
    "name, fragment",
    [
        ("", "empty"),
        (".", "can't be used"),
        ("..", "can't be used"),
        ("a/b.txt", "separates folders"),
        ("a\\b.txt", "separates folders"),
        ("what?.txt", "Windows does not allow"),
        ("a:b", "Windows does not allow"),
        ('say "hi"', "Windows does not allow"),
        ("tab\there", "control character"),
        ("bell\x7f", "control character"),
        ("trailing.", "Ends with a dot"),
        ("trailing ", "Ends with a dot or a space"),
        ("CON", "reserved device name"),
        ("con.txt", "reserved device name"),
        ("Lpt1.tar.gz", "reserved device name"),
        ("x" * 256, "Longer than 255 bytes"),
        ("é" * 128, "Longer than 255 bytes"),
    ],
)
def test_name_problem(name, fragment):
    assert fragment in names.name_problem(name)


@pytest.mark.parametrize("name", ["photo.jpg", "x" * 255, "CONSOLE.txt", "com10.txt", "Café menu.pdf", ".hidden"])
def test_good_names(name):
    assert names.name_problem(name) is None


def test_natural_key_orders_numbers_by_value():
    found = sorted(["img10.jpg", "img9.jpg", "IMG1.jpg", "img100.jpg", "img2.jpg"], key=names.natural_key)
    assert found == ["IMG1.jpg", "img2.jpg", "img9.jpg", "img10.jpg", "img100.jpg"]


def test_natural_key_handles_mixed_shapes():
    found = sorted(["2.txt", "a.txt", "10.txt", "a2", "a10", ""], key=names.natural_key)
    assert found == ["", "2.txt", "10.txt", "a2", "a10", "a.txt"]


def test_natural_key_ignores_unicode_digits():
    assert names.natural_key("x²") == ("x²",)


def test_name_key_folds_case_and_unicode_forms():
    composed = "Caf\u00e9"
    decomposed = "Cafe\u0301"
    assert names.name_key(composed) == names.name_key(decomposed) == names.name_key("CAFÉ")


@pytest.mark.parametrize(
    "text, expected",
    [
        ("hello world", "Hello World"),
        ("HELLO_WORLD", "Hello_World"),
        ("don't stop", "Don't Stop"),
        ("summer-trip.day one", "Summer-Trip.Day One"),
        ("mp3 file", "Mp3 File"),
    ],
)
def test_title_case(text, expected):
    assert names.title_case(text) == expected


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Café Menu (Final)", "cafe-menu-final"),
        ("  Hello   World!!  ", "hello-world"),
        ("snake_case_name", "snake-case-name"),
        ("Ünïcödé Straße", "unicode-straße"),
        ("v1.2 notes", "v1.2-notes"),
        ("---", ""),
        ("日本語 ファイル", "日本語-ファイル"),
    ],
)
def test_slugify(text, expected):
    assert names.slugify(text) == expected
