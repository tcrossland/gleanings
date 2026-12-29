"""Tests for gleanings, on made-up files in temporary folders."""

import contextlib
import fcntl
import hashlib
import io
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import gleanings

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
            code = gleanings.main([command, "--source", str(self.source), "--home", str(self.home)])
        return code, out.getvalue(), err.getvalue()

    def harvest(self) -> str:
        code, out, err = self.run_command("harvest")
        noted = [line for line in err.splitlines() if "not in the database" not in line]
        self.assertEqual((code, noted), (0, []))
        return out

    def copy(self, name: str = SESSION) -> Path:
        return gleanings.copy_path(self.archive, Path(name))

    def restored(self, path: Path) -> bytes:
        return b"".join(gleanings.read_copy(path))

    def copies(self) -> list[bytes]:
        return sorted(self.restored(path) for path in self.archive.rglob("*.zst"))


class ArchiveTest(Sandbox):
    def test_harvest_then_check_passes(self) -> None:
        self.write("-made-up-project/session/tool-results/a.txt", b"output")
        self.write("-made-up-project/session/empty.json", b"")
        self.assertIn("3 copied", self.harvest())
        self.assertEqual(self.run_command("check"), (0, "3 good\n", ""))

    def test_source_is_untouched(self) -> None:
        before = snapshot(self.source)
        self.harvest()
        self.run_command("check")
        self.assertEqual(snapshot(self.source), before)

    def test_memory_is_left_out(self) -> None:
        self.write("-made-up-project/memory/note.md", b"note")
        self.write("-made-up-project/session/memory/kept.txt", b"not Claude's memory folder")
        self.write("-made-up-project/.DS_Store", b"x")
        files, problems = gleanings.find_files(self.source)
        self.assertEqual(problems, [])
        self.assertEqual(
            [str(file) for file in files],
            [SESSION, "-made-up-project/session/memory/kept.txt"],
        )

    def test_files_directly_under_the_source_are_copied(self) -> None:
        self.write("top.jsonl", b"x")
        self.assertIn("2 copied", self.harvest())
        self.assertEqual(self.restored(self.copy("top.jsonl")), b"x")

    def test_other_kinds_of_file_are_reported(self) -> None:
        os.mkfifo(self.source / "-made-up-project/pipe")
        for command in ("harvest", "check"):
            code, _, err = self.run_command(command)
            self.assertEqual(code, 1)
            self.assertIn("not an ordinary file: -made-up-project/pipe\n", err)

    def test_symlink_in_the_archive_does_not_lead_into_the_source(self) -> None:
        before = snapshot(self.source)
        self.archive.mkdir(parents=True)
        (self.archive / "-made-up-project").symlink_to(self.source / "-made-up-project")
        code, _, err = self.run_command("harvest")
        self.assertEqual(code, 1)
        self.assertIn("reached through a symlink", err)
        self.assertEqual(snapshot(self.source), before)

    def test_unwritable_home_is_explained(self) -> None:
        self.home.mkdir(mode=0o500)
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit):
            gleanings.main(["harvest", "--source", str(self.source), "--home", str(self.home)])
        self.assertIn("can't write to", err.getvalue())

    def test_symlinks_are_reported(self) -> None:
        elsewhere = self.root / "elsewhere"
        elsewhere.mkdir()
        (elsewhere / "session.jsonl").write_bytes(b"x")
        (self.source / "-linked-project").symlink_to(elsewhere)
        (self.source / "-made-up-project/link.jsonl").symlink_to(self.source / SESSION)
        for command in ("harvest", "check"):
            code, _, err = self.run_command(command)
            self.assertEqual(code, 1)
            self.assertIn("symlink, not followed: -linked-project\n", err)
            self.assertIn("symlink, not followed: -made-up-project/link.jsonl\n", err)

    def test_unchanged_files_are_skipped(self) -> None:
        self.harvest()
        before = snapshot(self.archive)
        self.assertEqual(self.harvest(), "1 unchanged\n")
        self.assertEqual(snapshot(self.archive), before)

    def test_same_date_but_new_size_is_copied(self) -> None:
        path = self.source / SESSION
        found = path.stat()
        self.harvest()
        path.write_bytes(path.read_bytes() + b"more\n")
        os.utime(path, ns=(found.st_atime_ns, found.st_mtime_ns))
        self.assertIn("1 updated", self.harvest())

    def test_copy_longer_than_its_header_says_is_damaged(self) -> None:
        self.harvest()
        with self.copy().open("ab") as file:
            file.write(gleanings.zstd.compress(b"extra"))
        with self.assertRaises(gleanings.Damaged):
            self.restored(self.copy())

    def test_grown_file_replaces_its_copy(self) -> None:
        self.harvest()
        longer = (self.source / SESSION).read_bytes() + b"more\n"
        self.write(SESSION, longer)
        code, _, err = self.run_command("check")
        self.assertEqual((code, err), (1, f"grown since harvest: {SESSION}\n"))
        self.assertIn("1 updated", self.harvest())
        self.assertEqual(self.copies(), [longer])

    def test_changed_history_is_kept(self) -> None:
        old = (self.source / SESSION).read_bytes()
        changes = {
            "cut short": old[:100],
            "rewritten": b"new" + old,
            "same size": b"X" + old[1:],
        }
        for what, new in changes.items():
            with self.subTest(what):
                self.write(SESSION, old)
                self.home = self.root / what
                self.archive = self.home / "archive"
                self.harvest()
                self.write(SESSION, new)
                self.assertEqual(self.run_command("check")[0], 1)
                self.assertIn("older copy kept", self.harvest())
                self.assertEqual(self.copies(), sorted([old, new]))
                self.assertEqual(self.run_command("check")[0], 0)

    def test_short_read_does_not_replace_a_full_copy(self) -> None:
        old, compress = (self.source / SESSION).read_bytes(), gleanings.compress
        self.harvest()
        self.write(SESSION, old[:100])

        def then_restore(*arguments):
            result = compress(*arguments)
            self.write(SESSION, old)
            return result

        with mock.patch.object(gleanings, "compress", then_restore):
            self.assertIn("older copy kept", self.harvest())
        self.assertEqual(self.copies(), sorted([old, old[:100]]))

    def test_file_cut_short_while_read_is_reported(self) -> None:
        with (self.source / SESSION).open("rb") as file, self.assertRaisesRegex(OSError, "shorter"):
            gleanings.compress(file, 10**6, self.root / "copy")

    def test_damaged_copy_is_set_aside_and_named_as_such(self) -> None:
        self.harvest()
        whole = self.copy().read_bytes()
        broken = whole[:-6] + bytes([whole[-6] ^ 1]) + whole[-5:]
        self.copy().write_bytes(broken)
        longer = (self.source / SESSION).read_bytes() + b"more\n"
        self.write(SESSION, longer)
        self.assertIn("damaged copy set aside", self.harvest())
        self.assertEqual(self.restored(self.copy()), longer)
        (aside,) = self.archive.rglob("*.damaged-*.zst")
        self.assertEqual(aside.read_bytes(), broken)
        code, out, err = self.run_command("check")
        self.assertEqual((code, out), (1, "1 good\n"))
        self.assertTrue(err.startswith("damaged copy, set aside by harvest: "), err)
        aside.unlink()
        self.assertEqual(self.run_command("check")[0], 0)

    def test_two_rewrites_in_one_second_keep_both(self) -> None:
        versions = [b"first", b"second", b"third"]
        for version in versions:
            self.write(SESSION, version)
            gleanings.copy_file(self.source / SESSION, self.copy(), "20260101T000000")
        self.assertEqual(self.copies(), sorted(versions))

    def test_deleted_file_stays_in_the_archive(self) -> None:
        old = (self.source / SESSION).read_bytes()
        self.write("-made-up-project/other.jsonl", b"other")
        self.harvest()
        (self.source / SESSION).unlink()
        self.harvest()
        self.assertEqual(self.restored(self.copy()), old)
        code, out, _ = self.run_command("check")
        self.assertEqual(code, 0)
        self.assertIn("1 kept after the original went", out)

    def test_check_finds_missing_and_damaged_copies(self) -> None:
        self.write("-made-up-project/gone.jsonl", b"gone" * 100)
        self.harvest()
        (self.source / "-made-up-project/gone.jsonl").unlink()
        self.write("-made-up-project/new.jsonl", b"new")
        for name in (SESSION, "-made-up-project/gone.jsonl"):
            copy = self.copy(name)
            whole = copy.read_bytes()
            for what, broken in {
                "cut short": whole[:-3],
                "empty": b"",
                "altered": whole[:-6] + bytes([whole[-6] ^ 1]) + whole[-5:],
            }.items():
                with self.subTest(what, name=name):
                    copy.write_bytes(broken)
                    code, _, err = self.run_command("check")
                    self.assertEqual(code, 1)
                    self.assertRegex(err, rf"damaged copy .*: {name}")
                    self.assertIn("no copy: -made-up-project/new.jsonl", err)
            copy.write_bytes(whole)

    def test_check_does_not_trust_size_and_date(self) -> None:
        path = self.source / SESSION
        self.harvest()
        found = path.stat()
        path.write_bytes(b"X" + path.read_bytes()[1:])
        os.utime(path, ns=(found.st_atime_ns, found.st_mtime_ns))
        self.assertEqual(self.run_command("check")[2], f"differs: {SESSION}\n")

    def test_interrupted_copy_leaves_nothing_behind(self) -> None:
        old = (self.source / SESSION).read_bytes()
        self.harvest()
        self.write(SESSION, old + b"more\n")
        for step in ("fsync", "utime", "replace"):
            with (
                self.subTest(step),
                mock.patch.object(gleanings.os, step, side_effect=KeyboardInterrupt),
                self.assertRaises(KeyboardInterrupt),
            ):
                gleanings.copy_file(self.source / SESSION, self.copy(), "stamp")
            self.assertEqual(self.copies(), [old])
            self.assertEqual(list(self.archive.rglob("*.tmp")), [])
        self.assertIn("1 updated", self.harvest())

    def test_bad_new_copy_is_not_used(self) -> None:
        with mock.patch.object(gleanings, "digest", return_value=b"wrong"):
            code, _, err = self.run_command("harvest")
        self.assertEqual(code, 1)
        self.assertIn("doesn't match what was read", err)
        self.assertEqual(list(self.archive.rglob("*.zst")), [])

    def test_unreadable_file_is_reported_and_the_rest_copied(self) -> None:
        bad = self.write("-made-up-project/bad.jsonl", b"bad")
        bad.chmod(0)
        code, out, err = self.run_command("harvest")
        self.assertEqual(code, 1)
        self.assertIn("failed: -made-up-project/bad.jsonl", err)
        self.assertIn("1 copied", out)
        self.assertIn("unreadable (Permission denied)", self.run_command("check")[2])

    def test_unreadable_folder_is_reported(self) -> None:
        folder = self.write("-closed/session.jsonl", b"x").parent
        self.addCleanup(folder.chmod, 0o700)
        for mode in (0o000, 0o600):  # can't be listed; can be listed but not entered
            folder.chmod(mode)
            for command in ("harvest", "check"):
                with self.subTest(command, mode=oct(mode)):
                    code, _, err = self.run_command(command)
                    self.assertEqual(code, 1)
                    self.assertIn("unreadable (Permission denied)", err)

    def test_unreadable_archive_folder_is_reported(self) -> None:
        self.write("-other/session.jsonl", b"x")
        self.harvest()
        (self.source / "-other/session.jsonl").unlink()
        folder = self.archive / "-other"
        folder.chmod(0)
        self.addCleanup(folder.chmod, 0o700)
        code, _, err = self.run_command("check")
        self.assertEqual(code, 1)
        self.assertIn("in the archive, unreadable (Permission denied)", err)

    def test_file_that_grows_while_read_is_not_marked_current(self) -> None:
        path = self.source / SESSION
        old, compress = path.read_bytes(), gleanings.compress

        def grow_first(*arguments):
            self.write(SESSION, old + b"more\n")
            return compress(*arguments)

        with mock.patch.object(gleanings, "compress", grow_first):
            self.harvest()
        self.assertEqual(self.copies(), [old])
        self.assertIn("1 updated", self.harvest())

    def test_archive_is_private(self) -> None:
        self.harvest()
        for path in [self.home, *self.home.rglob("*")]:
            self.assertEqual(path.stat().st_mode & 0o077, 0, path)

    def test_only_one_harvest_at_a_time(self) -> None:
        self.harvest()
        with (self.home / ".lock").open("w") as lock, self.assertRaises(SystemExit):
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.run_command("harvest")

    def test_archive_and_source_must_be_apart(self) -> None:
        for home in (self.source, self.source / "inside", self.root):
            self.home = home
            with self.subTest(home), self.assertRaises(SystemExit):
                self.run_command("harvest")
        self.assertEqual(list(self.source.iterdir()), [self.source / "-made-up-project"])

    def test_source_spelt_in_another_case_is_still_the_source(self) -> None:
        other = self.root / "PROJECTS"
        if not other.exists():
            self.skipTest("this file system tells upper case from lower")
        self.home = other / "home"
        with self.assertRaises(SystemExit):
            self.run_command("harvest")
        self.assertFalse(self.home.exists())

    def test_empty_source_does_not_pass(self) -> None:
        (self.source / SESSION).unlink()
        self.assertEqual(self.run_command("check")[0], 1)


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


