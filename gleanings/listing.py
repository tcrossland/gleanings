"""Listing the summaries that sessions already have, by project and in order of time."""

import re
import sqlite3
import textwrap
import unicodedata
from collections import Counter
from datetime import date
from itertools import accumulate
from pathlib import Path, PurePosixPath
from typing import NamedTuple

from gleanings.archive import copy_path
from gleanings.copies import Damaged, original_size
from gleanings.ids import enough
from gleanings.outcome import Style, in_units, shorten, styled, visible
from gleanings.search import names, one_line
from gleanings.selection import CHOSEN, parameters
from gleanings.summaries import (
    Summary,
    Unread,
    as_text,
    conversation,
    fingerprint,
    read_all,
    relevant,
)

SESSIONS = f"""
SELECT s.id, s.project, ifnull(s.directory, ''), ifnull(s.started, ''), s.ended, ifnull(s.title, '')
FROM sessions s
WHERE {CHOSEN} ORDER BY s.ended, s.id
"""

DIRECTORIES = "SELECT DISTINCT project, ifnull(directory, '') FROM sessions"
EVERY = "SELECT id FROM sessions"
LABEL = 24  # characters, for a project in the short format


class Entry(NamedTuple):
    session: str
    ended: str
    title: str
    summary: Summary
    out_of_date: bool  # the session has gone on since
    size: int | None  # as find_size gives it
    started: str
    directory: str  # the one it was last in


class Project(NamedTuple):
    name: str  # its folder, or Claude Code's name for that if the folder can't be told
    entries: tuple[Entry, ...]  # oldest first


class Bare(NamedTuple):
    """A session without a summary."""

    session: str
    ended: str
    title: str
    project: str  # as in Project
    size: int | None  # as find_size gives it
    started: str
    directory: str  # as in Entry


class Line(NamedTuple):
    """What the short format has of a session."""

    ended: str
    session: str
    size: str
    project: str
    name: str


class Listing(NamedTuple):
    projects: tuple[Project, ...]  # the one used last comes last
    missing: tuple[Bare, ...]  # sessions that could have a summary, and don't
    empty: tuple[Bare, ...]  # sessions where nothing was said
    strays: int  # summaries of sessions that the database lacks, if every session was asked for
    unread: tuple[Unread, ...]  # what could hold a summary asked for
    enough: int  # how many characters of an id tell it from every other in the database


def as_name(folder: str) -> str:
    """The name that Claude Code gives to a project in this folder."""
    return re.sub("[^A-Za-z0-9]", "-", folder)


def own_folder(project: str, directory: str) -> str:
    """The folder of a project, looked for above the directory that a session was last in.

    The name alone doesn't give it, as "-" stands for several characters. Empty if it isn't there.
    """
    folders = map(str, (PurePosixPath(directory), *PurePosixPath(directory).parents))
    return next((folder for folder in folders if as_name(folder) == project), "")


def home_project(project: str, directory: str) -> tuple[str, str]:
    """The project that a session belongs to, by name and folder, with a worktree's taken for the
    project that it was made from. The folder is empty if it can't be told.
    """
    if folder := own_folder(project, directory):
        main = folder.partition("/.claude/worktrees/")[0]
        return as_name(main), main
    return project.partition("--claude-worktrees-")[0], ""


def find_folders(database: sqlite3.Connection) -> dict[str, str]:
    """The folder of each project, by name, where its sessions give it away.

    Claude Code has one name for folders such as my.zoo and my-zoo, and so takes them for one
    project. A name that turns out to stand for several is left out.
    """
    found = {home_project(*row) for row in database.execute(DIRECTORIES).fetchall()}
    known = [(name, folder) for name, folder in found if folder]
    times = Counter(name for name, _ in known)
    return {name: folder for name, folder in known if times[name] == 1}


def find_size(archive: Path, project: str, session: str) -> int | None:
    """The size of a session's own transcript, in bytes, without its subagents' or saved output.

    It comes from the copy's header, so it is that of the original, as last harvested. None if there
    is no such copy, as when only a subagent's was found, or if it can't be read.
    """
    try:
        return original_size(copy_path(archive, Path(project) / f"{session}.jsonl"))
    except OSError, ValueError, Damaged:  # a ValueError if no file could have that name
        return None


def list_summaries(
    database: sqlite3.Connection,
    archive: Path,
    project: str = "",
    since: date = date.min,
    until: date = date.max,
) -> Listing:
    """The summaries of the sessions that match, from the files, as the database may lack some."""
    found, problems = read_all(archive)
    summaries = {one.session: one for one in found}
    entries: dict[str, list[Entry]] = {}
    missing, empty = [], []
    folders = find_folders(database)
    chosen = parameters(project, since, until)
    rows = database.execute(SESSIONS, chosen).fetchall()
    for id_, name, directory, started, ended, title in rows:
        text = conversation(database, id_)
        key, _ = home_project(name, directory)
        size = find_size(archive, name, id_)
        if id_ in summaries:
            summary = summaries[id_]
            out_of_date = summary.source != fingerprint(text)
            entries.setdefault(key, []).append(
                Entry(id_, ended, title, summary, out_of_date, size, started, directory)
            )
        else:
            (missing if text else empty).append(
                Bare(id_, ended, title, folders.get(key, key), size, started, directory)
            )
    projects = [Project(folders.get(key, key), tuple(listed)) for key, listed in entries.items()]
    projects.sort(key=lambda one: one.entries[-1].ended)
    every = {id_ for (id_,) in database.execute(EVERY)}
    strays, unread = 0, relevant({one.session for one in missing}, problems)
    if chosen == parameters():  # as there is no telling whether a stray matches anything narrower
        strays = len(summaries.keys() - every)
        unread = problems
    return Listing(tuple(projects), tuple(missing), tuple(empty), strays, unread, enough(every))


