"""The archive: a compressed copy of every file under the transcripts' folder.

It mirrors that folder, with ".zst" added to each name. Transcripts are only ever read.
"""

import os
import stat
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import NamedTuple

from gleanings.copies import Damaged, compare, copy_file, is_current, verify
from gleanings.outcome import Outcome

WORKERS = 6  # threads are enough: compressing and hashing both release the interpreter lock


class Waiting(NamedTuple):
    """What the next harvest would copy."""

    files: int  # everything found
    new: int  # files with no copy
    changed: int  # files whose copy is out of date, or damaged where that shows
    oldest: datetime | None  # when the one left longest was last changed
    problems: tuple[str, ...]  # a line for each thing that couldn't be checked


def find_files(root: Path) -> tuple[list[Path], list[str]]:
    """Every file under root, relative to it, and a line for each thing left out unread.

    Two things have no line: .DS_Store, and a "memory" folder one level down, which is where
    Claude keeps its notes when root is the folder of projects. Symlinks aren't
    followed, but they are reported, so that nothing is missed in silence.
    """
    files, problems = [], []

    def unreadable(error: OSError) -> None:
        problems.append(f"unreadable ({error.strerror}): {error.filename}")

    for folder, folders, names in os.walk(root, onerror=unreadable):
        here = Path(folder)
        if here.parent == root and "memory" in folders:
            folders.remove("memory")
        for path in (here / name for name in folders + names if name != ".DS_Store"):
            try:
                mode = path.lstat().st_mode
            except FileNotFoundError:
                continue  # deleted since the folder was listed
            except OSError as error:
                unreadable(error)
                continue
            if stat.S_ISLNK(mode):
                problems.append(f"symlink, not followed: {path.relative_to(root)}")
            elif stat.S_ISREG(mode):
                files.append(path.relative_to(root))
            elif not stat.S_ISDIR(mode):
                problems.append(f"not an ordinary file: {path.relative_to(root)}")
    return sorted(files), problems


def copy_path(archive: Path, name: Path) -> Path:
    return archive / name.parent / f"{name.name}.zst"


def harvest(source: Path, archive: Path, stamp: str) -> Outcome:
    """Copy what is new or has changed."""
    files, problems = find_files(source)

    def attempt(name: Path) -> tuple[str, str | None]:
        try:
            return copy_file(source / name, copy_path(archive, name), stamp), None
        except (OSError, Damaged) as error:
            return "failed", f"failed: {name}: {error}"

    with ThreadPoolExecutor(WORKERS) as pool:
        results = list(pool.map(attempt, files))
    problems += [problem for _, problem in results if problem]
    return Outcome(Counter(result for result, _ in results), tuple(problems))


def find_waiting(source: Path, archive: Path) -> Waiting:
    """What harvest would copy, by the test that it skips files with. Nothing is written."""
    files, problems = find_files(source)
    new, changed = [], []
    for name in files:
        copy = copy_path(archive, name)
        try:
            with (source / name).open("rb") as file:  # as harvest does, or it couldn't copy it
                found = os.fstat(file.fileno())
        except OSError as error:
            problems.append(f"unreadable ({error.strerror}): {name}")
            continue
        try:
            if not is_current(copy, found):
                (changed if copy.exists() else new).append(found.st_mtime)
        except OSError as error:
            unread = copy.relative_to(archive)
            problems.append(f"in the archive, unreadable ({error.strerror}): {unread}")
    times = [*new, *changed]
    oldest = datetime.fromtimestamp(min(times), UTC) if times else None
    return Waiting(len(files), len(new), len(changed), oldest, tuple(problems))


def check(source: Path, archive: Path) -> Outcome:
    """Compare every file with its copy, and read every copy whose file has gone."""
    files, problems = find_files(source)
    archived, unread = find_files(archive) if archive.exists() else ([], [])
    copies = {copy_path(archive, name) for name in files}
    orphans = [
        p for name in archived if name.suffix == ".zst" and (p := archive / name) not in copies
    ]
    with ThreadPoolExecutor(WORKERS) as pool:
        states = pool.map(lambda name: compare(source / name, copy_path(archive, name)), files)
        found = list(zip(files, states, strict=True))
        kept = list(zip(orphans, pool.map(verify, orphans), strict=True))
    problems += [f"in the archive, {problem}" for problem in unread]
    problems += [f"{state}: {name}" for name, state in found if state != "good"]
    problems += [f"{state}: {copy.relative_to(archive)}" for copy, state in kept if state != "good"]
    counts = Counter({"good": sum(state == "good" for _, state in found)})
    counts["kept after the original went or changed"] = sum(state == "good" for _, state in kept)
    return Outcome(counts, tuple(sorted(problems)))
