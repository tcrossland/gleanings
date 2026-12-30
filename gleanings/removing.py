"""Deleting sessions: finding what is named after it, and deleting that in an order that is safe.

This is the only part of gleanings that deletes anything in the archive, or in Claude Code's folders.
Everything it deletes is named after a session's id, and it follows no symlinks.
"""

import os
import re
import shutil
import sqlite3
import stat
from collections import Counter
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
from contextlib import closing
from datetime import date
from pathlib import Path
from typing import NamedTuple

from gleanings import database
from gleanings.archive import copy_path
from gleanings.copies import is_current
from gleanings.folders import as_name
from gleanings.ids import enough
from gleanings.listing import counted, find_folders, home_project
from gleanings.outcome import Outcome, in_units, shorten, visible
from gleanings.search import names
from gleanings.selection import CHOSEN, FITTING, FOLDER, is_whole, parameters, paths
from gleanings.transcripts import is_transcript

ID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
ID_LENGTH = 36
HISTORY = "file-history"  # has a folder for each session
PLANS = "plans"  # has files named with some words and then the id of a session
NAMED = 5  # related sessions
UNKNOWN = "not in the database"

MATCHING = f"SELECT s.id FROM sessions s WHERE {CHOSEN} ORDER BY s.ended, s.id"
ABOUT = f"""
SELECT s.ended, ifnull(s.title, ''), ifnull(m.headline, ''), s.project, ifnull(s.directory, ''),
    s.folder IS NULL AND {FOLDER} IS NOT NULL
FROM sessions s LEFT JOIN summaries m ON m.session = s.id WHERE s.id = ?
"""
# A fork's transcript repeats what it was made from, so either can hold text of the other.
RELATED = """
SELECT id FROM sessions WHERE id IN (
    SELECT session FROM ancestors WHERE ancestor = :id
    UNION SELECT ancestor FROM ancestors WHERE session = :id
) ORDER BY id
"""

HELD = """
SELECT (SELECT count(*) FROM messages WHERE session = :id)
    + (SELECT count(*) FROM calls WHERE session = :id),
    EXISTS (SELECT 1 FROM sessions WHERE id = :id)
"""


class Unsafe(Exception):
    """Something named after a session that isn't to be deleted, and why."""


class Named(NamedTuple):
    """The files and folders that are named after some sessions."""

    history: tuple[Path, ...]  # Claude Code's copies of files that sessions edited
    originals: tuple[Path, ...]  # in Claude Code's folder, with the transcripts last
    copies: tuple[Path, ...]  # in the archive, summaries included
    skipped: tuple[str, ...]  # a line for each folder that wasn't looked in


class Known(NamedTuple):
    """What the database says of a session."""

    day: str
    project: str  # its folder, or Claude Code's name for that if the folder can't be told
    names: tuple[str, ...]
    related: tuple[str, ...]  # the sessions it was made from, and those made from it
    directory: str  # the one it was last in
    assumed: bool  # its transcript doesn't name its project's folder, but others of the project do


class Group(NamedTuple):
    """Some sessions of a project."""

    project: str  # as in Known, or UNKNOWN
    sessions: tuple[str, ...]


def owner(name: str) -> str | None:
    """The id that a file or folder is named after, alone or before a full stop. None if none is.

    It can start with a full stop, as a copy that was cut off halfway does.
    """
    start = name.removeprefix(".").partition(".")[0]
    return start if ID.fullmatch(start) else None


def look_in(root: Path) -> tuple[list[Path], list[str]]:
    """What is named after a session in a folder or in one directly inside it, and a line for each
    of those that wasn't looked in. Raises OSError if one can't be read."""
    if not os.path.lexists(root):
        return [], []
    if root.is_symlink():
        return [], [f"symlink, not looked in: {root}"]
    found, skipped = [], []
    for path in sorted(root.iterdir()):
        if owner(path.name):
            found.append(path)
        elif path.is_symlink():
            if path.is_dir():
                skipped.append(f"symlink, not looked in: {path}")
        elif stat.S_ISDIR(path.lstat().st_mode):
            found += (one for one in sorted(path.iterdir()) if owner(one.name))
    return found, skipped