def body(entry: Entry, full: bool) -> list[str]:
    summary = entry.summary
    lines = (
        as_text(summary).splitlines()
        if full
        else [
            f"Goal: {summary.goal}",
            f"Outcome: {summary.outcome}",
            f"Decisions: {len(summary.decisions)}, left undone: {len(summary.undone)}",
        ]
    )
    return [*lines, "Out of date: the session has gone on since."] if entry.out_of_date else lines


def indented(line: str, width: int) -> str:
    """A line of a session's entry, wrapped."""
    return textwrap.fill(
        one_line(line),
        width,
        initial_indent="    ",
        subsequent_indent="      ",
        break_long_words=False,  # names and paths stay whole, to be copied or searched for
        break_on_hyphens=False,
    )


def as_size(size: int | None, unknown: str) -> str:
    return unknown if size is None else in_units(size)


def describe_entry(entry: Entry, full: bool, width: int, style: Style) -> str:
    name, *below = names(entry.title, entry.summary.headline)
    size = f"Size: {as_size(entry.size, 'unknown')}"
    lines = (*below, entry.session, size, *body(entry, full))
    heading = styled(style.heading, f"{entry.ended[:10]}  {name}")
    return "\n".join((heading, *(indented(line, width) for line in lines)))


def counted(number: int, one: str, several: str) -> str:
    return f"{number} {one if number == 1 else several}"


def describe_project(project: Project, full: bool, width: int, style: Style) -> str:
    first, last = (project.entries[at].ended[:10] for at in (0, -1))
    days = first if first == last else f"{first} to {last}"
    number = counted(len(project.entries), "summary", "summaries")
    heading = f"{one_line(shorten(project.name))}: {number}, {days}"
    return "\n\n".join(
        (
            styled(style.project, heading),
            *(describe_entry(entry, full, width, style) for entry in project.entries),
        )
    )


def totals(listing: Listing) -> str:
    """How many summaries there are, and how many sessions have none."""
    number = sum(len(project.entries) for project in listing.projects)
    parts = [f"{counted(number, 'summary', 'summaries')}."]
    if listing.missing:
        parts.append(
            f"{counted(len(listing.missing), 'matching session has', 'matching sessions have')} none."
        )
    if listing.empty:
        parts.append(
            f"{counted(len(listing.empty), 'matching session', 'matching sessions')} had nothing to summarise."
        )
    if number and not (listing.missing or listing.empty):
        parts.append("Every matching session has one.")
    if listing.strays:
        parts.append(
            f"{counted(listing.strays, 'more is', 'more are')} for sessions not in the database."
        )
    return " ".join(parts)


def label(project: str) -> str:
    """The last part of a project's folder, or the end of that if it is long."""
    name = one_line(shorten(project)).rpartition("/")[2] or "/"
    return name if len(name) <= LABEL else f"…{name[1 - LABEL :]}"


def columns(text: str) -> int:
    """How many columns some text takes up. Characters such as Japanese ones take two, and an accent
    that is added to the character before it takes none."""
    return sum(
        0
        if unicodedata.combining(char)
        else 2
        if unicodedata.east_asian_width(char) in ("W", "F")
        else 1
        for char in text
    )


def cut(line: str, width: int) -> str:
    if columns(line) <= width:
        return line
    ends = accumulate(map(columns, line))
    kept = "".join(char for char, end in zip(line, ends, strict=True) if end < width)
    return f"{kept.rstrip()}…"


def describe_briefly(listing: Listing, width: int | None) -> str:
    """A line for each session, with a summary or without, in the order in which they ended.

    Lines are cut to the width, if there is one.
    """
    summarised = (
        Line(
            one.ended,
            one.session,
            as_size(one.size, "?"),
            label(project.name),
            f"{'(out of date) ' if one.out_of_date else ''}{names(one.title, one.summary.headline)[0]}",
        )
        for project in listing.projects
        for one in project.entries
    )
    others = (
        Line(
            one.ended,
            one.session,
            as_size(one.size, "?"),
            label(one.project),
            f"(no summary) {names(one.title, '')[0]}",
        )
        for one in (*listing.missing, *listing.empty)
    )
    lines = sorted((*summarised, *others))
    widest = max((columns(line.project) for line in lines), default=0)
    longest = max((len(line.size) for line in lines), default=0)
    printed = [
        f"{line.ended[:10]}  {visible(line.session[: listing.enough])}  "
        f"{line.size:>{longest}}  {line.project}{' ' * (widest - columns(line.project))}  {line.name}"
        for line in lines
    ]
    fitted = "\n".join(cut(line, width) if width else line for line in printed)
    return "\n\n".join(filter(None, (fitted, totals(listing))))


def describe_all(listing: Listing, full: bool, width: int, style: Style) -> str:
    projects = (describe_project(project, full, width, style) for project in listing.projects)
    return "\n\n".join((*projects, totals(listing)))
