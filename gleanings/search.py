"""Finding sessions by what was said and run in them, and by their summaries."""

import json
import math
import re
import sqlite3
from collections.abc import Sequence
from datetime import date
from typing import NamedTuple

from gleanings.outcome import visible
from gleanings.selection import CHOSEN, parameters

PAGE = 10  # sessions
EXTRACT = 32  # words, or thereabouts

# Words that end in one "s", and their longer forms. The index cuts "alias" to "alia", but "aliases"
# and "aliased" to "alias". Other endings are listed by word, because a rule for them would take
# "cases" for a form of "cas", and "closed" for one of "clos". "lenses" isn't taken for a form of
# "lens", which the index cuts to "len", as passages about Python's len would crowd out the rest.
SINGULAR = re.compile(r"(\w+us|\w*ias|iris|canvas|atlas)(es)?|lens", re.IGNORECASE)
VERB = re.compile(r"(\w*focus|\w*ias|canvas)(?:ed|ing)", re.IGNORECASE)

# Each session is ranked by its one best passage. On a real archive this found the right session
# more often than adding up several passages, or scoring a session's text as a whole.
#
# A passage's score is the sum of its words' scores, as SQLite's own ranking has it. A word looked for
# in two forms counts once, by whichever form scores better.
FIND = f"""
WITH wanted AS MATERIALIZED (  -- as reading JSON again for every passage is slow
    SELECT value ->> 'word' AS word, value ->> 'share' AS share, value ->> 'query' AS query
    FROM json_each(:wanted)
),
words AS (
    SELECT passages_index.rowid AS id, min(passages_index.rank * share) AS score
    FROM wanted CROSS JOIN passages_index WHERE passages_index MATCH wanted.query
    GROUP BY word, passages_index.rowid
),
found AS (
    SELECT p.session, p.id, sum(words.score) AS score
    FROM words JOIN passages p ON p.id = words.id GROUP BY p.id
)
SELECT s.id, s.ended, s.title, y.headline, y.out_of_date, s.directory, found.id,
    min(found.score) AS best
FROM found JOIN sessions s ON s.id = found.session LEFT JOIN summaries y ON y.session = s.id
WHERE {CHOSEN}
GROUP BY s.id ORDER BY best, s.id LIMIT :page
"""
# What SQLite puts round each match: two characters each, so that a stray one stays part of the text.
START, END = "\x02[", "]\x03"
MARK = re.compile(f"({re.escape(START)}|{re.escape(END)})")
QUOTE = """
SELECT snippet(passages_index, 0, :start, :end, '…', :length) FROM passages_index
WHERE passages_index MATCH :query AND rowid = :passage
"""


class Part(NamedTuple):
    text: str
    matched: bool


class Result(NamedTuple):
    session: str
    day: str  # when it ended
    title: str
    headline: str  # empty if it has none
    out_of_date: bool  # the session has gone on since the headline was written
    directory: str
    extract: tuple[Part, ...]


class Match(NamedTuple):
    """Something to look for in the index."""

    word: int  # those with the same number are forms of one word
    share: float  # how much of its score counts
    query: str


def as_query(words: Sequence[str]) -> str:
    """A query for passages with any of some words.

    Each word is quoted, so that none is taken for part of the query language.
    """
    return " OR ".join(f'"{word}"' for word in words)


def other_form(word: str) -> str:
    """The plural of a word such as "status", or that word for one of its longer forms, or "" for any
    other word.

    The index treats all the longer forms as one word, so finding one of them finds the rest.
    """
    if found := SINGULAR.fullmatch(word):
        return found[1] if found[2] else f"{word}es"
    found = VERB.fullmatch(word)
    return found[1] if found else ""


def rarity(passages: int, matching: int) -> float:
    """How much a word counts for, by the number of passages that have it, as SQLite works it out."""
    return max(math.log((passages - matching + 0.5) / (matching + 0.5)), 1e-6)


def matches(database: sqlite3.Connection, words: Sequence[str]) -> list[Match]:
    """What to look for, to find some words.

    A rare plural would outweigh its common singular, and fill the results. So another form counts
    for no more than the word that was typed.
    """

    def count(word: str) -> int:
        counting = "SELECT count(*) FROM passages_index WHERE passages_index MATCH ?"
        return database.execute(counting, [as_query([word])]).fetchone()[0]

    plain = [word for word in words if not other_form(word)]
    found = [Match(0, 1, as_query(plain))] if plain else []
    pairs = [(word, other_form(word)) for word in words if other_form(word)]
    # The index keeps a row there for each passage, and counting the passages themselves is slow.
    (passages,) = database.execute("SELECT count(*) FROM passages_index_docsize").fetchone()
    for number, (typed, other) in enumerate(pairs, 1):
        share = min(1, rarity(passages, count(typed)) / rarity(passages, count(other)))
        found += [Match(number, 1, as_query([typed])), Match(number, share, as_query([other]))]
    return found


def one_line(text: str | None) -> str:
    return " ".join(visible(text or "").split())


def as_parts(marked: str) -> tuple[Part, ...]:
    """Text on one line, as one_line has it, split where a match starts or ends.

    A whole mark that was in the text already is dropped, and can change what is picked out.
    """
    parts: list[Part] = []
    pieces = ("", *MARK.split(marked))
    for mark, text in zip(pieces[::2], pieces[1::2], strict=True):
        line = re.sub(" +", " ", visible(text))
        if not parts or parts[-1].text.endswith(" "):
            line = line.removeprefix(" ")
        if line:
            parts.append(Part(line, mark == START))
    if parts:
        *rest, last = parts
        parts = [*rest, *([Part(end, last.matched)] if (end := last.text.rstrip(" ")) else [])]
    return tuple(parts)


def names(title: str, headline: str) -> tuple[str, ...]:
    """What to call a session: its headline if it has one, then a line for its title if that differs.

    The title is what Claude Code calls the session, and so how it is found there.
    """
    title, headline = one_line(title), one_line(headline)
    if not headline:
        return (title or "(no title)",)
    return (headline, f"Title: {title}") if title not in ("", headline) else (headline,)


def search(
    database: sqlite3.Connection,
    text: str,
    project: str = "",
    since: date = date.min,
    until: date = date.max,
) -> list[Result]:
    """The sessions that match best, best first."""
    words = re.findall(r"\w+", text)
    if not words:
        return []
    wanted = matches(database, words)
    query = " OR ".join(match.query for match in wanted)
    given = {"wanted": json.dumps([match._asdict() for match in wanted]), "page": PAGE}
    found = database.execute(FIND, given | parameters(project, since, until)).fetchall()
    results = []
    for session, ended, title, headline, out_of_date, directory, passage, _ in found:
        (extract,) = database.execute(
            QUOTE,
            {"query": query, "passage": passage, "length": EXTRACT, "start": START, "end": END},
        ).fetchone()
        results.append(
            Result(
                session,
                ended[:10],
                one_line(title),
                one_line(headline),
                bool(headline and out_of_date),
                one_line(directory),
                as_parts(extract or ""),
            )
        )
    return results
