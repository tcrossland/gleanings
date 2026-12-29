"""What the tests share: made-up files in a temporary folder, and commands run on them."""

import contextlib
import hashlib
import io
import os
import tempfile
import unittest
from pathlib import Path

from gleanings import archive, copies
from gleanings.cli import main

SESSION = "-made-up-project/11111111-1111-1111-1111-111111111111.jsonl"


def snapshot(folder: Path) -> dict[str, tuple[int, int, str]]:
    """Every path under folder, with its size, modification time and contents' hash."""
    return {
        str(path.relative_to(folder)): (
            path.stat().st_size,
            path.stat().st_mtime_ns,
            hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else "",
        )
        for path in folder.rglob("*")
    }


class Sandbox(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.source, self.home = self.root / "projects", self.root / "home"
        self.archive = self.home / "archive"
        self.clock = 1_700_000_000
        self.write(SESSION, b'{"type":"mode"}\n' * 1000)
        self.addCleanup(os.umask, os.umask(0o022))

    def write(self, name: str, contents: bytes) -> Path:
        path = self.source / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(contents)
        self.clock += 1
        os.utime(path, (self.clock, self.clock))
        return path

    def run_command(self, command: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main([command, "--source", str(self.source), "--home", str(self.home)])
        return code, out.getvalue(), err.getvalue()

    def harvest(self) -> str:
        code, out, err = self.run_command("harvest")
        noted = [line for line in err.splitlines() if "not in the database" not in line]
        self.assertEqual((code, noted), (0, []))
        return out

    def copy(self, name: str = SESSION) -> Path:
        return archive.copy_path(self.archive, Path(name))

    def restored(self, path: Path) -> bytes:
        return b"".join(copies.read_copy(path))

    def copies(self) -> list[bytes]:
        return sorted(self.restored(path) for path in self.archive.rglob("*.zst"))
