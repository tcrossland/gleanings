"""Sessions' ids, which can be given by their first few characters."""

import sqlite3
from collections.abc import Iterable
from itertools import pairwise

FEWEST = 4  # characters, so that a slip seldom picks out another session
SHOWN = 8  # characters, which is as far as an id's first dash
STARTING = "SELECT id FROM sessions WHERE substr(id, 1, length(:start)) = :start ORDER BY id"


def starting(database: sqlite3.Connection, start: str) -> tuple[str, ...]:
    """The ids that start with some characters, or only the one that is exactly those."""
    if not start:
        return ()
    found = tuple(id_ for (id_,) in database.execute(STARTING, {"start": start}))
    return (start,) if start in found else found


def fitting(ids: Iterable[str], start: str) -> tuple[str, ...]:
    """As starting, but out of some ids."""
    found = tuple(sorted(id_ for id_ in ids if id_.startswith(start))) if start else ()
    return (start,) if start in found else found


def shared(one: str, other: str) -> int:
    """How many characters two ids both start with."""
    pairs = enumerate(zip(one, other, strict=False))
    return next((at for at, (a, b) in pairs if a != b), min(len(one), len(other)))


def enough(ids: Iterable[str]) -> int:
    """How many characters tell every one of some ids from the others, and no fewer than SHOWN."""
    most = max((shared(*pair) for pair in pairwise(sorted(set(ids)))), default=0)
    return max(SHOWN, 1 + most)
