"""Finding sessions by what was said and run in them, and by their summaries."""

import re
import sqlite3
from datetime import date
from typing import NamedTuple

from gleanings.outcome import visible
from gleanings.selection import CHOSEN, parameters

PAGE = 10  # sessions
EXTRACT = 32  # words, or thereabouts

# Each session is ranked by its one best passage. On a real archive this found the right session
# more often than adding up several passages, or scoring a session's text as a whole.
FIND = f"""
WITH found AS (
    SELECT p.session, p.id, passages_index.rank AS score
    FROM passages_index JOIN passages p ON p.id = passages_index.rowid
    WHERE passages_index MATCH :query
)
SELECT s.id, s.started, s.title, y.headline, y.out_of_date, s.directory, found.id,
    min(found.score) AS best
FROM found JOIN sessions s ON s.id = found.session LEFT JOIN summaries y ON y.session = s.id
WHERE {CHOSEN}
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
    headline: str  # empty if it has none
    out_of_date: bool  # the session has gone on since the headline was written
    directory: str
    extract: str


def as_query(text: str) -> str:
    """A query for passages with any of the words in some text.

    Each word is quoted, so that none is taken for part of the query language.
    """
    return " OR ".join(f'"{word}"' for word in re.findall(r"\w+", text))


def one_line(text: str | None) -> str:
    return " ".join(visible(text or "").split())


def names(title: str, headline: str) -> tuple[str, ...]:
    """What to call a session: its headline if it has one, then a line for its title if that differs.

    The title is what Claude Code calls the session, and so how it is found there.
    """
    title, headline = one_line(title), one_line(headline)
    if not headline:
        return (title or "(no title)",)
    return (headline, f"Title: {title}") if title not in ("", headline) else (headline,)


def search(
    database: sqlite3.Connection, text: str, project: str = "", since: date = date.min
) -> list[Result]:
    """The sessions that match best, best first."""
    query = as_query(text)
    if not query:
        return []
    chosen = parameters(project, since)
    found = database.execute(FIND, {"query": query, "page": PAGE} | chosen).fetchall()
    results = []
    for session, started, title, headline, out_of_date, directory, passage, _ in found:
        (extract,) = database.execute(
            QUOTE, {"query": query, "passage": passage, "length": EXTRACT}
        ).fetchone()
        results.append(
            Result(
                session,
                started[:10],
                one_line(title),
                one_line(headline),
                bool(headline and out_of_date),
                one_line(directory),
                one_line(extract),
            )
        )
    return results
