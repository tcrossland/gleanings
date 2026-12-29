"""Choosing sessions by project and date, the same way in every command that does."""

from datetime import date

# A condition on a row of sessions, named s, to use with the parameters below.
CHOSEN = """
instr(lower(s.project || ' ' || ifnull(s.directory, '')), lower(:project)) AND s.ended >= :since
    AND substr(s.ended, 1, 10) <= :until
"""


def parameters(project: str = "", since: date = date.min, until: date = date.max) -> dict[str, str]:
    # A shell adds a slash when it completes a folder's name.
    return {
        "project": project.rstrip("/"),
        "since": since.isoformat(),
        "until": until.isoformat(),
    }
