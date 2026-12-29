"""The command line.

harvest   copy new and changed transcripts, compressed, into an archive, and load their text
          into a database
check     compare every transcript with its copy, byte by byte
search    find sessions by the words in their prompts, replies and commands
"""

import argparse
import fcntl
import os
import sqlite3
import sys
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from datetime import date, datetime
from pathlib import Path

import gleanings
from gleanings import archive, database
from gleanings.outcome import Outcome, visible
from gleanings.search import Result, search

SOURCE = "~/.claude/projects"
HOME = "~/.local/share/gleanings"


class Refused(Exception):
    """A command that can't go ahead, and why."""


def within(inner: Path, outer: Path) -> bool:
    """Whether inner is outer or below it, however the two are spelt (case may not matter)."""
    return outer.exists() and any(
        path.exists() and path.samefile(outer) for path in (inner, *inner.parents)
    )


def check_apart(source: Path, home: Path) -> None:
    """Refuse to work where output could land among the transcripts, or be taken for one."""
    if not source.is_dir():
        raise Refused(f"no such folder: {source}")
    for output in (home, (home / "archive").resolve()):
        if within(output, source) or within(source, output):
            raise Refused(f"{output} and {source} must not be inside one another")


@contextmanager
def sole_use(home: Path) -> Iterator[None]:
    """Hold the lock that stops two harvests from running at once."""
    try:
        home.mkdir(parents=True, exist_ok=True)
        lock = (home / ".lock").open("w")
    except OSError as error:
        raise Refused(f"can't write to {home}: {error.strerror}") from error
    with lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise Refused("another harvest is running") from error
        yield


def harvest(source: Path, home: Path) -> Outcome:
    os.umask(0o077)  # everything created from here on is private to its owner
    copies = (home / "archive").resolve()
    with sole_use(home):
        copied = archive.harvest(source, copies, f"{datetime.now():%Y%m%dT%H%M%S}")
        return or_nothing_found(copied, source) + database.update(copies, home / "gleanings.db")


def check(source: Path, home: Path) -> Outcome:
    return or_nothing_found(archive.check(source, (home / "archive").resolve()), source)


def or_nothing_found(outcome: Outcome, source: Path) -> Outcome:
    """An empty folder is a problem: most likely the wrong one was given."""
    if outcome.counts.total() or outcome.problems:
        return outcome
    return Outcome(problems=(f"no files found in {source}",))


def report(outcome: Outcome) -> int:
    """Print an outcome, and return the exit code."""
    for line in outcome.problems + outcome.notes:
        print(visible(line), file=sys.stderr)
    counts = [f"{number} {what}" for what, number in outcome.counts.items() if number]
    print(", ".join(counts) or "nothing done")
    return 1 if outcome.problems else 0


def describe(result: Result) -> str:
    home = str(Path.home())
    place = (
        result.directory.replace(home, "~", 1)
        if result.directory.startswith(home)
        else result.directory
    )
    heading = f"{result.day}  {result.title or '(no title)'}"
    return "\n    ".join(line for line in (heading, place, result.extract, result.session) if line)


def run_harvest(options: argparse.Namespace) -> int:
    check_apart(options.source, options.home)
    return report(harvest(options.source, options.home))


def run_check(options: argparse.Namespace) -> int:
    check_apart(options.source, options.home)
    return report(check(options.source, options.home))


def run_search(options: argparse.Namespace) -> int:
    try:
        with closing(database.open_to_read(options.home / "gleanings.db")) as opened:
            results = search(opened, " ".join(options.words), options.project, options.since)
    except (database.Unusable, sqlite3.Error) as error:
        raise Refused(str(error)) from error
    print("\n\n".join(map(describe, results)) or "nothing found")
    return 0 if results else 1


def folder(text: str) -> Path:
    return Path(text).expanduser().resolve()


def parse(arguments: list[str] | None) -> tuple[argparse.ArgumentParser, argparse.Namespace]:
    parser = argparse.ArgumentParser(prog="gleanings", description=gleanings.__doc__)
    commands = parser.add_subparsers(required=True, metavar="command")

    def add(
        name: str, run: Callable[[argparse.Namespace], int], about: str
    ) -> argparse.ArgumentParser:
        command = commands.add_parser(name, help=about, description=about)
        command.set_defaults(run=run)
        command.add_argument("--home", type=folder, default=HOME, help=f"default: {HOME}")
        return command

    for name, run, about in (
        ("harvest", run_harvest, "copy new and changed transcripts, and load their text"),
        ("check", run_check, "compare every transcript with its copy"),
    ):
        add(name, run, about).add_argument(
            "--source", type=folder, default=SOURCE, help=f"default: {SOURCE}"
        )
    finder = add("search", run_search, "find sessions by the words in them")
    finder.add_argument("words", nargs="+", help="any of these; rarer words count for more")
    finder.add_argument("--project", default="", help="part of the project folder's path")
    finder.add_argument(
        "--since",
        type=date.fromisoformat,
        default=date.min,
        metavar="YYYY-MM-DD",
        help="leave out sessions that ended before this",
    )
    return parser, parser.parse_args(arguments)


def main(arguments: list[str] | None = None) -> int:
    parser, options = parse(arguments)
    try:
        return options.run(options)
    except Refused as error:
        parser.error(str(error))