class DatabaseTest(Sandbox):
    def transcript(self, *records: object, name: str = SESSION) -> None:
        self.write(name, b"".join(json.dumps(item).encode() + b"\n" for item in records))

    def rows(self, query: str) -> list[tuple]:
        with contextlib.closing(sqlite3.connect(self.home / "gleanings.db")) as database:
            return database.execute(query).fetchall()

    def everything(self) -> list[list[tuple]]:
        tables = "files", "sessions", "messages", "calls", "passages", "passages_index"
        return [self.rows(f"SELECT * FROM {table} ORDER BY 1") for table in tables]

    def test_what_is_kept(self) -> None:
        self.transcript(
            record("user", "a", "a prompt", origin={"kind": "human"}),
            record("assistant", "bb", [{"type": "thinking", "thinking": "hidden"}]),
            record("assistant", "ccc", [{"type": "text", "text": "a reply"}]),
            call("dddd", "Bash", command="make test"),
            result("eeeee", "dddd", True),
            call("ffffff", "Read", file_path="/made/up/file"),
            record("user", "ggggggg", "added by Claude Code", isMeta=True),
            {"type": "ai-title", "aiTitle": "Suggested", "sessionId": OWN},
            {"type": "custom-title", "customTitle": "Chosen", "sessionId": OWN},
            {"type": "ai-title", "aiTitle": "Suggested again", "sessionId": OWN},
            {"type": "cost-state", "totalCostUSD": 1, "sessionId": OWN},
            {"type": "cost-state", "totalCostUSD": 2.5, "sessionId": OWN},
        )
        self.assertIn("1 loaded into the database", self.harvest())
        self.assertEqual(
            self.rows("SELECT uuid, role, origin, text FROM messages ORDER BY uuid"),
            [
                ("a", "user", "human", "a prompt"),
                ("bb", "assistant", None, None),
                ("ccc", "assistant", None, "a reply"),
                ("dddd", "assistant", None, None),
                ("eeeee", "user", None, None),
                ("ffffff", "assistant", None, None),
                ("ggggggg", "user", "meta", "added by Claude Code"),
            ],
        )
        self.assertEqual(
            self.rows("SELECT tool, command, path, failed FROM calls ORDER BY time"),
            [("Bash", "make test", None, 1), ("Read", None, "/made/up/file", None)],
        )
        times = "2026-01-01T00:00:01.000Z", "2026-01-01T00:00:07.000Z"
        self.assertEqual(
            self.rows("SELECT * FROM sessions"),
            [(OWN, "-made-up-project", "/made/up", "main", "Chosen", *times, 2.5)],
        )

    def test_prompt_sent_while_claude_was_working_is_kept(self) -> None:
        queued = {"type": "queued_command", "prompt": "also this", "origin": {"kind": "human"}}
        self.transcript(record("attachment", "a", None, attachment=queued))
        self.harvest()
        self.assertEqual(
            self.rows("SELECT role, origin, text FROM messages"), [("user", "human", "also this")]
        )

    def test_index_finds_messages_and_commands(self) -> None:
        self.transcript(
            record("user", "a", "find the walrus"), call("bb", "Bash", command="ls otter")
        )
        self.harvest()
        found = """SELECT p.text FROM passages_index JOIN passages p ON p.id = passages_index.rowid
            WHERE passages_index MATCH """
        self.assertEqual(self.rows(f"{found} 'walrus'"), [("find the walrus",)])
        self.assertEqual(self.rows(f"{found} 'otter'"), [("ls otter",)])

    def test_growing_session_matches_a_rebuild(self) -> None:
        first = record("user", "a", "one"), call("bb", "Bash", command="make")
        self.transcript(*first)
        self.harvest()
        self.assertEqual(self.rows("SELECT failed FROM calls"), [(None,)])
        self.transcript(*first, result("ccc", "bb", False), record("user", "dddd", "two"))
        self.assertIn("1 loaded", self.harvest())
        self.assertEqual(self.rows("SELECT failed FROM calls"), [(0,)])
        self.assertNotIn("loaded", self.harvest())
        query = """SELECT m.uuid, m.text, s.ended FROM messages m JOIN sessions s
            ON s.id = m.session ORDER BY 1"""
        grown = self.rows(query)
        (self.home / "gleanings.db").unlink()
        self.harvest()
        self.assertEqual(self.rows(query), grown)
        rebuilt = self.everything()
        (self.home / "gleanings.db").unlink()
        self.harvest()
        self.assertEqual(self.everything(), rebuilt)

    def test_history_outlives_its_transcript(self) -> None:
        self.transcript(record("user", "a", "the first history"))
        self.harvest()
        self.transcript(record("user", "bb", "rewritten"))
        self.harvest()
        (self.source / SESSION).unlink()
        self.write("-other/x.txt", b"x")
        for _ in range(2):
            self.harvest()
            self.assertEqual(
                self.rows("SELECT text FROM messages ORDER BY uuid"),
                [("the first history",), ("rewritten",)],
            )
            (self.home / "gleanings.db").unlink()

    def test_records_in_several_transcripts_are_kept_once(self) -> None:
        shared = record("user", "a", "shared")
        self.transcript(shared, {"type": "cost-state", "totalCostUSD": 3, "sessionId": OWN})
        fork = "22222222-2222-2222-2222-222222222222"
        self.transcript(
            shared | {"sessionId": fork},
            record("user", "bb", "only in the fork", sessionId=fork),
            name=f"-made-up-project/{fork}.jsonl",
        )
        # The same session, continued from another folder.
        self.transcript(
            shared,
            record("user", "ccc", "continued"),
            {"type": "cost-state", "totalCostUSD": 4, "sessionId": OWN},
            name=f"-moved/{OWN}.jsonl",
        )
        self.harvest()
        self.assertEqual(
            self.rows("SELECT session, text FROM messages ORDER BY uuid"),
            [(OWN, "shared"), (fork, "only in the fork"), (OWN, "continued")],
        )
        self.assertEqual(
            self.rows("SELECT id, project, cost FROM sessions ORDER BY id"),
            [(OWN, "-moved", 4), (fork, "-made-up-project", None)],
        )

    def test_subagent_text_belongs_to_its_parent(self) -> None:
        self.transcript(record("user", "a", "prompt"))
        self.transcript(
            record("assistant", "bb", [{"type": "text", "text": "x"}], agentId="z", cwd="/else"),
            name=f"-made-up-project/{OWN}/subagents/agent-z.jsonl",
        )
        self.harvest()
        self.assertEqual(
            self.rows("SELECT session, agent FROM messages ORDER BY uuid"),
            [(OWN, None), (OWN, "z")],
        )
        self.assertEqual(self.rows("SELECT directory FROM sessions"), [("/made/up",)])

    def test_unrecognised_lines_are_reported(self) -> None:
        self.transcript(
            record("user", "a", [{"type": "text", "text": "kept"}, {"type": "hologram"}]),
            {"type": "invented"},
            {"type": "invented"},
            {"type": "assistant", "message": "not as expected"},
            ["not a record"],
        )
        with (self.source / SESSION).open("ab") as file:
            file.write(b'{"type":"user","mess')
        code, _, err = self.run_command("harvest")
        self.assertEqual(code, 0)
        for what in (
            'block type "hologram", Claude Code 9.9.9: 1',
            'record type "invented", Claude Code 9.9.9: 2',
            'record of type "assistant" in an unfamiliar form, Claude Code 9.9.9: 1',
            'record of type "None" in an unfamiliar form, Claude Code 9.9.9: 1',
            "line that isn't valid JSON, Claude Code 9.9.9: 1",
        ):
            self.assertIn(f"archived, but not in the database: {what}\n", err)
        self.assertEqual(self.rows("SELECT text FROM messages"), [("kept",)])
        self.assertEqual(self.run_command("check")[0], 0)

    def test_credentials_are_not_in_the_database_file(self) -> None:
        # Put together here, so that no scanner takes this file to hold real ones.
        body = "Q7" * 40
        secrets = [
            "sk-" + "ant-api03-" + body,
            "sk-" + "proj-" + body,
            "AKIA" + body[:16],
            "ghp" + "_" + body[:36],
            "github" + "_pat_" + body,
            "glpat" + "-" + body[:20],
            "xoxb" + "-" + body,
            "hooks.slack.com" + "/services/T0/B0/" + body[:24],
            "AIza" + body[:35],
            "ya29" + "." + body,
            "sk" + "_live_" + body[:24],
            "npm" + "_" + body[:36],
            "pypi" + "-" + body,
            "hf" + "_" + body[:34],
            "dop" + "_v1_" + "a7" * 32,
            "SG" + "." + body[:22] + "." + body[:43],
            "eyJ" + body + ".eyJ" + body + "." + body,
            "-----BEGIN " + "RSA PRIVATE KEY-----\n" + body + "\n-----END RSA PRIVATE KEY-----",
        ]
        named = [
            ("cut short: ", "-----BEGIN " + "PRIVATE KEY-----\n" + body, ". And more"),
            ("postgres://someone:", "swordfish", "@host/db"),
            ("Authorization: Bearer ", "Zx9" * 10, ""),
            ("API_TOKEN=", "Zx9" * 6, ""),
            ('"client_secret": "', "Zx9" * 6, '"'),
        ]
        for n, (before, secret, after) in enumerate(
            [("use ", secret, " now") for secret in secrets] + named
        ):
            with self.subTest(before=before, n=n):
                text = before + secret + after
                self.transcript(
                    record("user", f"a{n}", text, cwd=text, gitBranch=text),
                    call(f"b{n}", "Bash", command=text, file_path=text),
                    {"type": "custom-title", "customTitle": text, "sessionId": OWN},
                )
                self.harvest()
                stored = (self.home / "gleanings.db").read_bytes().lower()
                part = secret.split("\n")[1 if "\n" in secret else 0]
                self.assertNotIn(part.lower().encode(), stored)
                self.assertNotIn(part[-12:].lower().encode(), stored)
                expected = before + "[masked]" + after
                (found,) = self.rows(f"SELECT text FROM messages WHERE uuid = 'a{n}'")
                self.assertEqual(found, (expected,))

    def test_ordinary_text_is_not_masked(self) -> None:
        for text in (
            "max_tokens: 1000000000000",
            "token = read_token_from(path)",
            "git clone git@github.com:someone/something.git",
            "https://example.com:8080/a@b",
            "the secret: be patient and disciplined",
            "task-management-and-other-long-names",
            "https://example.com/funds/some-global-bond-factsheet-2026.pdf",
            "commit 0123456789abcdef0123456789abcdef01234567",
        ):
            self.assertEqual(gleanings.mask(text), text)

    def test_text_that_is_not_valid_unicode_is_stored(self) -> None:
        self.write(SESSION, json.dumps(record("user", "a", "half \ud83d")).encode())
        self.harvest()
        self.assertEqual(self.rows("SELECT text FROM messages"), [("half ?",)])

    def test_damaged_copy_is_reported_and_the_rest_loaded(self) -> None:
        other = "-made-up-project/22222222-2222-2222-2222-222222222222.jsonl"
        self.transcript(record("user", "a", "x" * 1000))
        self.transcript(record("user", "bb", "whole"), name=other)
        self.harvest()
        (self.home / "gleanings.db").unlink()
        whole, modified = self.copy().read_bytes(), self.copy().stat().st_mtime_ns
        self.copy().write_bytes(whole[:-6] + bytes([whole[-6] ^ 1]) + whole[-5:])
        os.utime(self.copy(), ns=(modified, modified))
        code, _, err = self.run_command("harvest")
        self.assertEqual(code, 1)
        self.assertIn(f"not loaded into the database: {SESSION}.zst", err)
        self.assertEqual(self.rows("SELECT text FROM messages"), [("whole",)])

    def test_database_of_another_version_is_rebuilt(self) -> None:
        self.transcript(record("user", "a", "text"))
        self.harvest()
        before = self.everything()
        with mock.patch.object(gleanings, "SCHEMA_VERSION", gleanings.SCHEMA_VERSION + 1):
            self.assertIn("1 loaded", self.harvest())
        self.assertEqual(self.everything(), before)

    def test_unusable_database_does_not_stop_the_archive(self) -> None:
        self.home.mkdir()
        (self.home / "gleanings.db").write_bytes(b"not a database, " * 100)
        code, out, err = self.run_command("harvest")
        self.assertEqual(code, 1)
        self.assertIn("1 copied", out)
        self.assertIn("the database wasn't updated", err)

    def test_database_is_private(self) -> None:
        self.harvest()
        self.assertEqual((self.home / "gleanings.db").stat().st_mode & 0o077, 0)


if __name__ == "__main__":
    unittest.main()
