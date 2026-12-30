"""Sessions as JSON, for scripts: text as the database has it, with nothing styled or shortened. Only
the extract that search gives is cut and made printable, as it is without --json.

Python escapes control characters and everything outside ASCII, so a title can't send codes to a
terminal from here either.
"""

import json
import sqlite3
from collections.abc import Iterable, Sequence
from pathlib import Path

from gleanings.listing import Bare, Entry, Listing, find_folders, find_size, home_project
from gleanings.search import Result
from gleanings.summaries import Summary, relevant


def as_array(sessions: Iterable[dict[str, object]]) -> str:
    return json.dumps(list(sessions), indent=2)


def describe(
    one: Entry | Bare | Result, project: str, headline: str, size: int | None, late: bool | None
) -> dict[str, object]:
    """What both commands give of a session. None stands for what isn't known."""
    return {
        "id": one.session,
        "project": project,
        "directory": one.directory or None,
        "title": one.title or None,
        "headline": headline or None,
        "started": one.started or None,
        "ended": one.ended,
        "size": size,
        "out_of_date": late,
    }


def describe_summary(summary: Summary) -> dict[str, object]:
    return {
        "created": summary.created,
        "model": summary.model,
        "goal": summary.goal,
        "outcome": summary.outcome,
        "decisions": summary.decisions,
        "undone": summary.undone,
    }


def describe_listing(listing: Listing) -> str:
    """Every session listed, in the order in which they ended."""
    summarised = [
        describe(one, project.name, one.summary.headline, one.size, one.out_of_date)
        | {"summary": describe_summary(one.summary), "no_summary": None}
        for project in listing.projects
        for one in project.entries
    ]
    missing = (
        (one, "unreadable" if relevant({one.session}, listing.unread) else "missing")
        for one in listing.missing
    )
    others = [
        describe(one, one.project, "", one.size, None) | {"summary": None, "no_summary": why}
        for one, why in (*missing, *((one, "empty") for one in listing.empty))
    ]
    return as_array(sorted((*summarised, *others), key=lambda one: (one["ended"], one["id"])))


def describe_results(database: sqlite3.Connection, archive: Path, results: Sequence[Result]) -> str:
    """The sessions found, best match first."""
    folders = find_folders(database)

    def described(one: Result) -> dict[str, object]:
        project, _ = home_project(one.project, one.directory)
        size = find_size(archive, one.project, one.session)
        found = describe(one, folders.get(project, project), one.headline, size, one.out_of_date)
        return found | {"extract": "".join(part.text for part in one.extract)}

    return as_array(map(described, results))