def look(source: Path, beside: Path, archive: Path) -> Named:
    """Everything that is named after a session, in all three places. File history is in the folder
    beside, which holds what else Claude Code keeps."""
    history, missed = look_in(beside / HISTORY)
    originals, unread = look_in(source)
    copies, unopened = look_in(archive)
    originals.sort(key=lambda path: path.suffix == ".jsonl")
    skipped = (*missed, *unread, *unopened)
    return Named(tuple(history), tuple(originals), tuple(copies), skipped)


def every(named: Named) -> tuple[Path, ...]:
    return (*named.history, *named.originals, *named.copies)


def sessions(named: Named) -> frozenset[str]:
    return frozenset(filter(None, (owner(path.name) for path in every(named))))


def only(named: Named, chosen: Collection[str]) -> Named:
    """What is named after the sessions chosen. Raises Unsafe if a symlink is."""

    def own(paths: Iterable[Path]) -> tuple[Path, ...]:
        return tuple(path for path in paths if owner(path.name) in chosen)

    found = Named(own(named.history), own(named.originals), own(named.copies), named.skipped)
    if links := [path for path in every(found) if path.is_symlink()]:
        raise Unsafe(f"{links[0]} is a symlink, so delete it yourself first")
    return found


def find_plans(beside: Path, chosen: Collection[str]) -> list[Path]:
    """The plans that are named after the sessions chosen. They are left where they are."""
    try:
        found = sorted((beside / PLANS).iterdir())
    except FileNotFoundError:
        return []
    return [path for path in found if path.name.partition(".")[0][-ID_LENGTH:] in chosen]


def files_below(path: Path) -> Iterator[Path]:
    """A file, or each file in a folder. Raises OSError if one can't be read."""

    def stop(error: OSError) -> None:
        raise error

    if not stat.S_ISDIR(path.lstat().st_mode):
        yield path
        return
    for folder, _, files in os.walk(path, onerror=stop):
        yield from (Path(folder) / name for name in files)


def sizes(path: Path) -> list[int]:
    """The size of a file, or of each file in a folder. Raises OSError if one can't be read."""
    return [file.lstat().st_size for file in files_below(path)]


def recall(path: Path, sessions: Iterable[str]) -> dict[str, Known | None]:
    """What the database says of some sessions, with None for any that it doesn't have."""

    def about(session: str) -> Known | None:
        if not (row := opened.execute(ABOUT, [session]).fetchone()):
            return None
        related = tuple(id_ for (id_,) in opened.execute(RELATED, {"id": session}))
        project, folder = home_project(*row[3:5])
        # The session's own folder comes first, as the name may stand for several.
        folder = folder or folders.get(project, project)
        return Known(row[0][:10], folder, names(*row[1:3]), related, row[4], bool(row[5]))

    with closing(database.open_to_read(path)) as opened:
        folders = find_folders(opened)
        return {session: about(session) for session in sessions}


def known_ids(path: Path) -> frozenset[str]:
    """The ids of the sessions that the database has, some of which may have no files."""
    with closing(database.open_to_read(path)) as opened:
        found = opened.execute("SELECT id FROM sessions")
        return frozenset(id_ for (id_,) in found if ID.fullmatch(id_))


def is_too_little(project: str) -> bool:
    """Whether part of a project's path has no letter or digit. Nothing, a space and "-" fit every
    session, and "." fits all that have one in their path, not those of the folder one is in."""
    return not any(map(str.isalnum, project))


def matching(path: Path, project: str, since: date, until: date) -> tuple[str, ...]:
    """The sessions that ls lists for part of a project's path and some days, in the same order."""
    with closing(database.open_to_read(path)) as opened:
        return tuple(id_ for (id_,) in opened.execute(MATCHING, parameters(project, since, until)))


def fitting(path: Path, project: str) -> dict[tuple[str, str], bool]:
    """Whether a path or part of one fits the folder of each session's project, for the sessions whose
    transcripts name it. They are given by id and Claude Code's name for the project. It fits by the
    same rule as for ls."""
    with closing(database.open_to_read(path)) as opened:
        found = opened.execute(FITTING, parameters(project))
        return {(session, name): bool(fits) for session, name, fits in found}


