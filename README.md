# namesmith

[![tests](https://github.com/LucasCarreiro/namesmith/actions/workflows/tests.yml/badge.svg)](https://github.com/LucasCarreiro/namesmith/actions/workflows/tests.yml)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![License](https://img.shields.io/badge/license-MIT-green)

Rename a whole folder of files in one go. You describe the new names with a short pattern such as `lisbon-{n}` or `{date}_{name}`, see every new name before anything happens, and get a clear warning when two files would end up with the same name or a name is already taken. When it looks right, one click (or one command) renames the batch, and any batch can be undone later.

namesmith has a desktop window built with [PyQt6](https://www.riverbankcomputing.com/software/pyqt/) and a command line built with [Rich](https://github.com/Textualize/rich). Both use the same engine, which renames in two steps through temporary names. That makes swaps and shifted numbering (`1 → 2`, `2 → 3`, …) safe, and if anything goes wrong halfway, or you cancel, every file gets its old name back.

<img src="docs/screenshot.png" alt="The namesmith window with nine photos: six will be renamed, one PDF stays the same and two files that would both become porto-1203.jpg are marked in red" width="720">

## Features

- **Naming patterns** with fields: `{name}` (current name), `{n}` (running number), `{date}` (date modified, any `strftime` format such as `{date:%Y%m%d}`) and `{parent}` (folder name)
- **Numbers that sort correctly:** zero padding is chosen automatically from the largest number (`01`–`10`, `001`–`120`), or set it yourself; pick the start, the step, and restart counting in each folder
- **Find and replace** on the current name, as plain text or as a regular expression with groups (`\1`, `\g<name>`), with or without matching case
- **Letter case:** lowercase, UPPERCASE, Title Case or `slug-style` (accents removed, spaces and punctuation turned into dashes)
- **Extensions handled on their own:** keep, lowercase, uppercase, replace or remove them; double extensions such as `.tar.gz` stay together
- **Numbering order:** as added, by name with numbers in natural order (`img9` before `img10`), by date modified or by size, optionally reversed
- **Live preview** of every new name, with unchanged files greyed out and problems in red, each with a reason:
  - two files would get the same name (letter case is ignored, so the result is the same on Windows, macOS and Linux)
  - the name is already taken by another file in the folder, or by a file in the batch that keeps its name
  - the name is not valid everywhere (`/`, `\`, `:`, `?`, `*`, `"`, `<`, `>`, `|`, control characters, a trailing dot or space, reserved names like `CON`, more than 255 bytes)
  - the file is gone or is a folder
- **Skip files with problems** and rename the rest, with the knock-on effects worked out for you
- **Safe renaming:** two steps through temporary names, a last check that nothing new appeared under a target name (nothing is ever overwritten), and an automatic roll back on errors or when you cancel
- **Undo** of any batch, also days later, from a journal of everything renamed; partly undone batches keep the files that could not be put back yet
- **Desktop window:** drag and drop files or folders, add files with type filters, remove rows with Delete, insert fields from a menu, renaming in a background thread with a progress bar and a Cancel button, and your last rules and folder remembered
- **Command line:** `preview`, `apply`, `undo` and `log`, with wildcards, recursion, extension filters, JSON output and Ctrl+C handled safely

## Installation

Requires Python 3.10 or newer.

```bash
git clone https://github.com/LucasCarreiro/namesmith.git
cd namesmith
python -m venv .venv
source .venv/bin/activate
pip install .
```

On Windows, activate the environment with `.venv\Scripts\activate`. You can also start it as a module: `python -m namesmith`.

PyQt6 brings its own copy of Qt. On a minimal Linux installation the window may also need a few system libraries, for example on Debian or Ubuntu: `sudo apt install libegl1 libgl1 libxkbcommon0 libfontconfig1`. The command line never loads Qt, so it also works on a server without a display.

## Usage

### The window

```bash
namesmith                          # open the window (same as: namesmith gui)
namesmith gui ~/Pictures/lisbon    # open it with the files of a folder already loaded
namesmith-window                   # the same window, without a terminal on Windows
```

1. Add files with **Add Files…**, **Add Folder…** or by dropping them on the window.
2. Fill in the rules on the right. The **New name** column updates as you type.
3. Fix anything shown in red, or tick **Skip files with problems**.
4. Press **Rename** (Ctrl+Enter). The list now shows the new names, so you can go on with another round of changes.
5. **Undo Last Batch** puts the names back.

| Key | Action |
| --- | --- |
| Ctrl+O | Add files |
| Delete or Backspace | Remove the selected rows from the list (the files are not touched) |
| Ctrl+Enter | Rename |
| Esc | Cancel a running batch |

### The command line

| Command | What it does |
| --- | --- |
| `namesmith preview PATH…` | Show the new names and any problems, without renaming |
| `namesmith apply PATH…` | Show the new names, ask, then rename |
| `namesmith undo [BATCH]` | Put back the names of the last batch, or of the given one |
| `namesmith log [BATCH]` | List earlier batches, or the files of one batch |
| `namesmith gui [PATH…]` | Open the window |
| `namesmith --version` | Print the installed version |

`PATH` can be files, folders (their files are used, without hidden ones) or wildcard patterns. Every command supports `--help`.

| Option | Meaning |
| --- | --- |
| `-p`, `--pattern PATTERN` | New name without the extension (default `{name}`) |
| `--find TEXT`, `--replace TEXT` | Replace text in the current name |
| `--regex` | `--find` is a regular expression; `--replace` may use `\1` or `\g<name>` |
| `-i`, `--ignore-case` | `--find` ignores upper and lower case |
| `--case keep\|lower\|upper\|title\|slug` | Letter case of the new name |
| `--ext keep\|lower\|upper` | What to do with the extension |
| `--set-ext EXT` | Give every file this extension; `--set-ext ""` removes it |
| `--start N`, `--step N` | First number and increment for `{n}` (default 1 and 1) |
| `--pad DIGITS` | Zero-pad `{n}` to this width, `0` for none (default `auto`) |
| `--per-folder` | Start counting again in each folder |
| `--sort added\|name\|modified\|size`, `--reverse` | Order used for numbering |
| `-r`, `--recursive` | Also take files from folders inside folders |
| `--hidden` | Include hidden files from folders |
| `--only jpg,png` | Only files with these extensions |
| `-y`, `--yes` | Do not ask before renaming (needed when the input is not a terminal) |
| `--skip-problems` | Rename the other files and leave the ones with problems alone |
| `--json` | Print the plan and the result as JSON (with `apply` and `undo`, needs `--yes`) |

Exit codes: `0` success, `1` problems found, renaming failed or nothing could be done, `2` wrong options or paths, `130` cancelled with Ctrl+C (every file keeps its old name).

### Examples

Preview first. Nothing is renamed, and with ten files the numbers get two digits:

```console
$ namesmith preview ~/Pictures/lisbon -p "lisbon-{n}" --ext lower
Folder: ~/Pictures/lisbon
 #   Current name       New name
─────────────────────────────────────
 1   IMG_0917.JPG   →   lisbon-01.jpg
 2   IMG_0918.JPG   →   lisbon-02.jpg
 3   IMG_0921.JPG   →   lisbon-03.jpg
 4   IMG_0924.JPG   →   lisbon-04.jpg
 5   IMG_0930.JPG   →   lisbon-05.jpg
 6   IMG_0931.JPG   →   lisbon-06.jpg
 7   IMG_0935.JPG   →   lisbon-07.jpg
 8   IMG_0942.JPG   →   lisbon-08.jpg
 9   IMG_0950.JPG   →   lisbon-09.jpg
10   IMG_0953.JPG   →   lisbon-10.jpg
10 to rename
```

A pattern that would give several files the same name is caught before anything happens:

```console
$ namesmith preview ~/Pictures/lisbon -p "{date}"
Folder: ~/Pictures/lisbon
 #   Current name       New name         Note
────────────────────────────────────────────────────────────────────────
 1   IMG_0917.JPG   →   2024-06-12.JPG   Same new name as 'IMG_0918.JPG'
 2   IMG_0918.JPG   →   2024-06-12.JPG   Same new name as 'IMG_0917.JPG'
 3   IMG_0921.JPG   →   2024-06-12.JPG   Same new name as 'IMG_0917.JPG'
 4   IMG_0924.JPG   →   2024-06-12.JPG   Same new name as 'IMG_0917.JPG'
 5   IMG_0930.JPG   →   2024-06-12.JPG   Same new name as 'IMG_0917.JPG'
 6   IMG_0931.JPG   →   2024-06-12.JPG   Same new name as 'IMG_0917.JPG'
 7   IMG_0935.JPG   →   2024-06-13.JPG   Same new name as 'IMG_0942.JPG'
 8   IMG_0942.JPG   →   2024-06-13.JPG   Same new name as 'IMG_0935.JPG'
 9   IMG_0950.JPG   →   2024-06-13.JPG   Same new name as 'IMG_0935.JPG'
10   IMG_0953.JPG   →   2024-06-13.JPG   Same new name as 'IMG_0935.JPG'
0 to rename, 10 problems
Fix the problems, or use 'apply --skip-problems' to rename the other files.
```

Adding the number fixes it. `apply` renames and records the batch:

```console
$ namesmith apply ~/Pictures/lisbon -p "{date}_lisbon_{n}" --ext lower --yes
Folder: ~/Pictures/lisbon
 #   Current name       New name
────────────────────────────────────────────────
 1   IMG_0917.JPG   →   2024-06-12_lisbon_01.jpg
 2   IMG_0918.JPG   →   2024-06-12_lisbon_02.jpg
 3   IMG_0921.JPG   →   2024-06-12_lisbon_03.jpg
 4   IMG_0924.JPG   →   2024-06-12_lisbon_04.jpg
 5   IMG_0930.JPG   →   2024-06-12_lisbon_05.jpg
 6   IMG_0931.JPG   →   2024-06-12_lisbon_06.jpg
 7   IMG_0935.JPG   →   2024-06-13_lisbon_07.jpg
 8   IMG_0942.JPG   →   2024-06-13_lisbon_08.jpg
 9   IMG_0950.JPG   →   2024-06-13_lisbon_09.jpg
10   IMG_0953.JPG   →   2024-06-13_lisbon_10.jpg
10 to rename
Renamed 10 files (batch 1).
To undo: namesmith undo
```

Reversing the numbering in place means every new name belongs to another file of the batch. The two-step renaming takes care of it:

```console
$ namesmith apply ~/Pictures/lisbon --sort name --reverse -p "{date}_lisbon_{n}" --yes
Folder: ~/Pictures/lisbon
 #   Current name                   New name
────────────────────────────────────────────────────────────
 1   2024-06-13_lisbon_10.jpg   →   2024-06-13_lisbon_01.jpg
 2   2024-06-13_lisbon_09.jpg   →   2024-06-13_lisbon_02.jpg
 3   2024-06-13_lisbon_08.jpg   →   2024-06-13_lisbon_03.jpg
 4   2024-06-13_lisbon_07.jpg   →   2024-06-13_lisbon_04.jpg
 5   2024-06-12_lisbon_06.jpg   →   2024-06-12_lisbon_05.jpg
 6   2024-06-12_lisbon_05.jpg   →   2024-06-12_lisbon_06.jpg
 7   2024-06-12_lisbon_04.jpg   →   2024-06-12_lisbon_07.jpg
 8   2024-06-12_lisbon_03.jpg   →   2024-06-12_lisbon_08.jpg
 9   2024-06-12_lisbon_02.jpg   →   2024-06-12_lisbon_09.jpg
10   2024-06-12_lisbon_01.jpg   →   2024-06-12_lisbon_10.jpg
10 to rename
Renamed 10 files (batch 2).
To undo: namesmith undo
```

Every batch is in the journal, and can be undone:

```console
$ namesmith log
Batch   When               Files   Folder              State
────────────────────────────────────────────────────────────
    2   2026-12-20 15:18      10   ~/Pictures/lisbon
    1   2026-12-20 15:18      10   ~/Pictures/lisbon

$ namesmith undo --yes
Undo batch 2 from 2026-12-20 15:18: 10 files
Folder: ~/Pictures/lisbon
 #   Current name                   Old name
────────────────────────────────────────────────────────────
 1   2024-06-13_lisbon_01.jpg   →   2024-06-13_lisbon_10.jpg
 2   2024-06-13_lisbon_02.jpg   →   2024-06-13_lisbon_09.jpg
 3   2024-06-13_lisbon_03.jpg   →   2024-06-13_lisbon_08.jpg
 4   2024-06-13_lisbon_04.jpg   →   2024-06-13_lisbon_07.jpg
 5   2024-06-12_lisbon_05.jpg   →   2024-06-12_lisbon_06.jpg
 6   2024-06-12_lisbon_06.jpg   →   2024-06-12_lisbon_05.jpg
 7   2024-06-12_lisbon_07.jpg   →   2024-06-12_lisbon_04.jpg
 8   2024-06-12_lisbon_08.jpg   →   2024-06-12_lisbon_03.jpg
 9   2024-06-12_lisbon_09.jpg   →   2024-06-12_lisbon_02.jpg
10   2024-06-12_lisbon_10.jpg   →   2024-06-12_lisbon_01.jpg
10 to put back
Put back 10 old names from batch 2.
```

`namesmith log 2` lists the old and new name of every file in batch 2.

A regular expression can move parts of the name around:

```console
$ namesmith preview ~/Pictures/lisbon --regex --find "(\d{4})-(\d\d)-(\d\d)_lisbon_(\d+)" --replace "Lisbon \4 (\3.\2.\1)"
Folder: ~/Pictures/lisbon
 #   Current name                   New name
──────────────────────────────────────────────────────────────
 1   2024-06-12_lisbon_01.jpg   →   Lisbon 01 (12.06.2024).jpg
 2   2024-06-12_lisbon_02.jpg   →   Lisbon 02 (12.06.2024).jpg
 3   2024-06-12_lisbon_03.jpg   →   Lisbon 03 (12.06.2024).jpg
 4   2024-06-12_lisbon_04.jpg   →   Lisbon 04 (12.06.2024).jpg
 5   2024-06-12_lisbon_05.jpg   →   Lisbon 05 (12.06.2024).jpg
 6   2024-06-12_lisbon_06.jpg   →   Lisbon 06 (12.06.2024).jpg
 7   2024-06-13_lisbon_07.jpg   →   Lisbon 07 (13.06.2024).jpg
 8   2024-06-13_lisbon_08.jpg   →   Lisbon 08 (13.06.2024).jpg
 9   2024-06-13_lisbon_09.jpg   →   Lisbon 09 (13.06.2024).jpg
10   2024-06-13_lisbon_10.jpg   →   Lisbon 10 (13.06.2024).jpg
10 to rename
```

Mistakes in a pattern are explained:

```console
$ namesmith preview ~/Pictures/lisbon -p "{nmae}-{n}"
namesmith: error: Unknown field {nmae} at position 1; did you mean {name}?

$ namesmith preview ~/Pictures/lisbon -p "trip {date:%d/%m}"
Folder: ~/Pictures/lisbon
 #   Current name                   New name         Note
──────────────────────────────────────────────────────────────────────────────────────────
 1   2024-06-12_lisbon_01.jpg   →   trip 12/06.jpg   Contains '/', which separates folders
 2   2024-06-12_lisbon_02.jpg   →   trip 12/06.jpg   Contains '/', which separates folders
 …
```

For scripts, `--json` prints the plan (and with `apply` or `undo`, the result):

```console
$ namesmith preview ~/Pictures/lisbon/2024-06-12_lisbon_01.jpg -p "{parent}-{n}" --case upper --set-ext jpeg --json
{
  "ready": true,
  "summary": {
    "rename": 1,
    "same": 0,
    "problems": 0
  },
  "items": [
    {
      "source": "/home/lucas/Pictures/lisbon/2024-06-12_lisbon_01.jpg",
      "target": "/home/lucas/Pictures/lisbon/LISBON-1.jpeg",
      "new_name": "LISBON-1.jpeg",
      "status": "rename",
      "reason": ""
    }
  ]
}
```

### Using it from Python

```python
from namesmith import Journal, Rules, apply_plan, build_plan, collect

files = collect(["photos"], only=["jpg"])
plan = build_plan(files, Rules(template="trip-{n}", extension="lower"))
for item in plan.items:
    print(item.source.name, "->", item.new_name, item.status, item.reason)
if plan.ready:
    outcome = apply_plan(plan)
    if outcome.ok:
        Journal().record(outcome.moves)
```

## How a batch is renamed

1. **Plan.** Every new name is worked out and checked against the other new names, the files that keep their names and everything else in the folder. Names are compared ignoring letter case and Unicode composition, so a batch that is fine on Linux is also fine on Windows and macOS.
2. **Park.** Each file is renamed to a hidden temporary name (`.namesmith-….part`) in its own folder.
3. **Place.** Each temporary file gets its new name, after a last check that no file with that name has appeared in the meantime.
4. **Record.** The old and new names are added to the journal, so the batch can be undone.

If a rename fails (no permission, a locked file, a name that appeared during the batch) or you cancel, the finished steps are reversed in the opposite order and every file is back under its old name. In the rare case that putting a name back fails too, namesmith lists where those files are now.

The journal and the window settings are stored in:

| System | Folder |
| --- | --- |
| Linux | `$XDG_DATA_HOME/namesmith`, usually `~/.local/share/namesmith` |
| macOS | `~/Library/Application Support/namesmith` |
| Windows | `%APPDATA%\namesmith` |

Set `NAMESMITH_HOME` to use another folder. The journal keeps the last 200 batches; a damaged journal file is kept aside under another name and a new one is started.

## Project structure

```
namesmith/
├── pyproject.toml
├── README.md
├── LICENSE
├── docs/screenshot.png
├── src/namesmith/
│   ├── __init__.py        public API and version
│   ├── __main__.py        python -m namesmith
│   ├── cli.py             command line (argparse + Rich)
│   ├── template.py        pattern parser and fields
│   ├── rules.py           naming rules: find/replace, case, extension, numbering
│   ├── names.py           extensions, name checks, natural sort, slugs
│   ├── plan.py            new names and clash detection
│   ├── apply.py           two-step renaming with roll back and cancel
│   ├── journal.py         batch history and undo bookkeeping
│   ├── selection.py       files, folders, wildcards and filters
│   ├── storage.py         data folder and safe JSON writes
│   ├── window_state.py    remembered window settings
│   ├── errors.py
│   └── gui/
│       ├── app.py         QApplication and entry points
│       ├── window.py      main window
│       ├── model.py       table model for the preview
│       └── worker.py      background renaming thread
└── tests/                 pytest suite (engine, command line and window)
```

## Running the tests

```bash
pip install -e ".[dev]"
pytest
```

The window tests run without a display through Qt's offscreen platform, which the test setup turns on. The suite includes randomized checks: random permutations of names (swaps and cycles) must land exactly where planned, and failures injected at a random step must always leave every file under its old name. GitHub Actions runs the tests on Python 3.10, 3.12 and 3.13.

## License

[MIT](LICENSE) © 2026 Lucas Carreiro
