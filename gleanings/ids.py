"""Sessions' ids, which can be given by their first few characters."""

import sqlite3

STARTING = "SELECT id FROM sessions WHERE substr(id, 1, length(:start)) = :start ORDER BY id"


def starting(database: sqlite3.Connection, start: str) -> tuple[str, ...]:
    """The ids that start with some characters, or only the one that is exactly those."""
    if not start:
        return ()
    found = tuple(id_ for (id_,) in database.execute(STARTING, {"start": start}))
    return (start,) if start in found else found
