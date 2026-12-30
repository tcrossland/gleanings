"""The database: the archive's text, in tables and a full-text index.

It is built from the archive alone. Delete it and the next harvest builds it again. For use with
`sqlite3`, its tables are:

sessions  one row for each session with a message: project (its folder's name), the directory and
          branch it was last in, title, when it started and ended (all times are UTC), and cost in
          US dollars. cost is empty when Claude Code recorded none, and too low when
          cost_incomplete is 1, as then it knew no price for one of the models. described is when
          the transcript that gave the project, directory, branch and title ended, and is empty if
          the session's own transcript wasn't found. folder is the project's, and is empty if the
          session was never in it
messages  one row for each prompt, reply or other record, once, even if several transcripts hold it.
          text is empty where there was none to keep, as with tool output and thinking. agent is
          the subagent, if any. origin says where a user message came from: "human", "meta" (added
          by Claude Code), "summary" (of a compacted conversation) or a name of Claude Code's own
calls     one row for each tool call: its command or path, if it had one, and whether it failed
          (1 or 0, empty if it has no result)
summaries the summary of each session that has one, with the model that wrote it and when.
          headline names the session, and is empty if the summary has none. out_of_date is 1 if
          the session has changed since. source is a fingerprint of the text that it was made from
passages  the text of messages and summaries, headlines included, and the commands of calls
          together, searched through passages_index:
          SELECT p.* FROM passages_index JOIN passages p ON p.id = passages_index.rowid
          WHERE passages_index MATCH 'word'
ancestors the sessions that a session was forked, resumed or otherwise made from. A fork's
          transcript repeats messages and calls, which stay with the session they came from. When
          that isn't recorded, as in older versions of Claude Code and for some forks of forks,
          they stay with whichever of the two was loaded first
files     the copies that have been loaded
"""

import sqlite3
from collections import Counter
from collections.abc import Iterator
from concurrent.futures import ProcessPoolExecutor
from contextlib import closing
from itertools import count, repeat
from pathlib import Path
from typing import NamedTuple

from gleanings import summaries
from gleanings.archive import find_files
from gleanings.copies import Damaged, is_set_aside_as_damaged, read_lines
from gleanings.outcome import Outcome
from gleanings.summaries import as_text, conversation, fingerprint
from gleanings.transcripts import (
    Transcript,
    is_transcript,
    own_session,
    parse_transcript,
)

WORKERS = 6  # processes, as parsing holds the interpreter lock

# Raise this when the tables, the parser or the masking change: the database is then rebuilt.
SCHEMA_VERSION = 8
SCHEMA = """
CREATE TABLE files (name TEXT PRIMARY KEY, size INTEGER, modified INTEGER);
CREATE TABLE sessions (id TEXT PRIMARY KEY, project TEXT, directory TEXT, branch TEXT, title TEXT,
    started TEXT, ended TEXT, cost REAL, cost_incomplete INTEGER,
    folder TEXT, described TEXT);
CREATE TABLE ancestors (session TEXT, ancestor TEXT, PRIMARY KEY (session, ancestor));
CREATE TABLE messages (id INTEGER PRIMARY KEY, uuid TEXT UNIQUE, session TEXT, agent TEXT,
    time TEXT, role TEXT, origin TEXT, text TEXT);
CREATE TABLE calls (id INTEGER PRIMARY KEY, call TEXT UNIQUE, session TEXT, agent TEXT,
    time TEXT, tool TEXT, command TEXT, path TEXT, failed INTEGER);
CREATE TABLE summaries (id INTEGER PRIMARY KEY, session TEXT UNIQUE, created TEXT, model TEXT,
    source TEXT, out_of_date INTEGER, headline TEXT, text TEXT);
CREATE INDEX messages_by_session ON messages (session, time);
CREATE INDEX calls_by_session ON calls (session, time);
CREATE VIEW passages AS  -- the three tables take their ids from one sequence
    SELECT id, session, time, text FROM messages WHERE text IS NOT NULL
    UNION ALL SELECT id, session, time, command FROM calls WHERE command IS NOT NULL
    UNION ALL SELECT id, session, created, iif(headline = '', text, headline || char(10) || text)
    FROM summaries;
CREATE VIRTUAL TABLE passages_index USING fts5(text, content='passages', content_rowid='id',
    tokenize='porter unicode61');  -- finds "deleted" for "delete"
"""

