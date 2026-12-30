"""One session in full: its details, its summary, what was said in it, and how to resume it."""

import os
import shlex
import sqlite3
from collections.abc import Sequence
from itertools import groupby
from pathlib import Path
from typing import NamedTuple

from gleanings.archive import copy_path
from gleanings.folders import own_folder
from gleanings.listing import as_size, find_size, indented
from gleanings.outcome import Style, dollars, shorten, styled, visible
from gleanings.search import names
from gleanings.summaries import (
    SAID,
    Summary,
    as_text,
    conversation,
    fingerprint,
    read_all,
    reasons,
)

DETAILS = """
SELECT project, ifnull(directory, ''), ifnull(branch, ''), ifnull(title, ''), started, ended, cost,
    ifnull(cost_incomplete, 0)
FROM sessions WHERE id = ?
"""
DIRECTORIES = "SELECT DISTINCT ifnull(directory, '') FROM sessions WHERE project = ?"
ANCESTORS = """
SELECT ancestor, ancestor IN (SELECT id FROM sessions) FROM ancestors WHERE session = ?
ORDER BY ancestor
"""


class Said(NamedTuple):
    who: str
    text: str
    time: str


class Record(NamedTuple):
    """What there is to show of a session."""

    id: str
    project: str
    directory: str  # the one it was last in
    branch: str
    title: str
    started: str
    ended: str
    cost: float | None  # None if it isn't known
    cost_incomplete: bool
    size: int | None  # as find_size gives it
    folder: str  # its project's, or empty if that can't be told
    # The sessions it was forked, resumed or otherwise made from, and whether the database has each.
    ancestors: tuple[tuple[str, bool], ...]
    summary: Summary | None
    out_of_date: bool  # the session has gone on since its summary
    said: tuple[Said, ...]
    unread: tuple[str, ...]  # a line for each thing unread that could hold its summary


def find_folder(database: sqlite3.Connection, project: str, directory: str) -> str:
    """The folder of a session's project, from the directory that the session was last in, or else
    from its other sessions', unless they point to several. Empty if it can't be told."""
    if folder := own_folder(project, directory):
        return folder
    others = {own_folder(project, other) for (other,) in database.execute(DIRECTORIES, [project])}
    found = others - {""}
    return found.pop() if len(found) == 1 else ""


def find_session(database: sqlite3.Connection, archive: Path, session: str) -> Record | None:
    """A session, or None if the database has none with that id."""
    row = database.execute(DETAILS, [session]).fetchone()
    if not row:
        return None
    summaries, problems = read_all(archive)
    summary = next((one for one in summaries if one.session == session), None)
    current = fingerprint(conversation(database, session))
    return Record(
        session,
        *row,
        size=find_size(archive, row[0], session),
        folder=find_folder(database, *row[:2]),
        ancestors=tuple(
            (name, bool(known)) for name, known in database.execute(ANCESTORS, [session])
        ),
        summary=summary,
        out_of_date=summary is not None and summary.source != current,
        said=tuple(Said(*row) for row in database.execute(SAID, [session])),
        unread=() if summary else reasons({session}, problems),
    )


def minute(time: str) -> str:
    return time[:16].replace("T", " ")


def quoted(text: str) -> str:
    """Text quoted for a shell, with escapes for anything that can't be printed as it is.

    Those work in bash and zsh, but not in every shell.
    """
    if visible(text) == text:
        return shlex.quote(text)
    escaped = (
        char
        if char.isprintable() and char not in "\\'"
        else "".join(f"\\{byte:03o}" for byte in os.fsencode(char))
        for char in text
    )
    return f"$'{''.join(escaped)}'"


def typed(path: Path) -> str:
    """A path as it can be typed in a shell, starting with ~ if it is in the home folder."""
    start, slash, rest = shorten(str(path)).partition("/")
    return f"~/{quoted(rest)}" if start == "~" and slash else quoted(str(path))


