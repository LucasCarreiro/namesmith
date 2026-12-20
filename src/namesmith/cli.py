from __future__ import annotations

import argparse
import json
import os
import signal
import sys
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Sequence

from rich import box
from rich.console import Console
from rich.progress import BarColumn, MofNCompleteColumn, Progress, TextColumn
from rich.table import Table
from rich.text import Text

from . import __version__
from .apply import CANCELLED, DONE, Outcome, apply_plan
from .selection import collect
from .errors import CollectError, JournalError, NamesmithError, RuleError
from .journal import Batch, Journal
from .plan import RENAME, SAME, Item, Plan, build_plan, plan_moves
from .rules import CASES, ORDERS, Rules

EXIT_OK = 0
EXIT_TROUBLE = 1
EXIT_USAGE = 2
EXIT_INTERRUPTED = 130
PROGRESS_FROM = 20

PATTERN_HELP = (
    "new name, without the extension; fields: {name} current name, {n} number "
    "({n:3} pads to 3 digits), {date} date modified ({date:%%Y%%m%%d} for another format), "
    "{parent} folder name; default: {name}"
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="namesmith",
        description=(
            "Rename a batch of files with a naming pattern. The new names are previewed and "
            "checked for clashes first, and every batch can be undone."
        ),
        epilog="Run 'namesmith COMMAND --help' to see the options of a command. Without a command the window opens.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = parser.add_subparsers(dest="command", metavar="COMMAND")

    preview = commands.add_parser(
        "preview",
        help="show the new names without renaming anything",
        description="Show the new names and any problems, without touching the files.",
    )
    _add_selection(preview, required=True)
    _add_rules(preview)
    _add_json(preview)

    apply = commands.add_parser(
        "apply",
        help="rename the files",
        description="Show the new names, ask, then rename the files as one batch that can be undone.",
    )
    _add_selection(apply, required=True)
    _add_rules(apply)
    _add_confirmation(apply)
    _add_json(apply)

    undo = commands.add_parser(
        "undo",
        help="put back the names from an earlier batch",
        description="Give the files of a batch their old names back.",
    )
    undo.add_argument(
        "batch",
        nargs="?",
        type=int,
        help="batch number from 'namesmith log' (default: the latest batch that was not undone)",
    )
    _add_confirmation(undo)
    _add_json(undo)

    log = commands.add_parser(
        "log",
        help="list earlier batches, or the files of one batch",
        description="List the batches in the undo journal, newest first.",
    )
    log.add_argument("batch", nargs="?", type=int, help="show the files of this batch")
    log.add_argument(
        "-n",
        "--limit",
        type=_positive,
        default=10,
        metavar="N",
        help="how many batches to list (default: 10)",
    )
    _add_json(log)

    gui = commands.add_parser(
        "gui",
        help="open the window (the default)",
        description="Open the window, optionally with some files already loaded.",
    )
    _add_selection(gui, required=False)
    return parser


def _add_selection(parser: argparse.ArgumentParser, *, required: bool) -> None:
    parser.add_argument(
        "paths",
        nargs="+" if required else "*",
        metavar="PATH",
        help="files, folders (their files are used) or wildcard patterns such as '*.jpg'",
    )
    group = parser.add_argument_group("choosing files")
    group.add_argument("-r", "--recursive", action="store_true", help="also take files from folders inside folders")
    group.add_argument("--hidden", action="store_true", help="include hidden files (names starting with a dot)")
    group.add_argument(
        "--only",
        action="append",
        default=[],
        metavar="EXT",
        help="only files with these extensions, comma separated, such as jpg,png (can be repeated)",
    )


def _add_rules(parser: argparse.ArgumentParser) -> None:
    group = parser.add_argument_group("naming rules")
    group.add_argument("-p", "--pattern", default="{name}", metavar="PATTERN", help=PATTERN_HELP)
    group.add_argument("--find", default="", metavar="TEXT", help="text to look for in the current name")
    group.add_argument("--replace", default="", metavar="TEXT", help="what to put in its place (default: nothing)")
    group.add_argument(
        "--regex",
        action="store_true",
        help="treat --find as a regular expression; --replace may use \\1 or \\g<name>",
    )
    group.add_argument("-i", "--ignore-case", action="store_true", help="--find ignores upper and lower case")
    group.add_argument("--case", choices=list(CASES), default="keep", help="change the letter case of the new name")
    extension = group.add_mutually_exclusive_group()
    extension.add_argument(
        "--ext",
        choices=["keep", "lower", "upper"],
        default="keep",
        help="what to do with the extension (default: keep)",
    )
    extension.add_argument(
        "--set-ext",
        metavar="EXT",
        default=None,
        help="give every file this extension; an empty value removes it",
    )
    group.add_argument("--start", type=int, default=1, metavar="N", help="first number for {n} (default: 1)")
    group.add_argument("--step", type=int, default=1, metavar="N", help="add this much for each file (default: 1)")
    group.add_argument(
        "--pad",
        type=_padding,
        default=None,
        metavar="DIGITS",
        help="zero-pad {n} to this many digits, 0 for none (default: auto, enough for the largest number)",
    )
    group.add_argument("--per-folder", action="store_true", help="start counting again in each folder")
    group.add_argument(
        "--sort",
        choices=list(ORDERS),
        default="added",
        help="order used for numbering (default: added, the order the files were given in)",
    )
    group.add_argument("--reverse", action="store_true", help="number in the opposite order")


def _add_confirmation(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("-y", "--yes", action="store_true", help="go ahead without asking")
    parser.add_argument(
        "--skip-problems",
        action="store_true",
        help="leave files with problems alone and rename the others",
    )


def _add_json(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--json", action="store_true", help="print the result as JSON")


def _positive(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"'{text}' is not a whole number") from None
    if value < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return value


def _padding(text: str) -> int | None:
    if text.strip().lower() == "auto":
        return None
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"'{text}' is not 'auto' or a whole number") from None
    if not 0 <= value <= 12:
        raise argparse.ArgumentTypeError("must be from 0 to 12")
    return value


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    out = Console(highlight=False)
    err = Console(stderr=True, highlight=False)
    command = args.command or "gui"
    try:
        if command == "preview":
            return _preview(args, out)
        if command == "apply":
            return _apply(args, out, err)
        if command == "undo":
            return _undo(args, out, err)
        if command == "log":
            return _log(args, out, err)
        return _gui(args, err)
    except (RuleError, CollectError) as error:
        err.print(Text(f"namesmith: error: {error}"))
        return EXIT_USAGE
    except NamesmithError as error:
        err.print(Text(f"namesmith: error: {error}"))
        return EXIT_TROUBLE


def run() -> None:
    sys.exit(main())


def rules_from(args: argparse.Namespace) -> Rules:
    extension = "set" if args.set_ext is not None else args.ext
    return Rules(
        template=args.pattern,
        find=args.find,
        replace=args.replace,
        regex=args.regex,
        match_case=not args.ignore_case,
        case=args.case,
        extension=extension,
        new_extension=args.set_ext or "",
        start=args.start,
        step=args.step,
        padding=args.pad,
        per_folder=args.per_folder,
        order=args.sort,
        reverse=args.reverse,
    )


def _plan_from(args: argparse.Namespace) -> Plan:
    rules = rules_from(args)
    files = collect(args.paths, recursive=args.recursive, hidden=args.hidden, only=args.only)
    if not files:
        raise CollectError("No files to rename (folders are searched without hidden files; see --hidden and -r)")
    return build_plan(files, rules)


def _preview(args: argparse.Namespace, out: Console) -> int:
    plan = _plan_from(args)
    if args.json:
        _print_json({"ready": plan.ready, "summary": plan.counts(), "items": [item.to_dict() for item in plan.items]})
        return EXIT_TROUBLE if plan.problems else EXIT_OK
    show_plan(out, plan)
    if plan.problems:
        out.print(
            Text(
                "Fix the problems, or use 'apply --skip-problems' to rename the other files.",
                style="yellow",
            )
        )
        return EXIT_TROUBLE
    return EXIT_OK


def _apply(args: argparse.Namespace, out: Console, err: Console) -> int:
    if args.json and not args.yes:
        raise RuleError("--json needs --yes, because there is no way to ask first")
    plan = _plan_from(args)
    if not args.json:
        show_plan(out, plan)
    if plan.problems and not args.skip_problems:
        if args.json:
            _print_json(_report(plan, None, None))
        else:
            out.print(Text("Nothing was renamed. Fix the problems, or add --skip-problems to rename the other files.", style="yellow"))
        return EXIT_TROUBLE
    if plan.problems:
        plan = plan.without_problems()
        if not args.json:
            out.print(Text(f"Leaving {_files(len(plan.problems))} with problems as they are.", style="yellow"))
    if not plan.changes:
        if args.json:
            _print_json(_report(plan, None, None))
        else:
            out.print("Nothing to rename.")
        return EXIT_OK if not plan.problems else EXIT_TROUBLE
    count = len(plan.changes)
    if not args.yes and not _ask(out, f"Rename {_files(count)}?", err):
        return EXIT_TROUBLE
    outcome = _run(out, plan)
    batch = None
    journal_trouble = ""
    if outcome.ok:
        try:
            batch = Journal().record(outcome.moves)
        except JournalError as error:
            journal_trouble = str(error)
    if args.json:
        _print_json(_report(plan, outcome, batch))
    else:
        _tell_outcome(out, err, outcome, done=f"Renamed {_files(count)}" + (f" (batch {batch.id})." if batch else "."))
        if batch:
            out.print(Text("To undo: namesmith undo", style="dim"))
    if journal_trouble:
        err.print(Text(f"Warning: the files were renamed, but the batch could not be saved for undo. {journal_trouble}", style="yellow"))
    return _exit_for(outcome)


def _undo(args: argparse.Namespace, out: Console, err: Console) -> int:
    if args.json and not args.yes:
        raise RuleError("--json needs --yes, because there is no way to ask first")
    journal = Journal()
    batch = journal.get(args.batch) if args.batch is not None else journal.last()
    _tell_notice(err, journal)
    if batch is None:
        err.print("Nothing to undo: the journal has no batches that can be undone.")
        return EXIT_TROUBLE
    if batch.undone:
        err.print(f"Batch {batch.id} was already undone.")
        return EXIT_TROUBLE
    plan = plan_moves(batch.reverse_pairs())
    if not args.json:
        out.print(Text(f"Undo batch {batch.id} from {_when(batch)}: {_files(batch.count)}", style="bold"))
        show_plan(out, plan, new_label="Old name", verb="to put back")
    if plan.problems and not args.skip_problems:
        if args.json:
            _print_json(_report(plan, None, batch))
        else:
            out.print(Text("Nothing was changed. Use --skip-problems to put back the other names.", style="yellow"))
        return EXIT_TROUBLE
    if plan.problems:
        plan = plan.without_problems()
        if not args.json:
            out.print(Text(f"Leaving {_files(len(plan.problems))} with problems as they are.", style="yellow"))
    if not plan.changes:
        if args.json:
            _print_json(_report(plan, None, batch))
        else:
            out.print("Nothing to put back.")
        return EXIT_TROUBLE
    count = len(plan.changes)
    if not args.yes and not _ask(out, f"Put back {count} old {'name' if count == 1 else 'names'}?", err):
        return EXIT_TROUBLE
    outcome = _run(out, plan)
    if outcome.ok:
        journal.settle_undo(batch.id, outcome.moves)
    if args.json:
        _print_json(_report(plan, outcome, batch))
    else:
        _tell_outcome(out, err, outcome, done=f"Put back {count} old {'name' if count == 1 else 'names'} from batch {batch.id}.")
    return _exit_for(outcome)


def _log(args: argparse.Namespace, out: Console, err: Console) -> int:
    journal = Journal()
    if args.batch is not None:
        batch = journal.get(args.batch)
        _tell_notice(err, journal)
        if args.json:
            _print_json(batch.to_dict())
            return EXIT_OK
        state = " (undone)" if batch.undone else ""
        out.print(Text(f"Batch {batch.id} from {_when(batch)}: {_files(batch.count)}{state}", style="bold"))
        out.print(_moves_table(batch, arrow=_arrow(out)))
        return EXIT_OK
    batches = journal.batches()
    _tell_notice(err, journal)
    recent = list(reversed(batches))[: args.limit]
    if args.json:
        _print_json([batch.to_dict() for batch in recent])
        return EXIT_OK
    if not recent:
        out.print("The journal is empty: nothing has been renamed yet.")
        return EXIT_OK
    table = Table(box=box.SIMPLE_HEAD, show_edge=False, pad_edge=False)
    table.add_column("Batch", justify="right")
    table.add_column("When")
    table.add_column("Files", justify="right")
    table.add_column("Folder", overflow="fold")
    table.add_column("State")
    for batch in recent:
        folders = batch.folders
        place = display_folder(folders[0]) if len(folders) == 1 else f"{len(folders)} folders"
        table.add_row(
            str(batch.id),
            _when(batch),
            str(batch.count),
            Text(place),
            Text("undone", style="dim") if batch.undone else Text(""),
        )
    out.print(table)
    return EXIT_OK


def _gui(args: argparse.Namespace, err: Console) -> int:
    paths = getattr(args, "paths", None) or []
    files = []
    if paths:
        files = collect(paths, recursive=args.recursive, hidden=args.hidden, only=args.only)
    try:
        from .gui.app import run_window
    except ImportError as error:
        err.print(Text(f"namesmith: error: the window needs PyQt6 ({error})"))
        return EXIT_TROUBLE
    return run_window(files)


def show_plan(console: Console, plan: Plan, *, new_label: str = "New name", verb: str = "to rename") -> None:
    folders = {item.source.parent for item in plan.items}
    several = len(folders) > 1
    if len(folders) == 1:
        console.print(Text(f"Folder: {display_folder(next(iter(folders)))}", style="dim"), soft_wrap=True)
    arrow = _arrow(console)
    table = Table(box=box.SIMPLE_HEAD, show_edge=False, pad_edge=False)
    table.add_column("#", justify="right", style="dim")
    if several:
        table.add_column("Folder", style="dim", overflow="fold")
    table.add_column("Current name", overflow="fold")
    table.add_column("", width=len(arrow))
    table.add_column(new_label, overflow="fold")
    noted = any(item.status != RENAME for item in plan.items)
    if noted:
        table.add_column("Note", overflow="fold")
    for row, item in enumerate(plan.items, 1):
        cells = [str(row)]
        if several:
            cells.append(Text(display_folder(item.source.parent)))
        cells.extend(_row(item, arrow)[: 4 if noted else 3])
        table.add_row(*cells)
    console.print(table)
    console.print(_summary(plan, verb))


def _row(item: Item, arrow: str) -> list[Text]:
    current = Text(item.source.name)
    if item.status == RENAME:
        return [current, Text(arrow), Text(item.new_name, style="green"), Text("")]
    if item.status == SAME:
        return [current, Text(""), Text(item.new_name, style="dim"), Text("unchanged", style="dim")]
    moved = item.target != item.source
    new = Text(item.new_name, style="red") if moved else Text("")
    return [current, Text(arrow if moved else ""), new, Text(item.reason, style="red")]


def _summary(plan: Plan, verb: str = "to rename") -> Text:
    counts = plan.counts()
    text = Text()
    text.append(f"{counts['rename']} {verb}", style="bold green" if counts["rename"] else "bold")
    if counts["same"]:
        text.append(f", {counts['same']} unchanged", style="dim")
    if counts["problems"]:
        word = "problem" if counts["problems"] == 1 else "problems"
        text.append(f", {counts['problems']} {word}", style="bold red")
    return text


def _moves_table(batch: Batch, *, arrow: str) -> Table:
    several = len({os.path.dirname(new) for _old, new in batch.moves}) > 1
    table = Table(box=box.SIMPLE_HEAD, show_edge=False, pad_edge=False)
    if several:
        table.add_column("Folder", style="dim", overflow="fold")
    table.add_column("Old name", overflow="fold")
    table.add_column("", width=len(arrow))
    table.add_column("New name", overflow="fold")
    for old, new in batch.moves:
        cells = [Text(display_folder(os.path.dirname(new)))] if several else []
        cells.extend([Text(os.path.basename(old)), Text(arrow), Text(os.path.basename(new))])
        table.add_row(*cells)
    return table


def _tell_outcome(out: Console, err: Console, outcome: Outcome, *, done: str) -> None:
    if outcome.status == DONE:
        out.print(Text(done, style="bold green"))
        return
    if outcome.status == CANCELLED:
        err.print(Text("Cancelled.", style="yellow"))
    else:
        err.print(Text(f"Renaming stopped: {outcome.error}", style="red"))
    if outcome.restored:
        err.print("Every file is back under its old name.")
        return
    err.print(Text("These files could not be given their old names back:", style="bold red"))
    for now, was in outcome.stranded:
        err.print(Text(f"  {now}  (was {was.name})"))


def _tell_notice(err: Console, journal: Journal) -> None:
    if journal.notice:
        err.print(Text(journal.notice, style="yellow"))


def _report(plan: Plan, outcome: Outcome | None, batch: Batch | None) -> dict[str, object]:
    return {
        "ready": plan.ready,
        "summary": plan.counts(),
        "items": [item.to_dict() for item in plan.items],
        "outcome": outcome.to_dict() if outcome else None,
        "batch": batch.id if batch else None,
    }


def _exit_for(outcome: Outcome) -> int:
    if outcome.status == CANCELLED:
        return EXIT_INTERRUPTED
    if outcome.status != DONE:
        return EXIT_TROUBLE
    return EXIT_OK


def _ask(out: Console, question: str, err: Console) -> bool:
    if not interactive():
        err.print("Add --yes to go ahead without being asked (the input is not a terminal).")
        return False
    try:
        answer = out.input(Text(f"{question} [y/N] "))
    except (EOFError, KeyboardInterrupt):
        out.print()
        answer = ""
    if answer.strip().lower() in {"y", "yes"}:
        return True
    out.print("Nothing was changed.")
    return False


def interactive() -> bool:
    try:
        return sys.stdin.isatty()
    except (AttributeError, ValueError):
        return False


@contextmanager
def _interrupts() -> Iterator[threading.Event]:
    stop = threading.Event()
    try:
        previous = signal.signal(signal.SIGINT, lambda _number, _frame: stop.set())
    except ValueError:
        previous = None
    try:
        yield stop
    finally:
        if previous is not None:
            signal.signal(signal.SIGINT, previous)


def _run(out: Console, plan: Plan) -> Outcome:
    with _interrupts() as stop:
        if not out.is_terminal or len(plan.changes) < PROGRESS_FROM:
            return apply_plan(plan, should_stop=stop.is_set)
        columns = (TextColumn("Renaming"), BarColumn(), MofNCompleteColumn())
        with Progress(*columns, console=out, transient=True) as progress:
            task = progress.add_task("rename", total=len(plan.changes) * 2)
            return apply_plan(
                plan,
                should_stop=stop.is_set,
                on_progress=lambda done, _total: progress.update(task, completed=done),
            )


def _print_json(data: object) -> None:
    sys.stdout.write(json.dumps(data, indent=2) + "\n")


def _files(count: int) -> str:
    return f"{count} file" if count == 1 else f"{count} files"


def _when(batch: Batch) -> str:
    moment = batch.moment
    return moment.strftime("%Y-%m-%d %H:%M") if moment else batch.when


def _arrow(console: Console) -> str:
    encoding = (console.encoding or "").lower().replace("-", "")
    return "→" if encoding.startswith("utf") else "->"


def display_folder(folder: str | os.PathLike[str]) -> str:
    text = os.fspath(folder)
    home = str(Path.home())
    if home and home != os.sep and (text == home or text.startswith(home + os.sep)):
        return "~" + text[len(home):]
    return text