ADD_ANCESTOR = "INSERT OR IGNORE INTO ancestors VALUES (?, ?)"
# A record already loaded from a fork goes to the session that the fork came from.
ADD_MESSAGE = """
INSERT INTO messages VALUES (?, ?, ?, ?, ?, ?, ?, ?)
ON CONFLICT (uuid) DO UPDATE SET session = excluded.session
    WHERE (session, excluded.session) IN (SELECT session, ancestor FROM ancestors)
"""
ADD_CALL = """
INSERT INTO calls VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
ON CONFLICT (call) DO UPDATE SET failed = ifnull(excluded.failed, failed),
    session = iif((session, excluded.session) IN (SELECT session, ancestor FROM ancestors),
        excluded.session, session)
"""
# A session's cost is a running total, so the highest is taken for the latest. Nothing guarantees
# that, but no transcript has been seen where it fell. Its description comes from its own transcript,
# and from the one that ended last if there are several. The order of loading still decides between
# two that ended together, between titles when the last has none, between subagents when the session's
# own transcript wasn't found, and whether a folder that only a subagent's gives is kept when the
# session went to another project and back.
ADD_SESSION = """
INSERT INTO sessions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
ON CONFLICT (id) DO UPDATE SET
    started = min(started, excluded.started), ended = max(ended, excluded.ended),
    cost = max(ifnull(cost, excluded.cost), ifnull(excluded.cost, cost)),
    cost_incomplete = max(ifnull(cost_incomplete, excluded.cost_incomplete),
        ifnull(excluded.cost_incomplete, cost_incomplete)),
    project = iif(excluded.described >= ifnull(described, ''), excluded.project, project),
    directory = iif(excluded.described >= ifnull(described, ''), excluded.directory, directory),
    branch = iif(excluded.described >= ifnull(described, ''), excluded.branch, branch),
    title = CASE WHEN excluded.described >= ifnull(described, '') THEN ifnull(excluded.title, title)
        WHEN excluded.described IS NOT NULL THEN ifnull(title, excluded.title) ELSE title END,
    folder = CASE  -- it goes with the project, from any transcript in that
        WHEN excluded.described >= ifnull(described, '')
            THEN ifnull(excluded.folder, iif(excluded.project = project, folder, NULL))
        ELSE ifnull(folder, iif(excluded.project = project, excluded.folder, NULL)) END,
    described = max(ifnull(described, excluded.described), ifnull(excluded.described, described))
"""
INDEX_PASSAGES = """
INSERT INTO passages_index (rowid, text) SELECT id, text FROM passages WHERE id > ?
"""
# The index doesn't hold the text itself, so it has to be told what to forget.
FORGET_PASSAGE = """
INSERT INTO passages_index (passages_index, rowid, text)
SELECT 'delete', id, text FROM passages WHERE id = ?
"""


class Unusable(Exception):
    """A database that can't be searched, and why."""


class File(NamedTuple):
    """A copy in the archive. One whose size or date has changed needs loading again."""

    name: str
    size: int
    modified: int


def connect(address: str) -> tuple[sqlite3.Connection, bool]:
    """A connection, and whether this version of the tool made what is there."""
    database = sqlite3.connect(address, uri=True)
    try:
        (version,) = database.execute("PRAGMA user_version").fetchone()
    except sqlite3.Error:
        database.close()
        raise
    return database, version == SCHEMA_VERSION


def open_to_read(path: Path) -> sqlite3.Connection:
    if not path.exists():
        raise Unusable(f"no database at {path}: run harvest first")
    database, current = connect(f"{path.as_uri()}?mode=ro")
    if not current:
        database.close()
        raise Unusable("another version of gleanings made the database: run harvest to rebuild it")
    return database


def find_new(archive: Path, database: sqlite3.Connection) -> tuple[list[File], tuple[str, ...]]:
    """The transcripts to load, in the order to load them, and a line for each thing unread.

    When two hold the same record and neither is known to come from the other, the first to be
    loaded keeps it. So sessions come before subagents, and those changed first before the rest.
    """
    loaded = set(database.execute("SELECT name, size, modified FROM files"))
    names, unread = find_files(archive)
    states = [
        (name, (archive / name).stat())
        for name in names
        if name.suffix == ".zst"
        and is_transcript(name.with_suffix(""))
        and not is_set_aside_as_damaged(name)
    ]
    files = [File(str(name), state.st_size, state.st_mtime_ns) for name, state in states]
    new = sorted(
        (file for file in files if file not in loaded),
        key=lambda file: ("subagents" in Path(file.name).parts, file.modified, Path(file.name)),
    )
    return new, tuple(f"in the archive, {problem}" for problem in unread)


def read_transcript(archive: Path, file: File) -> Transcript | str:
    """What a copy holds, or why it can't be read."""
    try:
        return parse_transcript(read_lines(archive / file.name), Path(file.name).parts[0])
    except (OSError, Damaged) as error:
        return str(error)


def read_all(archive: Path, files: list[File]) -> Iterator[tuple[File, Transcript | str]]:
    if len(files) < WORKERS:  # then starting processes takes longer than it saves
        yield from zip(files, map(read_transcript, repeat(archive), files), strict=False)
        return
    with ProcessPoolExecutor(WORKERS) as pool:
        yield from zip(files, pool.map(read_transcript, repeat(archive), files), strict=False)