def has_gone(path: Path) -> bool:
    """Whether there is no such file. Raises OSError if that can't be told."""
    try:
        path.stat()
    except FileNotFoundError, NotADirectoryError:
        return True
    return False


def resume(record: Record, source: Path, archive: Path) -> str:
    """The command that resumes a session, or why there is none.

    It gives claude the transcript's path, which works from any folder. Given only an id, claude -p
    2.1.358 didn't find a session that belongs to another folder, and a session's folder may have gone.
    """
    name = Path(record.project) / f"{record.id}.jsonl"
    transcript, copy = source / name, copy_path(archive, name)
    if record.folder and Path(record.folder).is_dir():
        go, where = f"cd {typed(Path(record.folder))} && ", ""
    elif record.directory and Path(record.directory).is_dir():
        go = f"cd {typed(Path(record.directory))} && "
        where = " in the folder it was last in, as its project's wasn't found"
    else:
        go = ""
        where = ", run this in the folder where it should go on, as its own can't be opened"
    try:
        expired = has_gone(transcript)
        lost = expired and has_gone(copy)
    except OSError as error:
        return f"It isn't clear how to resume it: {shorten(error.filename)}: {error.strerror}"
    if not expired:
        return f"To resume it{where}:\n{go}claude --resume {typed(transcript)}"
    if not lost:
        restored = typed(Path.home() / name.name)
        return (
            f"Its transcript has gone. To restore it to your home folder and resume it{where}:\n"
            f"{go}zstd -d --long=27 {typed(copy)} -o {restored} && claude --resume {restored}"
        )
    return "It can't be resumed: neither its transcript nor a copy of it was found."


def describe_cost(record: Record) -> str:
    if record.cost is None:
        return "unknown"
    return f"{'at least ' if record.cost_incomplete else ''}{dollars(record.cost)}"


def details(record: Record) -> list[str]:
    _, *below = names(record.title, record.summary.headline if record.summary else "")
    return [
        *below,
        record.id,
        f"Directory: {shorten(record.directory) or 'unknown'}",
        *([f"Branch: {record.branch}"] if record.branch else []),
        f"From {minute(record.started)} to {minute(record.ended)} UTC",
        f"Size: {as_size(record.size, 'unknown')}",
        f"Cost: {describe_cost(record)}",
        *(
            f"Made from: {name}, which {'may have what came before' if known else 'is not in the database'}"
            for name, known in record.ancestors
        ),
    ]


def summarised(record: Record) -> list[str]:
    if not record.summary:
        return ["No summary."]
    stale = ["Out of date: the session has gone on since."] if record.out_of_date else []
    return [*as_text(record.summary).splitlines(), *stale]


def clean(text: str) -> str:
    """Text as visible has it, but with its lines and tabs kept."""
    return "\n".join("\t".join(map(visible, line.split("\t"))) for line in text.split("\n"))


def exchanges(said: Sequence[Said], style: Style) -> list[str]:
    """What was said, with a heading wherever the speaker changes. It isn't wrapped, so that code can
    be copied."""
    found = []
    for who, group in groupby(said, key=lambda one: one.who):
        turn = tuple(group)
        text = "\n\n".join(one.text.strip("\n") for one in turn)
        heading = styled(style.heading, clean(f"{minute(turn[0].time)}  {who}"))
        found.append(f"{heading}\n\n{clean(text)}")
    return found


def describe_session(record: Record, source: Path, archive: Path, width: int, style: Style) -> str:
    name, *_ = names(record.title, record.summary.headline if record.summary else "")
    heading = styled(style.heading, clean(f"{record.ended[:10]}  {name}"))
    parts = (
        "\n".join((heading, *(indented(one, width) for one in details(record)))),
        "\n".join(indented(line, width) for line in summarised(record)),
        *(exchanges(record.said, style) or ["Nothing was said in it."]),
        clean(resume(record, source, archive)),
    )
    return "\n\n".join(parts)