def in_folders(
    named: Named, project: str, roots: Collection[Path], known: Mapping[tuple[str, str], bool]
) -> frozenset[str]:
    """The sessions that have something in a folder of a project that fits a path or part of one. Each
    project has a folder in each of the roots. What is directly in a root belongs to none.

    They can be more than those that match. The database has one project for each session, and may
    lack the session.

    A session that isn't known to fit or not is told by the name of the project, which has "-" for
    "/". That can stand for several folders, so another session's says only that it may fit. Text such
    as "é" fits no name, as Claude Code's have "-" for that too, and it would fit them all.
    """
    parts = [as_name(path).lower() for path in paths(project)]
    fit = {name for (_, name), fits in known.items() if fits}

    def may_fit(name: str) -> bool:
        if name in fit:
            return True
        if is_too_little(parts[0]):
            return False
        if is_whole(project):
            return f"{name.lower()}-".startswith(tuple(f"{part}-" for part in parts))
        return parts[0] in name.lower()

    def fits(path: Path) -> bool:
        name = path.parent.name
        told = known.get((owner(path.name) or "", name))
        return may_fit(name) if told is None else told

    def belonging(paths: Iterable[Path]) -> tuple[Path, ...]:
        return tuple(path for path in paths if path.parent not in roots and fits(path))

    return sessions(Named((), belonging(named.originals), belonging(named.copies), ()))


def unharvested(named: Named, source: Path, archive: Path, path: Path) -> frozenset[str]:
    """The sessions with a transcript, a subagent's included, that harvest would copy, or with a copy
    that the database hasn't loaded. So it may not have the day that they ended.

    The transcripts come first, then the copies. As a harvest goes the same way, one that runs
    meanwhile can't hide a session from both. Read the days after this, for the same reason."""

    def is_waiting(transcript: Path) -> bool:
        found, name = transcript.lstat(), transcript.relative_to(source)
        return (
            stat.S_ISREG(found.st_mode)  # harvest copies nothing else
            and is_transcript(name)
            and not is_current(copy_path(archive, name), found)
        )

    late = [
        owner(original.name)
        for original in named.originals
        if any(map(is_waiting, files_below(original)))
    ]
    with closing(database.open_to_read(path)) as opened:
        unloaded, _ = database.find_new(archive, opened)
    names = (next(filter(None, map(owner, Path(copy.name).parts)), None) for copy in unloaded)
    return frozenset(filter(None, (*late, *names)))


def was_loaded(path: Path) -> bool:
    """Whether the database has anything that came from the archive."""
    with closing(database.open_to_read(path)) as opened:
        return bool(opened.execute("SELECT EXISTS (SELECT 1 FROM files)").fetchone()[0])


def still_held(path: Path, sessions: Iterable[str]) -> tuple[str, ...]:
    """A line for each of some deleted sessions that the database still has something of."""
    with closing(database.open_to_read(path)) as opened:
        held = [(one, *opened.execute(HELD, {"id": one}).fetchone()) for one in sessions]
    others = "the transcripts of other sessions, forked or resumed from it,"
    return tuple(
        f"{session} can still be found: {others} hold {number} of its messages and tool calls"
        if number
        # Such as when all that they repeat of it came from the session that it was made from.
        else f"{session} is still listed, with its title if it had one: {others} name it"
        for session, number, listed in held
        if number or listed
    )


def files_in(paths: Iterable[Path]) -> str:
    """How many files there are in some files and folders, and their size."""
    found = [size for path in paths for size in sizes(path)]
    return f"{len(found)} {'file' if len(found) == 1 else 'files'}, {in_units(sum(found))}"


def related_left(about: Known | None, going: Collection[str]) -> tuple[str, ...]:
    """The sessions that a session shares text with, but for those that are going too."""
    return tuple(one for one in about.related if one not in going) if about else ()


def describe_related(
    related: Sequence[str], who: str, unsettled: Collection[str] = ()
) -> tuple[str, ...]:
    """Where text that is shared stays, given the sessions that may yet be deleted too."""

    def line(where: str, those: Sequence[str]) -> str:
        more = f" and {len(those) - NAMED} more" if len(those) > NAMED else ""
        return f"Text {who} with these {where}: {', '.join(those[:NAMED])}{more}"

    sure = [one for one in related if one not in unsettled]
    unsure = [one for one in related if one in unsettled]
    return (
        *([line("stays in them", sure)] if sure else []),
        *([line("stays only if you keep them", unsure)] if unsure else []),
    )


def by_project(known: Mapping[str, Known | None]) -> tuple[Group, ...]:
    """Some sessions by project, with projects in the order in which the first of each comes. Those
    that the database lacks have a group of their own."""
    groups: dict[str, list[str]] = {}
    for session, about in known.items():
        groups.setdefault(about.project if about else UNKNOWN, []).append(session)
    return tuple(Group(project, tuple(those)) for project, those in groups.items())


