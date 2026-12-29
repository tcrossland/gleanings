"""Summaries as files, one for each session that has one, beside its copy in the archive.

They are kept there because they cost money to make again, and the database can be deleted at any
time. Each says which text it was made from, so that one made before the session grew can be told.
"""

import hashlib
import json
import os
import sqlite3
from collections.abc import Collection
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import NamedTuple

SUFFIX = ".summary.json"  # nothing else in the archive ends in this, as every copy ends in .zst

# What was said in a session itself. Its subagents, and what Claude Code added, are left out.
SAID = """
SELECT iif(role = 'assistant', 'CLAUDE', 'USER'), text, time FROM messages
WHERE session = ? AND agent IS NULL AND text IS NOT NULL AND ifnull(origin, 'human') = 'human'
ORDER BY time, id
"""


@dataclass(frozen=True)
class Summary:
    session: str
    created: str  # when, in UTC
    model: str
    source: str  # the fingerprint of the conversation it was made from
    goal: str
    outcome: str
    decisions: tuple[str, ...]
    undone: tuple[str, ...]
    headline: str = ""  # empty if the answer had none, or was written before they were asked for


class Unread(NamedTuple):
    """Something in the archive that couldn't be read when looking for summaries."""

    session: str | None  # None for a folder, as it could hold the summary of any session
    line: str  # what to say about it


def conversation(database: sqlite3.Connection, session: str) -> str:
    """The prompts and replies of a session, masked as they are in the database."""
    return "\n\n".join(f"{who}: {text}" for who, text, _ in database.execute(SAID, [session]))


def fingerprint(text: str) -> str:
    return hashlib.sha256(text.encode(errors="surrogatepass")).hexdigest()


def as_text(summary: Summary) -> str:
    def listed(heading: str, items: tuple[str, ...]) -> list[str]:
        return [f"{heading}:", *(f"- {item}" for item in items)] if items else [f"{heading}: none"]

    return "\n".join(
        (
            f"Goal: {summary.goal}",
            f"Outcome: {summary.outcome}",
            *listed("Decisions", summary.decisions),
            *listed("Left undone", summary.undone),
        )
    )


def place(archive: Path, project: str, session: str) -> Path:
    """The file for a session's summary, beside its copy. Raises OSError if it can't go there."""
    folder = archive / project
    if folder.resolve() != folder:
        raise OSError("its folder isn't inside the archive, or is reached through a symlink")
    folder.mkdir(parents=True, exist_ok=True)
    if not os.access(folder, os.R_OK | os.W_OK | os.X_OK):
        raise OSError("its folder in the archive can't be read and written")
    return folder / f"{session}{SUFFIX}"


def store(path: Path, summary: Summary) -> None:
    """Write a summary, in place of any older one."""
    temporary = path.with_name(f".{path.name}.tmp")
    try:
        with temporary.open("w", encoding="utf-8") as file:
            json.dump(asdict(summary), file, indent=2)
            file.flush()
            os.fsync(file.fileno())
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def text(value: object) -> str:
    """A text that the database can hold. Raises TypeError or ValueError if it isn't one."""
    if not isinstance(value, str):
        raise TypeError("part of it isn't text")
    value.encode()  # raises a ValueError if it isn't valid Unicode
    return value


def read(path: Path) -> Summary:
    """The summary in a file. Raises OSError, or ValueError if it isn't one."""
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
        lists = {name: found.pop(name) for name in ("decisions", "undone")}
        if not all(isinstance(items, list) for items in lists.values()):
            raise TypeError("a list is missing")
        return Summary(
            **{name: text(value) for name, value in found.items()},
            **{name: tuple(map(text, items)) for name, items in lists.items()},
        )
    except (AttributeError, KeyError, TypeError) as error:
        raise ValueError(f"not a summary: {error}") from error


def find(archive: Path) -> tuple[list[Path], tuple[Unread, ...]]:
    """The summaries' files, and what couldn't be looked in for them."""
    paths, problems = [], []

    def entries(folder: Path) -> list[Path]:
        try:
            return sorted(folder.iterdir())
        except NotADirectoryError:
            return []
        except OSError as error:
            name = folder.relative_to(archive.parent)
            problems.append(Unread(None, f"summaries not loaded: {name}: {error.strerror}"))
            return []

    for folder in entries(archive):
        paths += [path for path in entries(folder) if path.name.endswith(SUFFIX)]
    return paths, tuple(problems)


def read_all(archive: Path) -> tuple[list[Summary], tuple[Unread, ...]]:
    """The latest summary of each session, and what couldn't be read."""
    paths, unread = find(archive)
    summaries, problems = [], list(unread)
    for path in paths:
        try:
            summaries.append(read(path))
        except (OSError, ValueError) as error:
            line = f"summary not loaded: {path.relative_to(archive)}: {error}"
            problems.append(Unread(path.name.removesuffix(SUFFIX), line))
    # There are two when a session's project has changed since the first was made.
    latest = {one.session: one for one in sorted(summaries, key=lambda one: one.created)}
    return list(latest.values()), tuple(problems)


def relevant(sessions: Collection[str], unread: tuple[Unread, ...]) -> tuple[Unread, ...]:
    """The things unread that may be why some sessions seem to have no summary."""
    return tuple(
        one for one in unread if sessions and (one.session is None or one.session in sessions)
    )


def reasons(sessions: Collection[str], unread: tuple[Unread, ...]) -> tuple[str, ...]:
    """A line for each of those things."""
    return tuple(one.line for one in relevant(sessions, unread))