def last_id(database: sqlite3.Connection) -> int:
    """The highest id in use, in the one sequence that all passages take theirs from."""
    found = database.execute(
        "SELECT max(id) FROM messages UNION ALL SELECT max(id) FROM calls "
        "UNION ALL SELECT max(id) FROM summaries"
    )
    return max(value or 0 for (value,) in found)


def add_records(database: sqlite3.Connection, transcript: Transcript, ids: Iterator[int]) -> None:
    database.executemany(ADD_ANCESTOR, transcript.ancestors)  # first, as the others look there
    database.executemany(ADD_MESSAGE, ((next(ids), *row) for row in transcript.messages))
    database.executemany(ADD_CALL, ((next(ids), *row) for row in transcript.calls))


def add_sessions(database: sqlite3.Connection, transcript: Transcript, main: str | None) -> None:
    """Add a transcript's sessions, given the one that it is the main record of."""
    database.executemany(
        ADD_SESSION,
        ((*row, row.ended if row.id == main else None) for row in transcript.sessions),
    )


def add_summaries(
    database: sqlite3.Connection, archive: Path, ids: Iterator[int]
) -> tuple[str, ...]:
    """Make the summaries match the files in the archive, and return a line for each unread."""
    found, unread = summaries.read_all(archive)
    wanted = {
        (one.session, one.created, one.model, one.source, one.headline, as_text(one))
        for one in found
    }
    held = database.execute(
        "SELECT id, session, created, model, source, headline, text FROM summaries"
    )
    for id_, *row in held.fetchall():
        if tuple(row) in wanted:
            wanted.remove(tuple(row))
        else:
            database.execute(FORGET_PASSAGE, [id_])
            database.execute("DELETE FROM summaries WHERE id = ?", [id_])
    database.executemany(
        "INSERT INTO summaries (id, session, created, model, source, headline, text) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        ((next(ids), *row) for row in sorted(wanted)),
    )
    database.executemany(
        "UPDATE summaries SET out_of_date = ? WHERE session = ?",
        [
            (one.source != fingerprint(conversation(database, one.session)), one.session)
            for one in found
        ],
    )
    return tuple(one.line for one in unread)


def load(archive: Path, database: sqlite3.Connection) -> Outcome:
    """Add what is new in the archive to the database: all of it, or nothing if this fails."""
    files, unread = find_new(archive, database)
    problems = []
    unfamiliar: Counter[str] = Counter()
    before = last_id(database)
    ids = count(before + 1)
    with database:
        for file, transcript in read_all(archive, files):
            if isinstance(transcript, str):
                problems.append(f"not loaded into the database: {file.name}: {transcript}")
                continue
            add_records(database, transcript, ids)
            database.execute("INSERT OR REPLACE INTO files VALUES (?, ?, ?)", file)
            add_sessions(database, transcript, own_session(Path(file.name)))
            unfamiliar += transcript.unfamiliar
        loaded = len(files) - len(problems)
        problems += add_summaries(database, archive, ids)
        database.execute(INDEX_PASSAGES, [before])
    return Outcome(
        Counter({"loaded into the database": loaded}),
        (*unread, *problems),
        tuple(
            f"archived, but not in the database: {what}: {times}"
            for what, times in sorted(unfamiliar.items())
        ),
    )


def rebuild(archive: Path, path: Path) -> Outcome:
    """Load everything into a new database, which takes its place only once it is complete."""
    path = path.resolve()  # so that a symlink to it stays one, and what it points to is replaced
    new = path.with_name(f"{path.name}.new")
    new.unlink(missing_ok=True)  # left by a rebuild that was cut off
    try:
        with closing(sqlite3.connect(new)) as database:
            database.executescript(f"{SCHEMA} PRAGMA user_version = {SCHEMA_VERSION};")
            outcome = load(archive, database)
        new.replace(path)
        return outcome
    finally:
        new.unlink(missing_ok=True)


def discard(path: Path) -> None:
    """Delete the database, and anything that a load or a rebuild left beside it when cut off. If it
    is reached through a symlink, that stays, and what it points to goes."""
    real = path.resolve()
    real.unlink(missing_ok=True)
    for place in (real, path):
        for end in ("-journal", ".new", ".new-journal"):
            place.with_name(f"{place.name}{end}").unlink(missing_ok=True)


def update(archive: Path, path: Path) -> Outcome:
    """Bring the database up to date, or rebuild it if another version of this tool made it."""
    try:
        database, current = connect(path.as_uri())
        with closing(database):
            if current:
                return load(archive, database)
        return rebuild(archive, path)
    except (OSError, sqlite3.Error) as error:
        return Outcome(problems=(f"the database wasn't updated: {error}",))
