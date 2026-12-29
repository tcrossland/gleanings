"""Keep Claude Code sessions after their transcripts expire.

harvest   copy new and changed transcripts, compressed, into an archive
check     compare every transcript with its copy, byte by byte

Transcripts are only ever read. The archive mirrors ~/.claude/projects, with ".zst" added to each
name, and `zstd -d --long=27` restores a file. A copy describes itself: its header holds the
original's size and its modification time is the original's.
"""

import argparse
import fcntl
import hashlib
import os
import stat
import sys
from collections import Counter
from collections.abc import Iterator
from compression import zstd
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import BinaryIO

SOURCE = Path("~/.claude/projects")
HOME = Path("~/.local/share/gleanings")
CHUNK = 1 << 20
WORKERS = 6  # threads: compressing and hashing both release the interpreter lock
OPTIONS = {
    zstd.CompressionParameter.compression_level: 3,
    zstd.CompressionParameter.enable_long_distance_matching: 1,  # images repeat far apart
    zstd.CompressionParameter.window_log: 27,
    zstd.CompressionParameter.checksum_flag: 1,
}


class Damaged(Exception):
    """An archived copy that can't be read back in full."""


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


def read_up_to(file: BinaryIO, size: int) -> Iterator[bytes]:
    """The next size bytes of a file, or fewer if it ends first."""
    while size > 0 and (block := file.read(min(CHUNK, size))):
        size -= len(block)
        yield block


def original_size(copy: Path) -> int:
    """The size of the original, from the copy's header."""
    with copy.open("rb") as file:
        try:
            size = zstd.get_frame_info(file.read(32)).decompressed_size
        except zstd.ZstdError as error:
            raise Damaged(str(error)) from error
    if size is None:
        raise Damaged("the header doesn't give a size")
    return size


def read_copy(copy: Path) -> Iterator[bytes]:
    """The original's contents, raising Damaged unless all of them can be read."""
    left = original_size(copy)
    try:
        with zstd.open(copy, "rb") as file:
            while block := file.read(CHUNK):
                left -= len(block)
                yield block
    except (zstd.ZstdError, EOFError) as error:
        raise Damaged(str(error)) from error
    if left:
        raise Damaged("the contents don't match the size in the header")


def digest(blocks: Iterator[bytes]) -> bytes:
    total = hashlib.sha256()
    for block in blocks:
        total.update(block)
    return total.digest()


def is_current(copy: Path, original: os.stat_result) -> bool:
    try:
        same_time = copy.stat().st_mtime_ns == original.st_mtime_ns
        return same_time and original_size(copy) == original.st_size
    except FileNotFoundError, Damaged:
        return False


def compress(file: BinaryIO, size: int, target: Path) -> bytes:
    """Write size bytes of file to target, flushed to disk, and return their digest."""
    compressor = zstd.ZstdCompressor(options=OPTIONS)
    compressor.set_pledged_input_size(size)
    total, left = hashlib.sha256(), size
    with target.open("wb") as out:
        for block in read_up_to(file, size):
            total.update(block)
            left -= len(block)
            out.write(compressor.compress(block))
        if left:
            raise OSError("the file got shorter while it was being read")
        out.write(compressor.flush())
        out.flush()
        os.fsync(out.fileno())
    return total.digest()


def begins_with(new: Path, old: Path) -> bool:
    """Whether one copy's contents start with everything in another's."""
    with zstd.open(new, "rb") as file:
        return all(file.read(len(block)) == block for block in read_copy(old))


def set_aside(copy: Path, stamp: str) -> None:
    """Rename a copy to a name with the date in it, so that nothing replaces it."""
    base = copy.name.removesuffix(".zst")
    names = (f"{base}.{stamp}{f'-{n}' if n else ''}.zst" for n in range(1000))
    os.rename(copy, next(p for name in names if not (p := copy.with_name(name)).exists()))


