from __future__ import annotations

import re
import unicodedata

DOUBLE_SUFFIXES = (".tar.gz", ".tar.bz2", ".tar.xz", ".tar.zst", ".tar.lz", ".tar.lzma")
LONGEST_EXTENSION = 16
MAX_NAME_BYTES = 255
WINDOWS_FORBIDDEN = '<>:"|?*'
RESERVED_DEVICES = frozenset(
    ["CON", "PRN", "AUX", "NUL"]
    + [f"COM{digit}" for digit in range(1, 10)]
    + [f"LPT{digit}" for digit in range(1, 10)]
)

_DIGIT_RUN = re.compile(r"([0-9]+)")
_WORD = re.compile(r"[^\s_.\-]+")
_SLUG_GAP = re.compile(r"[^\w.]+|_+")
_DASHES = re.compile(r"-{2,}")


def split_name(name: str) -> tuple[str, str]:
    lowered = name.lower()
    for suffix in DOUBLE_SUFFIXES:
        if lowered.endswith(suffix) and len(name) > len(suffix):
            cut = len(name) - len(suffix)
            return name[:cut], name[cut:]
    dot = name.rfind(".")
    if dot <= 0 or dot == len(name) - 1:
        return name, ""
    extension = name[dot:]
    if len(extension) - 1 > LONGEST_EXTENSION or any(char.isspace() for char in extension):
        return name, ""
    return name[:dot], extension


def normalize_extension(text: str) -> str:
    cleaned = text.strip()
    if not cleaned:
        return ""
    if not cleaned.startswith("."):
        cleaned = "." + cleaned
    return cleaned


def extension_problem(extension: str) -> str | None:
    if not extension:
        return None
    if extension == ".":
        return "An extension needs at least one character after the dot"
    if any(char.isspace() for char in extension):
        return "An extension can't contain spaces"
    if extension.startswith(".."):
        return "An extension can't start with two dots"
    problem = name_problem("x" + extension)
    if problem:
        return problem.replace("Contains", "The extension contains", 1)
    return None


def name_problem(name: str) -> str | None:
    if not name:
        return "The new name is empty"
    if name in {".", ".."}:
        return f"'{name}' can't be used as a file name"
    for char in name:
        if char in "/\\":
            return f"Contains '{char}', which separates folders"
        if char in WINDOWS_FORBIDDEN:
            return f"Contains '{char}', which Windows does not allow in names"
        if ord(char) < 32 or ord(char) == 127:
            return "Contains a control character"
    if name[-1] in ". ":
        return "Ends with a dot or a space, which Windows drops"
    head = name.split(".", 1)[0].rstrip(" ").upper()
    if head in RESERVED_DEVICES:
        return f"'{head}' is a reserved device name on Windows"
    if len(name.encode("utf-8", "surrogateescape")) > MAX_NAME_BYTES:
        return f"Longer than {MAX_NAME_BYTES} bytes"
    return None


def name_key(name: str) -> str:
    return unicodedata.normalize("NFC", name).casefold()


def natural_key(text: str) -> tuple:
    parts = _DIGIT_RUN.split(text)
    return tuple(int(part) if index % 2 else part.casefold() for index, part in enumerate(parts))


def title_case(text: str) -> str:
    return _WORD.sub(lambda match: match.group(0)[:1].upper() + match.group(0)[1:].lower(), text)


def slugify(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    plain = "".join(char for char in decomposed if not unicodedata.combining(char))
    dashed = _SLUG_GAP.sub("-", plain.lower())
    return _DASHES.sub("-", dashed).strip("-.")