def agreed(groups: Iterable[Group], ask: Callable[[str, Collection[str]], str]) -> tuple[str, ...]:
    """The sessions to delete, given a function that asks about one, knowing those chosen so far, and
    returns the answer: "y" for that one, "a" for it and the rest of its group, or "q" for none from
    there on. Any other answer keeps it."""
    chosen: tuple[str, ...] = ()
    for group in groups:
        for at, session in enumerate(group.sessions):
            answer = ask(session, chosen)
            if answer == "q":
                return chosen
            if answer == "a":
                chosen += group.sessions[at:]
                break
            if answer == "y":
                chosen += (session,)
    return chosen


def shared_by(
    group: Group, known: Mapping[str, Known | None], going: Collection[str]
) -> tuple[str, ...]:
    """The sessions that all of a project's share text with, if there are several and those are the
    same for each."""
    found = {related_left(known[session], going) for session in group.sessions}
    return found.pop() if len(group.sessions) > 1 and len(found) == 1 else ()


def describe_one(session: str, named: Named, about: Known | None, below: Sequence[str] = ()) -> str:
    """A session, and each folder that files of it would be deleted from."""
    heading = [f"{about.day}  {about.names[0]}", *about.names[1:], session] if about else [session]
    places: dict[Path, list[Path]] = {}
    for path in every(only(named, {session})):
        places.setdefault(path.parent, []).append(path)
    files = [
        f"{shorten(str(folder))}: {files_in(paths)}"
        for folder, paths in places.items()
        if any(map(sizes, paths))
    ]
    last = f"; last in {shorten(about.directory)}" if about and about.directory else ""
    assumed = [f"folder assumed, as its transcript doesn't name it{last}"]
    noted = assumed if about and about.assumed else []
    return "\n    ".join((*heading, *noted, *(files or ["only empty folders"]), *below))


def describe_group(group: Group, named: Named, below: Sequence[str]) -> str:
    """The heading above a project's sessions, and the lines below it."""
    number = counted(len(group.sessions), "session", "sessions")
    heading = f"{shorten(group.project)}: {number}, {files_in(every(only(named, group.sessions)))}"
    return "\n    ".join((heading, *below))


def describe_projects(named: Named, known: Mapping[str, Known | None]) -> str:
    """Each session that would be deleted, by project."""

    def described(group: Group) -> Iterator[str]:
        shared = shared_by(group, known, known)
        yield describe_group(group, named, describe_related(shared, "they share"))
        for session in group.sessions:
            about = known[session]
            related = () if shared else related_left(about, known)
            yield describe_one(session, named, about, describe_related(related, "it shares"))

    return printable(block for group in by_project(known) for block in described(group))


def questions(
    named: Named, known: Mapping[str, Known | None]
) -> Callable[[str, Collection[str]], str]:
    """A function that gives what to show before asking about a session, knowing those chosen so far.
    They are asked about by project. The first of a project's comes with the heading, which lists
    them all if there are several, for whoever answers for all at once.

    Everything that has to be read is read here, before any question."""
    groups, shown = by_project(known), enough(known)
    order = [session for group in groups for session in group.sessions]
    shared = {
        session: shared_by(group, known, ()) for group in groups for session in group.sessions
    }

    def brief(session: str) -> str:
        about = known[session]
        if not about:
            return session
        noted = ("(folder assumed)",) if about.assumed else ()
        return "  ".join((about.day, session[:shown], about.names[0], *noted))

    headings = {
        group.sessions[0]: describe_group(
            group, named, [brief(one) for one in group.sessions] if len(group.sessions) > 1 else []
        )
        for group in groups
    }
    # What sessions of a project share with others, for whoever answers for all of them at once.
    some = {
        group.sessions[0]: sorted(
            {
                one
                for session in group.sessions
                for one in related_left(known[session], group.sessions)
            }
        )
        for group in groups
        if len(group.sessions) > 1 and not shared[group.sessions[0]]
    }
    each = {session: describe_one(session, named, known[session]) for session in order}
    project = {session: group.sessions for group in groups for session in group.sessions}

    def kept(session: str, chosen: Collection[str]) -> list[str]:
        """Sessions of its project that were kept, and share text with any that come after it."""
        at = project[session].index(session)
        later = set(project[session][at + 1 :])
        return [
            one
            for one in project[session][:at]
            if one not in chosen and later.intersection(related_left(known[one], ()))
        ]

    def show(session: str, chosen: Collection[str]) -> str:
        def related(those: Iterable[str], who: str) -> tuple[str, ...]:
            left = [one for one in those if one not in chosen]
            return describe_related(left, who, order[order.index(session) :])

        above = (
            *related(shared[session], "they share"),
            *related(some.get(session, ()), "some of them share"),
        )
        beside = () if shared[session] else related(related_left(known[session], ()), "it shares")
        heading = headings.get(session)
        return printable(
            (
                *(["\n    ".join((heading, *above))] if heading else []),
                "\n    ".join(
                    (
                        each[session],
                        *beside,
                        *describe_related(kept(session, chosen), "some of the rest share"),
                    )
                ),
            )
        )

    return show


