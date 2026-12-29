"""Listing the summaries that sessions already have, by project and in order of time."""

import re
import sqlite3
import textwrap
from collections import Counter
from datetime import date
from pathlib import Path, PurePosixPath
from typing import NamedTuple

from gleanings.outcome import shorten
from gleanings.search import names, one_line
from gleanings.selection import CHOSEN, parameters
from gleanings.summaries import (
    Summary,
    as_text,
    conversation,
    fingerprint,
    read_all,
    reasons,
)

SESSIONS = f"""
SELECT s.id, s.project, ifnull(s.directory, ''), s.ended, ifnull(s.title, '') FROM sessions s
WHERE {CHOSEN} ORDER BY s.ended, s.id
"""

DIRECTORIES = "SELECT DISTINCT project, ifnull(directory, '') FROM sessions"
EVERY = "SELECT id FROM sessions"


class Entry(NamedTuple):
    session: str
    ended: str
    title: str
    summary: Summary
    out_of_date: bool  # the session has gone on since


class Project(NamedTuple):
    name: str  # its folder, or Claude Code's name for that if the folder can't be told
    entries: tuple[Entry, ...]  # oldest first


class Listing(NamedTuple):
    projects: tuple[Project, ...]  # the one used last comes last
    missing: int  # sessions that could have a summary, and don't
    empty: int  # sessions where nothing was said
    strays: int  # summaries of sessions that the database lacks, if every session was asked for
    unread: tuple[str, ...]  # a line for each thing unread that could hold a summary asked for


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
    missing, empty = [], 0
    chosen = parameters(project, since, until)
    for id_, name, directory, ended, title in database.execute(SESSIONS, chosen).fetchall():
        text = conversation(database, id_)
        if id_ in summaries:
            summary = summaries[id_]
            key, _ = home_project(name, directory)
            out_of_date = summary.source != fingerprint(text)
            entries.setdefault(key, []).append(Entry(id_, ended, title, summary, out_of_date))
        elif text:
            missing.append(id_)
        else:
            empty += 1
    folders = find_folders(database)
    projects = [Project(folders.get(key, key), tuple(listed)) for key, listed in entries.items()]
    projects.sort(key=lambda one: one.entries[-1].ended)
    strays, unread = 0, reasons(set(missing), problems)
    if chosen == parameters():  # as there is no telling whether a stray matches anything narrower
        strays = len(summaries.keys() - {id_ for (id_,) in database.execute(EVERY)})
        unread = tuple(one.line for one in problems)
    return Listing(tuple(projects), len(missing), empty, strays, unread)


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


def describe_entry(entry: Entry, full: bool, width: int) -> str:
    name, *below = names(entry.title, entry.summary.headline)
    lines = (*below, entry.session, *body(entry, full))
    return "\n".join((f"{entry.ended[:10]}  {name}", *(indented(line, width) for line in lines)))


def counted(number: int, one: str, several: str) -> str:
    return f"{number} {one if number == 1 else several}"


def describe_project(project: Project, full: bool, width: int) -> str:
    first, last = (project.entries[at].ended[:10] for at in (0, -1))
    days = first if first == last else f"{first} to {last}"
    number = counted(len(project.entries), "summary", "summaries")
    heading = f"{one_line(shorten(project.name))}: {number}, {days}"
    return "\n\n".join(
        (heading, *(describe_entry(entry, full, width) for entry in project.entries))
    )


def totals(listing: Listing) -> str:
    """How many summaries there are, and how many sessions have none."""
    number = sum(len(project.entries) for project in listing.projects)
    parts = [f"{counted(number, 'summary', 'summaries')}."]
    if listing.missing:
        parts.append(
            f"{counted(listing.missing, 'matching session has', 'matching sessions have')} none."
        )
    if listing.empty:
        parts.append(
            f"{counted(listing.empty, 'matching session', 'matching sessions')} had nothing to summarise."
        )
    if number and not (listing.missing or listing.empty):
        parts.append("Every matching session has one.")
    if listing.strays:
        parts.append(
            f"{counted(listing.strays, 'more is', 'more are')} for sessions not in the database."
        )
    return " ".join(parts)


def describe_all(listing: Listing, full: bool, width: int) -> str:
    projects = (describe_project(project, full, width) for project in listing.projects)
    return "\n\n".join((*projects, totals(listing)))
