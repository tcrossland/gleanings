"""What a command did, and what it has to say about it."""

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import NamedTuple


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


class Style(NamedTuple):
    """How to pick out parts of the output, as codes that a terminal obeys. Empty ones do nothing.

    Codes go on last, once text has been through visible and been wrapped or cut. So nothing in a
    transcript can add its own, and they don't count towards a line's width.
    """

    project: str = ""  # the heading above a project's sessions
    heading: str = ""  # the line that names a session or a speaker
    match: str = ""  # a word that was searched for


PLAIN = Style()
# Bold and underlined, bold, and bold red: red can be read on a light background and on a dark one.
HIGHLIGHTED = Style(project="1;4", heading="1", match="1;31")


def style_for(terminal: bool, environment: Mapping[str, str]) -> Style:
    """The style for output that goes to a terminal, or elsewhere."""
    plain = environment.get("NO_COLOR") or environment.get("TERM") == "dumb"
    return HIGHLIGHTED if terminal and not plain else PLAIN


def styled(code: str, text: str) -> str:
    return f"\x1b[{code}m{text}\x1b[0m" if code and text else text


def dollars(amount: float) -> str:
    return f"${amount:.2f}" if amount >= 0.01 else "less than $0.01"


def in_units(size: int) -> str:
    """A number of bytes in a unit that suits it, counting in thousands as macOS does."""
    number, unit = float(size), "B"
    for larger in ("kB", "MB", "GB"):
        if round(number) < 1000:
            break
        number, unit = number / 1000, larger
    tenths = unit != "B" and number < 9.95  # from there on, it would be rounded to 10.0
    return f"{number:.{1 if tenths else 0}f} {unit}"


def shorten(folder: str) -> str:
    """A folder's path, with ~ for the home folder."""
    home = str(Path.home())
    inside = folder == home or folder.startswith(f"{home}/")
    return f"~{folder.removeprefix(home)}" if inside else folder