def describe_whole(
    named: Named, known: Mapping[str, Known | None], beside: Path, missing: Path | None
) -> str:
    """How much some sessions come to, and what deleting them would leave. Missing is where the
    archive would be, if there is none or it is empty."""
    stays = (
        *(f"a plan, in {shorten(str(path))}" for path in find_plans(beside, known)),
        f"prompts typed in a terminal, in {shorten(str(beside / 'history.jsonl'))}",
        "entries in the desktop app, for sessions run there: delete them there first",
        "anything else that Claude Code keeps, such as debug logs, task lists and pasted text",
        "whatever Anthropic keeps on its servers",
    )
    number = counted(len(known), "session", "sessions")
    projects = counted(len(by_project(known)), "project", "projects")
    unknown = sum(about is None for about in known.values())
    where = f", {unknown} of them {UNKNOWN}" if unknown < len(known) else f", {UNKNOWN}"
    total = f"{number}{where if unknown else f' in {projects}'}: {files_in(every(named))}"
    return printable(
        (
            f"{total}. What is deleted can't be brought back.",
            *([f"Nothing is archived in {shorten(str(missing))}."] if missing else []),
            "\n    ".join(("Not deleted:", *stays)),
        )
    )


def printable(blocks: Iterable[str]) -> str:
    """Blocks of lines, with a blank line between them, and nothing that a terminal would obey."""
    return "\n\n".join("\n".join(map(visible, block.split("\n"))) for block in blocks)


def delete(path: Path) -> None:
    try:
        folder = stat.S_ISDIR(path.lstat().st_mode)
    except FileNotFoundError:
        return  # it has gone since it was found
    if folder:
        shutil.rmtree(path)
    else:
        path.unlink()


def delete_all(paths: Iterable[Path]) -> str | None:
    """Delete some files and folders in order. Stop at the first that can't be, and say why."""
    for path in paths:
        try:
            delete(path)
        except OSError as error:
            return f"{error.filename or path}: {error.strerror}"
    return None


def remove(named: Named, chosen: Collection[str], archive: Path, path: Path) -> Outcome:
    """Delete what is named after the sessions chosen, and build the database again without them.

    The database goes first. If this is cut off, it can't then be left with their text in it,
    and the next harvest builds it again. The archive's copies go last, once Claude Code's files have
    all gone, as otherwise the next harvest would bring them back.
    """
    try:
        number = sum(len(sizes(one)) for one in every(named))
        database.discard(path)
    except OSError as error:
        why = f"nothing was deleted from either folder: {error.filename}: {error.strerror}"
        return Outcome(problems=(why,))
    problem = delete_all((*named.history, *named.originals)) or delete_all(named.copies)
    rebuilt = database.update(archive, path) if archive.exists() else Outcome()
    if problem:
        left = f"not everything was deleted: {problem}. Put that right and run this again."
        return Outcome(rebuilt.counts, (left, *rebuilt.problems))
    deleted = Outcome(
        Counter(
            {
                f"{'session' if len(chosen) == 1 else 'sessions'} deleted": len(chosen),
                f"{'file' if number == 1 else 'files'} deleted": number,
            }
        )
    )
    try:
        held = still_held(path, chosen) if archive.exists() else ()
    except database.Unusable, sqlite3.Error:
        held = ()  # it couldn't be built, which is a problem that rebuilt has already
    return deleted + Outcome(rebuilt.counts, rebuilt.problems, held)
