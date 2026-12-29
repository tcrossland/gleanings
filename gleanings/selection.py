"""Choosing sessions by project and date, the same way in every command that does."""

import re
from datetime import date, timedelta

# A condition on a row of sessions, named s, to use with the parameters below.
CHOSEN = """
instr(lower(s.project || ' ' || ifnull(s.directory, '')), lower(:project)) AND s.ended >= :since
    AND substr(s.ended, 1, 10) <= :until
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


def parameters(project: str = "", since: date = date.min, until: date = date.max) -> dict[str, str]:
    # A shell adds a slash when it completes a folder's name.
    return {
        "project": project.rstrip("/"),
        "since": since.isoformat(),
        "until": until.isoformat(),
    }
