"""Finding sessions by what was said and run in them."""

import re
import sqlite3
from datetime import date
from typing import NamedTuple

PAGE = 10  # sessions
EXTRACT = 32  # words, or thereabouts

# Each session is ranked by its one best passage. On a real archive this found the right session
# more often than adding up several passages, or scoring a session's text as a whole.
FIND = """
WITH found AS (
    SELECT p.session, p.id, passages_index.rank AS score
    FROM passages_index JOIN passages p ON p.id = passages_index.rowid
    WHERE passages_index MATCH :query
)
SELECT s.id, s.started, s.title, s.directory, found.id, min(found.score) AS best
FROM found JOIN sessions s ON s.id = found.session
WHERE instr(lower(s.project || ' ' || ifnull(s.directory, '')), lower(:project))
    AND s.ended >= :since
GROUP BY s.id ORDER BY best, s.id LIMIT :page
"""
QUOTE = """
SELECT snippet(passages_index, 0, '', '', '…', :length) FROM passages_index
WHERE passages_index MATCH :query AND rowid = :passage
"""


class Result(NamedTuple):
    session: str
    day: str
    title: str
    directory: str
    extract: str


def as_query(text: str) -> str:
    """A query for passages with any of the words in some text.

    Each word is quoted, so that none is taken for part of the query language.
    """
    return " OR ".join(f'"{word}"' for word in re.findall(r"\w+", text))


def printable(text: str | None) -> str:
    """Text on one line, without control characters that a terminal would obey."""
    return " ".join("".join(c if c.isprintable() else " " for c in text or "").split())


def search(
    database: sqlite3.Connection, text: str, project: str = "", since: date = date.min
) -> list[Result]:
    """The sessions that match best, best first."""
    query = as_query(text)
    if not query:
        return []
    filters = {
        "project": project.rstrip("/"),  # a shell adds one when it completes a folder's name
        "since": since.isoformat(),
    }
    found = database.execute(FIND, {"query": query, "page": PAGE} | filters).fetchall()
    results = []
    for session, started, title, directory, passage, _ in found:
        (extract,) = database.execute(
            QUOTE, {"query": query, "passage": passage, "length": EXTRACT}
        ).fetchone()
        results.append(Result(session, started[:10], *map(printable, (title, directory, extract))))
    return results
