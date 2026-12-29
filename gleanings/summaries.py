"""Summaries as files, one for each session that has one, beside its copy in the archive.

They are kept there because they cost money to make again, and the database can be deleted at any
time. Each says which text it was made from, so that one made before the session grew can be told.
"""

import hashlib
import json
import os
import sqlite3
from dataclasses import asdict, dataclass
from pathlib import Path

SUFFIX = ".summary.json"  # nothing else in the archive ends in this, as every copy ends in .zst

# What was said in a session itself. Its subagents, and what Claude Code added, are left out.
SAID = """
SELECT iif(role = 'assistant', 'CLAUDE', 'USER'), text FROM messages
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


def conversation(database: sqlite3.Connection, session: str) -> str:
    """The prompts and replies of a session, masked as they are in the database."""
    return "\n\n".join(f"{who}: {text}" for who, text in database.execute(SAID, [session]))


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


def store(archive: Path, project: str, summary: Summary) -> None:
    """Write a summary beside its session's copy, in place of any older one."""
    path = archive / project / f"{summary.session}{SUFFIX}"
    if path.parent.resolve() != archive / project:
        raise OSError("its folder in the archive is reached through a symlink")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    try:
        with temporary.open("w", encoding="utf-8") as file:
            json.dump(asdict(summary), file, indent=2)
            file.flush()
            os.fsync(file.fileno())
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def read(path: Path) -> Summary:
    """The summary in a file. Raises OSError, or ValueError if it isn't one."""
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
        lists = {name: tuple(map(str, found[name])) for name in ("decisions", "undone")}
        return Summary(**found | lists)
    except (KeyError, TypeError) as error:
        raise ValueError(f"not a summary: {error}") from error


def read_all(archive: Path) -> tuple[list[Summary], tuple[str, ...]]:
    """The latest summary of each session, and a line for each file that can't be read."""
    summaries, problems = [], []
    for path in sorted(archive.glob(f"*/*{SUFFIX}")):
        try:
            summaries.append(read(path))
        except (OSError, ValueError) as error:
            problems.append(f"summary not loaded: {path.relative_to(archive)}: {error}")
    # There are two when a session's project has changed since the first was made.
    latest = {one.session: one for one in sorted(summaries, key=lambda one: one.created)}
    return list(latest.values()), tuple(problems)
