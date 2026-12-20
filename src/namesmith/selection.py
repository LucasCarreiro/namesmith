from __future__ import annotations

import glob
import os
import stat
from pathlib import Path
from typing import Iterable

from . import names
from .errors import CollectError

_MAGIC = set("*?[")


def parse_extensions(values: Iterable[str]) -> frozenset[str]:
    wanted = set()
    for value in values:
        for piece in value.split(","):
            extension = names.normalize_extension(piece).lower()
            if extension:
                wanted.add(extension)
    return frozenset(wanted)


def collect(
    arguments: Iterable[str | os.PathLike[str]],
    *,
    recursive: bool = False,
    hidden: bool = False,
    only: Iterable[str] = (),
) -> list[Path]:
    wanted = parse_extensions(only)
    found: dict[str, None] = {}
    for argument in arguments:
        text = os.fspath(argument)
        for path in _expand(text, recursive=recursive, hidden=hidden):
            if wanted and names.split_name(os.path.basename(path))[1].lower() not in wanted:
                continue
            found.setdefault(os.path.abspath(path), None)
    return [Path(path) for path in found]


def folder_files(folder: str | os.PathLike[str], *, recursive: bool = False, hidden: bool = False) -> list[str]:
    files: list[str] = []
    folders: list[str] = []
    try:
        entries = sorted(os.listdir(folder), key=lambda name: (names.natural_key(name), name))
    except OSError as error:
        raise CollectError(f"Could not read the folder '{os.fspath(folder)}': {error.strerror or error}") from None
    for name in entries:
        if name.startswith(".") and not hidden:
            continue
        path = os.path.join(folder, name)
        try:
            mode = os.lstat(path).st_mode
        except OSError:
            continue
        if stat.S_ISDIR(mode):
            folders.append(path)
        elif stat.S_ISLNK(mode) and os.path.isdir(path):
            continue
        else:
            files.append(path)
    if recursive:
        for path in folders:
            files.extend(folder_files(path, recursive=True, hidden=hidden))
    return files


def _expand(text: str, *, recursive: bool, hidden: bool) -> list[str]:
    path = os.path.expanduser(text)
    if os.path.isdir(path):
        return folder_files(path, recursive=recursive, hidden=hidden)
    if os.path.lexists(path):
        return [path]
    if _MAGIC & set(text):
        matches = sorted(glob.glob(path, recursive=True), key=lambda name: (names.natural_key(name), name))
        files = [match for match in matches if not os.path.isdir(match)]
        if not files:
            raise CollectError(f"No files match '{text}'")
        return files
    raise CollectError(f"No such file or folder: '{text}'")
