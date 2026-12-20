import os

import pytest

from namesmith.selection import collect, folder_files, parse_extensions
from namesmith.errors import CollectError


def names(paths):
    return [path.name for path in paths]


def test_files_are_taken_as_given(make):
    files = make("b.txt", "a.txt")
    assert collect(files) == files


def test_folder_gives_its_files_in_natural_order(make, folder):
    make("img10.jpg", "img9.jpg", "img1.jpg")
    assert names(collect([folder])) == ["img1.jpg", "img9.jpg", "img10.jpg"]


def test_folder_skips_hidden_files_and_subfolders(make, folder):
    make("visible.txt", ".hidden.txt")
    make("deep.txt", where=folder / "sub")
    assert names(collect([folder])) == ["visible.txt"]


def test_hidden_files_on_request(make, folder):
    make("visible.txt", ".hidden.txt")
    assert names(collect([folder], hidden=True)) == [".hidden.txt", "visible.txt"]


def test_recursive(make, folder):
    make("top.txt")
    make("deep.txt", where=folder / "sub")
    make("deeper.txt", where=folder / "sub" / "inner")
    make("secret.txt", where=folder / ".cache")
    assert names(collect([folder], recursive=True)) == ["top.txt", "deep.txt", "deeper.txt"]


def test_recursive_with_hidden_folders(make, folder):
    make("secret.txt", where=folder / ".cache")
    assert names(collect([folder], recursive=True, hidden=True)) == ["secret.txt"]


def test_explicit_hidden_file_is_kept(make):
    files = make(".env")
    assert collect(files) == files


def test_only_some_extensions(make, folder):
    make("a.JPG", "b.png", "c.txt", "d.tar.gz", "e")
    assert names(collect([folder], only=["jpg,png"])) == ["a.JPG", "b.png"]
    assert names(collect([folder], only=[".TXT", "tar.gz"])) == ["c.txt", "d.tar.gz"]


def test_only_applies_to_named_files_too(make):
    files = make("a.jpg", "b.txt")
    assert names(collect(files, only=["txt"])) == ["b.txt"]


def test_parse_extensions():
    assert parse_extensions(["jpg, .PNG", "", "tar.gz"]) == frozenset({".jpg", ".png", ".tar.gz"})


def test_duplicates_are_dropped(make, folder):
    (path,) = make("a.txt")
    assert collect([path, folder, str(path)]) == [path]


def test_wildcards_are_expanded(make, folder):
    make("a1.jpg", "a10.jpg", "a2.jpg", "b.png")
    assert names(collect([str(folder / "a*.jpg")])) == ["a1.jpg", "a2.jpg", "a10.jpg"]


def test_wildcard_without_matches(folder):
    with pytest.raises(CollectError, match="No files match"):
        collect([str(folder / "*.nope")])


def test_wildcard_that_only_finds_folders(folder):
    (folder / "sub").mkdir()
    with pytest.raises(CollectError, match="No files match"):
        collect([str(folder / "s*")])


def test_missing_path(folder):
    with pytest.raises(CollectError, match="No such file or folder"):
        collect([folder / "missing.txt"])


def test_relative_paths(make, folder, monkeypatch):
    make("a.txt")
    monkeypatch.chdir(folder)
    assert collect(["a.txt"]) == [folder / "a.txt"]
    assert collect(["."]) == [folder / "a.txt"]


def test_home_folder_shortcut(make, folder, monkeypatch):
    make("a.txt")
    monkeypatch.setenv("HOME", str(folder))
    assert collect(["~/a.txt"]) == [folder / "a.txt"]


@pytest.mark.skipif(not hasattr(os, "symlink"), reason="needs symbolic links")
def test_links_to_files_are_kept_and_links_to_folders_skipped(make, folder):
    (target,) = make("target.txt", where=folder.parent / "elsewhere")
    os.symlink(target, folder / "link.txt")
    os.symlink(target.parent, folder / "linked-folder")
    assert names(collect([folder])) == ["link.txt"]


def test_unreadable_folder(monkeypatch, folder):
    import namesmith.selection as module

    def refuse(_path):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(module.os, "listdir", refuse)
    with pytest.raises(CollectError, match="Could not read the folder"):
        folder_files(folder)


def test_file_that_vanishes_while_listing(make, folder, monkeypatch):
    make("a.txt", "b.txt")
    import namesmith.selection as module

    real = module.os.lstat

    def flaky(path):
        if str(path).endswith("a.txt"):
            raise FileNotFoundError(path)
        return real(path)

    monkeypatch.setattr(module.os, "lstat", flaky)
    assert [os.path.basename(path) for path in folder_files(folder)] == ["b.txt"]
