"""Choosing sessions by project and date, the same way in every command that does."""

import re
from datetime import date, timedelta

# A session that was never in its project's folder has the one that the project's others were in, if
# they all agree. Claude Code can give two folders one name, and so take them for one project.
FOLDER = """
ifnull(s.folder, (SELECT max(o.folder) FROM sessions o WHERE o.project = s.project
    HAVING count(DISTINCT o.folder) = 1))
"""

# A condition on a row of sessions, named s, to use with the parameters below. What a project is
# compared with has a line each: its name, the directory that the session was last in, and its folder.
CHOSEN = f"""
instr(lower(s.project || char(10) || ifnull(s.directory, '') || '/' || char(10)
        || ifnull({FOLDER}, '') || '/'), lower(:project))
    AND s.ended >= :since AND substr(s.ended, 1, 10) <= :until
"""

# Whether a project's folder fits, by name, for each that is known.
FITTING = """
SELECT s.project, max(instr(lower(s.project || char(10) || s.folder || '/'), lower(:project)) > 0)
FROM sessions s WHERE s.folder IS NOT NULL GROUP BY s.project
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


def without_slash(project: str) -> str:
    """A path as it is compared. A shell adds a slash when it completes a folder's name."""
    return project.rstrip("/")


def parameters(project: str = "", since: date = date.min, until: date = date.max) -> dict[str, str]:
    """What to put in the condition. A whole path fits that folder and those in it, so it has to be at
    the start of a line, and to end where a folder's name does."""
    text = without_slash(project)
    return {
        "project": f"\n{text}/" if is_whole(text) else text,
        "since": since.isoformat(),
        "until": until.isoformat(),
    }
