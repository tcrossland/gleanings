"""One transcript's compressed copy: making it, reading it back and comparing it.

A copy is an ordinary Zstandard file that `zstd -d --long=27` restores. It describes itself: its
header holds the original's size, and its modification time is the original's.
"""

import hashlib
import os
from collections.abc import Iterator
from compression import zstd
from pathlib import Path
from typing import BinaryIO

CHUNK = 1 << 20
OPTIONS = {
    zstd.CompressionParameter.compression_level: 3,
    zstd.CompressionParameter.enable_long_distance_matching: 1,  # images repeat far apart
    zstd.CompressionParameter.window_log: 27,
    zstd.CompressionParameter.checksum_flag: 1,
}


class Damaged(Exception):
    """An archived copy that can't be read back in full."""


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


def read_lines(copy: Path) -> Iterator[bytes]:
    rest = b""
    for block in read_copy(copy):
        *lines, rest = (rest + block).split(b"\n")
        yield from lines
    if rest:
        yield rest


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


def is_set_aside_as_damaged(copy: Path) -> bool:
    return ".damaged-" in copy.name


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
        if is_set_aside_as_damaged(copy):
            return "damaged copy, set aside by harvest"
        return f"damaged copy ({error}), and no transcript has its name"
    except OSError as error:
        return f"unreadable ({error.strerror or error})"
    return "good"
