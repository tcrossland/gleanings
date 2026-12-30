"""Choosing sessions by project and date, the same way in every command that does."""

import os
import re
from datetime import date, timedelta

# A session that was never in its project's folder has the one that the project's others were in, if
# they all agree. Claude Code can give two folders one name, and so take them for one project.
FOLDER = """
ifnull(s.folder, (SELECT max(o.folder) FROM sessions o WHERE o.project = s.project
    HAVING count(DISTINCT o.folder) = 1))
"""


def fits(places: str) -> str:
    """A condition that some places have the project in the parameters below, by either of its paths."""
    return f"""(instr(lower({places}), lower(:project))
    OR :real <> :project AND instr(lower({places}), lower(:real)))"""


# A condition on a row of sessions, named s, to use with the parameters below. What a project is
# compared with has a line each: its name, the directory that the session was last in, and its folder.
PLACES = f"""s.project || char(10) || ifnull(s.directory, '') || '/' || char(10)
    || ifnull({FOLDER}, '') || '/'"""
CHOSEN = f"""
{fits(PLACES)}
    AND s.ended >= :since AND substr(s.ended, 1, 10) <= :until
"""

# The sessions whose own transcripts name their project's folder, and whether it fits.
FITTING = f"""
SELECT s.id, s.project, {fits("s.project || char(10) || s.folder || '/'")}
FROM sessions s WHERE s.folder IS NOT NULL
"""

AGO = re.compile(r"(\d+)([dw])", re.ASCII)
DAYS = {"d": 1, "w": 7}


def as_day(text: str, today: date) -> date:
    """The day that some text stands for: a date, "today", "yesterday", or a number of days or weeks
    ago such as "7d" or "2w". Raises ValueError if it is none of these.
    """
    text = {"today": "0d", "yesterday": "1d"}.get(text.lower(), text.lower())
    if not (ago := AGO.fullmatch(text)):
        return date.fromisoformat(text)
    try:
        return today - timedelta(days=int(ago[1]) * DAYS[ago[2]])
    except OverflowError as error:
        raise ValueError("before the first year") from error


def is_whole(project: str) -> bool:
    """Whether some text is a whole path, and not any part of one."""
    return project.startswith("/")


def paths(project: str) -> tuple[str, ...]:
    """The forms of a path to compare: as it was given, and for a whole one where it really is, if that
    differs, as Claude Code records that. For /tmp/zoo on a Mac, it is /private/tmp/zoo.

    A shell adds a slash when it completes a folder's name.
    """
    given = project.rstrip("/")
    real = os.path.realpath(given) if is_whole(given) else given
    return (given,) if real == given else (given, real)


def parameters(project: str = "", since: date = date.min, until: date = date.max) -> dict[str, str]:
    """What to put in the condition. A whole path fits that folder and those in it, so it has to be at
    the start of a line, and to end where a folder's name does."""
    forms = [f"\n{path}/" if is_whole(path) else path for path in paths(project)]
    return {
        "project": forms[0],
        "real": forms[-1],
        "since": since.isoformat(),
        "until": until.isoformat(),
    }
