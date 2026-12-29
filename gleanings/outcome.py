"""What a command did, and what it has to say about it."""

from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class Outcome:
    counts: Counter[str] = field(default_factory=Counter)  # how many files had each result
    problems: tuple[str, ...] = ()  # each needs attention, and makes the command fail
    notes: tuple[str, ...] = ()  # worth saying, but nothing has gone wrong

    def __add__(self, other: Outcome) -> Outcome:
        return Outcome(
            self.counts + other.counts,
            self.problems + other.problems,
            self.notes + other.notes,
        )


def visible(text: str) -> str:
    """Text without the control characters that a terminal would obey."""
    return "".join(c if c.isprintable() else " " for c in text)


def dollars(amount: float) -> str:
    return f"${amount:.2f}" if amount >= 0.01 else "less than $0.01"


def shorten(folder: str) -> str:
    """A folder's path, with ~ for the home folder."""
    home = str(Path.home())
    inside = folder == home or folder.startswith(f"{home}/")
    return f"~{folder.removeprefix(home)}" if inside else folder