def copy_file(original: Path, copy: Path, stamp: str) -> str:
    """Bring one copy up to date, and say what was done."""
    with original.open("rb") as file:
        # Taken before reading, so a file that changes meanwhile looks out of date next time.
        found = os.fstat(file.fileno())
        if is_current(copy, found):
            return "unchanged"
        copy.parent.mkdir(parents=True, exist_ok=True)
        if copy.parent.resolve() != copy.parent:
            raise OSError("its folder in the archive is reached through a symlink")
        temporary = copy.with_name(f".{copy.name}.tmp")
        try:
            written = compress(file, found.st_size, temporary)
            if digest(read_copy(temporary)) != written:
                raise Damaged("the new copy doesn't match what was read")
            os.utime(temporary, ns=(found.st_atime_ns, found.st_mtime_ns))
            result = "copied"
            if copy.exists():
                # Compared with the new copy, not the original, which may have changed since.
                try:
                    result = "updated"
                    if not begins_with(temporary, copy):
                        set_aside(copy, stamp)
                        result = "rewritten, older copy kept"
                except Damaged:
                    set_aside(copy, f"damaged-{stamp}")
                    result = "copied again, damaged copy set aside"
            os.replace(temporary, copy)
            return result
        finally:
            temporary.unlink(missing_ok=True)


def compare(original: Path, copy: Path) -> str:
    """How a copy stands against its original: "good", or what is wrong with it."""
    try:
        with original.open("rb") as file:
            size = os.fstat(file.fileno()).st_size
            if not copy.exists():
                return "no copy"
            copied = 0
            for block in read_copy(copy):
                if file.read(len(block)) != block:
                    return "differs"
                copied += len(block)
            return "good" if copied >= size else "grown since harvest"
    except Damaged as error:
        return f"damaged copy ({error})"
    except OSError as error:
        return f"unreadable ({error.strerror or error})"


def verify(copy: Path) -> str:
    """The state of a copy that no original has the name of."""
    try:
        for _ in read_copy(copy):
            pass
    except Damaged as error:
        if ".damaged-" in copy.name:
            return "damaged copy, set aside by harvest"
        return f"damaged copy ({error}), and no transcript has its name"
    except OSError as error:
        return f"unreadable ({error.strerror or error})"
    return "good"


def harvest(source: Path, archive: Path, stamp: str) -> tuple[Counter[str], list[str]]:
    files, problems = find_files(source)

    def attempt(name: Path) -> tuple[str, str | None]:
        try:
            return copy_file(source / name, copy_path(archive, name), stamp), None
        except (OSError, Damaged) as error:
            return "failed", f"failed: {name}: {error}"

    with ThreadPoolExecutor(WORKERS) as pool:
        results = list(pool.map(attempt, files))
    problems += [problem for _, problem in results if problem]
    return Counter(result for result, _ in results), problems


def check(source: Path, archive: Path) -> tuple[Counter[str], list[str]]:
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
    return counts, sorted(problems)


def within(inner: Path, outer: Path) -> bool:
    """Whether inner is outer or below it, however the two are spelt (case may not matter)."""
    return outer.exists() and any(
        path.exists() and path.samefile(outer) for path in (inner, *inner.parents)
    )


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="gleanings", description=__doc__.split("\n")[0])
    parser.add_argument("command", choices=["harvest", "check"])
    parser.add_argument("--source", type=Path, default=SOURCE, help=f"default: {SOURCE}")
    parser.add_argument("--home", type=Path, default=HOME, help=f"default: {HOME}")
    options = parser.parse_args(arguments)
    source = options.source.expanduser().resolve()
    home = options.home.expanduser().resolve()
    archive = (home / "archive").resolve()
    if not source.is_dir():
        parser.error(f"no such folder: {source}")
    for output in (home, archive):
        if within(output, source) or within(source, output):
            parser.error(f"{output} and {source} must not be inside one another")

    if options.command == "check":
        counts, problems = check(source, archive)
    else:
        os.umask(0o077)  # everything created from here on is private to its owner
        try:
            archive.mkdir(parents=True, exist_ok=True)
            lock = (home / ".lock").open("w")
        except OSError as error:
            parser.error(f"can't write to {home}: {error.strerror}")
        with lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                parser.error("another harvest is running")
            counts, problems = harvest(source, archive, f"{datetime.now():%Y%m%dT%H%M%S}")
    if not counts.total() and not problems:
        problems = [f"no files found in {source}"]
    for problem in problems:
        print(problem, file=sys.stderr)
    print(", ".join(f"{count} {what}" for what, count in counts.items() if count) or "nothing done")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
