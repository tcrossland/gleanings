"""Sessions' ids, which can be given by their first few characters."""

import os
import sqlite3
from collections.abc import Iterable
from itertools import pairwise

SHORTEST = 8  # characters, which is as far as an id's first dash
STARTING = "SELECT id FROM sessions WHERE substr(id, 1, length(:start)) = :start ORDER BY id"


def starting(database: sqlite3.Connection, start: str) -> tuple[str, ...]:
    """The ids that start with some characters, or only the one that is exactly those."""
    if not start:
        return ()
    found = tuple(id_ for (id_,) in database.execute(STARTING, {"start": start}))
    return (start,) if start in found else found


def enough(ids: Iterable[str]) -> int:
    """How many characters tell every one of some ids from the others, and no fewer than SHORTEST."""
    shared = (len(os.path.commonprefix(pair)) for pair in pairwise(sorted(set(ids))))
    return max(SHORTEST, 1 + max(shared, default=0))
