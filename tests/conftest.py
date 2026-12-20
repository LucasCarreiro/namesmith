import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    home = tmp_path / "namesmith-home"
    monkeypatch.setenv("NAMESMITH_HOME", str(home))
    monkeypatch.setenv("COLUMNS", "160")
    return home


@pytest.fixture
def folder(tmp_path):
    place = tmp_path / "files"
    place.mkdir()
    return place


@pytest.fixture
def make(folder):
    def create(*names, where=None, content=None):
        base = Path(where) if where is not None else folder
        base.mkdir(parents=True, exist_ok=True)
        created = []
        for name in names:
            path = base / name
            path.write_text(content if content is not None else f"content of {name}", encoding="utf-8")
            created.append(path)
        return created

    return create


def names_in(path):
    return sorted(entry.name for entry in Path(path).iterdir())


@pytest.fixture(scope="session")
def qapp():
    from namesmith.gui.app import application

    return application()
