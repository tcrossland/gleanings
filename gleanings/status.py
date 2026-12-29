"""How things stand: when the last harvest was, what it hasn't copied, and what has a summary."""

import os
from datetime import UTC, datetime
from pathlib import Path
from typing import NamedTuple

from gleanings.archive import Waiting
from gleanings.listing import Listing, counted

RECORD = "last-harvest"  # a file beside the archive, with the time in it


class Summarised(NamedTuple):
    """How many sessions have a summary, of those where anything was said."""

    have: int
    sessions: int
    out_of_date: int


def record_harvest(home: Path, now: datetime) -> None:
    """Note when a harvest went through every file."""
    new = home / f".{RECORD}.tmp"
    new.write_text(f"{now.astimezone(UTC).isoformat(timespec='seconds')}\n")
    os.replace(new, home / RECORD)


def last_harvest(home: Path) -> datetime | None:
    """When the last harvest was, or None if there is no telling."""
    try:
        return datetime.fromisoformat((home / RECORD).read_text().strip()).astimezone(UTC)
    except FileNotFoundError, ValueError, OverflowError:
        return None


def count_summaries(listing: Listing) -> Summarised:
    entries = [entry for project in listing.projects for entry in project.entries]
    out_of_date = sum(entry.out_of_date for entry in entries)
    return Summarised(len(entries), len(entries) + len(listing.missing), out_of_date)


def ago(then: datetime, now: datetime) -> str:
    """How long ago something was, in its largest unit. Empty if it is yet to come."""
    seconds = int((now - then).total_seconds())
    if seconds < 0:
        return ""
    for size, unit in ((86400, "day"), (3600, "hour"), (60, "minute")):
        if number := seconds // size:
            return f"{counted(number, unit, f'{unit}s')} ago"
    return "just now"


def describe_harvest(last: datetime | None, now: datetime, archived: bool) -> str:
    if last:
        return ", ".join(filter(None, (f"{last:%Y-%m-%d %H:%M} UTC", ago(last, now))))
    return "at a time that isn't known. The next one will record it." if archived else "none yet."


def describe_waiting(waiting: Waiting) -> str:
    """What isn't archived. It never says that anything is safe to delete: only sizes and times
    have been compared, and that is for check to say."""
    unchecked = len(waiting.problems)
    if not (waiting.files or unchecked):
        return "not known, as there are no transcripts there."
    left_out = f"{counted(unchecked, 'thing', 'things')} that couldn't be checked, named above"
    if waiting.oldest:
        counts = (
            counted(waiting.new, "new file", "new files") if waiting.new else "",
            counted(waiting.changed, "changed file", "changed files") if waiting.changed else "",
        )
        files = f"{' and '.join(filter(None, counts))}, the oldest from {waiting.oldest:%Y-%m-%d}"
        return f"{files}{f', and {left_out}' if unchecked else ''}. Run `gleanings harvest`."
    start = f"{left_out}. Otherwise, nothing" if unchecked else "nothing"
    return (
        f"{start} is new or changed, going by sizes and times. "
        "`gleanings check` compares every byte."
    )


def describe_summaries(summarised: Summarised | None) -> str:
    if not summarised:
        return "not known, without a database that can be read."
    if not summarised.sessions:
        return "there are no sessions to summarise yet."
    have = (
        f"{summarised.have} of {counted(summarised.sessions, 'session has', 'sessions have')} one"
    )
    stale = counted(summarised.out_of_date, "is", "are")
    return f"{have}{f', and {stale} out of date' if summarised.out_of_date else ''}."


def describe_status(harvested: str, waiting: Waiting, summarised: Summarised | None) -> str:
    return "\n".join(
        (
            f"Last harvest: {harvested}",
            f"Not archived: {describe_waiting(waiting)}",
            f"Summaries: {describe_summaries(summarised)}",
        )
    )
