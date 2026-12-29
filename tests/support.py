"""What the tests share: made-up files in a temporary folder, and commands run on them."""

import contextlib
import fcntl
import hashlib
import io
import json
import os
import pty
import struct
import subprocess
import sys
import tempfile
import termios
import unittest
from pathlib import Path
from unittest import mock

from gleanings import archive, copies
from gleanings.cli import main

SESSION = "-made-up-project/11111111-1111-1111-1111-111111111111.jsonl"
OWN = "11111111-1111-1111-1111-111111111111"


def record(kind: str, uuid: str, content: object, **others: object) -> dict[str, object]:
    return {
        "type": kind,
        "uuid": uuid,
        "sessionId": OWN,
        "timestamp": f"2026-01-01T00:00:{len(uuid):02}.000Z",
        "cwd": "/made/up",
        "gitBranch": "main",
        "version": "9.9.9",
        "message": {"content": content},
    } | others


def call(uuid: str, name: str, **given: object) -> dict[str, object]:
    return record(
        "assistant",
        uuid,
        [{"type": "tool_use", "id": f"call-{uuid}", "name": name, "input": given}],
    )


def result(uuid: str, of: str, failed: bool) -> dict[str, object]:
    block = {"type": "tool_result", "tool_use_id": f"call-{of}", "is_error": failed}
    return record("user", uuid, [block | {"content": "made-up output"}])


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
        # So that a command that isn't given a folder can never reach the real ones.
        home = mock.patch.dict(os.environ, HOME=str(self.root / "nobody"))
        home.start()
        self.addCleanup(home.stop)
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

    def with_folders(self, command: str, *others: str) -> list[str]:
        folders = ["--home", str(self.home)]
        if command in ("harvest", "check", "summarise", "rm", "status"):
            folders += ["--source", str(self.source)]
        return [command, *folders, *others]

    def run_command(self, command: str, *others: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(self.with_folders(command, *others))
        return code, out.getvalue(), err.getvalue()

    def in_terminal(self, command: str, *others: str, **environment: str) -> str:
        """What a command prints in a terminal of 100 columns, where it has to succeed."""
        ours, theirs = pty.openpty()
        fcntl.ioctl(theirs, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 100, 0, 0))
        modes = termios.tcgetattr(theirs)
        modes[1] &= ~termios.OPOST  # or it adds carriage returns, and sometimes one too many
        termios.tcsetattr(theirs, termios.TCSANOW, modes)
        dropped = ("NO_COLOR", "COLUMNS")
        kept = {name: value for name, value in os.environ.items() if name not in dropped}
        ran = subprocess.Popen(
            [sys.executable, "-m", "gleanings", *self.with_folders(command, *others)],
            stdin=subprocess.DEVNULL,
            stdout=theirs,
            stderr=theirs,
            env=kept | {"TERM": "xterm-256color"} | environment,
        )
        os.close(theirs)
        out = b""
        with contextlib.suppress(OSError):  # which is how Linux says that the other end has closed
            while block := os.read(ours, 1 << 16):
                out += block
        os.close(ours)
        self.assertEqual(ran.wait(), 0, out)
        return out.decode()

    def refused(self, command: str, *others: str) -> str:
        """What a command says when it refuses to run."""
        out, err = io.StringIO(), io.StringIO()
        captured = contextlib.redirect_stdout(out), contextlib.redirect_stderr(err)
        with captured[0], captured[1], self.assertRaises(SystemExit) as stopped:
            main(self.with_folders(command, *others))
        self.assertEqual(stopped.exception.code, 2)
        return err.getvalue()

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

    def transcript(self, *records: object, name: str = SESSION) -> Path:
        return self.write(name, b"".join(json.dumps(item).encode() + b"\n" for item in records))

    def pad(self, path: Path, size: int) -> None:
        """Add a line that brings a transcript up to a size, if there is room for one."""
        contents, filler = path.read_bytes(), b'{"type":"mode"%s}\n'
        room = size - len(contents) - len(filler % b"")
        if room >= 0:
            self.write(str(path.relative_to(self.source)), contents + filler % (b" " * room))


# Notes how it was run, then prints what the test left for it, chosen by a word in the text.
STAND_IN = """#!{python}
import json, os, pathlib, sys
here = pathlib.Path(__file__).parent
text = sys.stdin.read()
run = dict(arguments=sys.argv[1:], text=text, folder=os.listdir(), environment=dict(os.environ))
(here / f"run-{{os.getpid()}}.json").write_text(json.dumps(run))
replies = json.loads((here / "replies.json").read_text())
print(next((reply for word, reply in replies.items() if word in text), "no reply for this"))
"""


def reply(text: str, failed: bool = False) -> str:
    return json.dumps({"is_error": failed, "total_cost_usd": 0.02, "result": text})


class WithClaude(Sandbox):
    """With a stand-in for the claude command, so that nothing is sent."""

    def setUp(self) -> None:
        super().setUp()
        self.tools = self.root / "tools"
        self.tools.mkdir()
        stand_in = self.tools / "claude"
        stand_in.write_text(STAND_IN.format(python=sys.executable))
        stand_in.chmod(0o755)
        change = mock.patch.dict(os.environ, PATH=str(self.tools))
        change.start()
        self.addCleanup(change.stop)

    def replies(self, **by_word: str) -> None:
        (self.tools / "replies.json").write_text(json.dumps(by_word))

    def runs(self) -> list[dict]:
        return [json.loads(path.read_text()) for path in self.tools.glob("run-*.json")]
