"""How things stand: the last harvest, what isn't archived, and summaries."""

import os
import re
import sqlite3
import unittest
from contextlib import closing
from datetime import UTC, datetime, timedelta
from unittest import mock

from gleanings.status import ago, describe_harvest
from gleanings.summaries import Summary, fingerprint, store
from tests.support import OWN, SESSION, Sandbox, record, snapshot

NOW = datetime(2026, 1, 17, 9, 30, tzinfo=UTC)
NOTHING = (
    "Not archived: nothing is new or changed, going by sizes and times. "
    "`gleanings check` compares every byte."
)
OTHER = "22222222-2222-2222-2222-222222222222"
SIDE = f"-made-up-project/{OWN}/tool-results/a.txt"


class WordingTest(unittest.TestCase):
    def test_how_long_ago(self) -> None:
        for seconds, expected in (
            (-1, ""),
            (0, "just now"),
            (59, "just now"),
            (60, "1 minute ago"),
            (3599, "59 minutes ago"),
            (3600, "1 hour ago"),
            (86399, "23 hours ago"),
            (86400, "1 day ago"),
            (3 * 86400, "3 days ago"),
        ):
            with self.subTest(seconds):
                self.assertEqual(ago(NOW - timedelta(seconds=seconds), NOW), expected)

    def test_time_still_to_come_is_given_alone(self) -> None:
        then = NOW + timedelta(days=1)
        self.assertEqual(describe_harvest(then, NOW, True), "2026-01-18 09:30 UTC")


class StatusTest(Sandbox):
    def status(self, code: int = 0) -> tuple[list[str], str]:
        found, out, err = self.run_command("status")
        self.assertEqual(found, code, err)
        self.assertEqual(bool(err), bool(code), err)
        return out.splitlines(), err

    def summary(self, session: str, said: str) -> None:
        path = self.archive / "-made-up-project" / f"{session}.summary.json"
        store(
            path, Summary(session, "2026-03-01T00:00:00Z", "m", fingerprint(said), "g", "o", (), ())
        )

    def test_before_any_harvest(self) -> None:
        lines, _ = self.status()
        self.assertEqual(
            lines,
            [
                "Last harvest: none yet.",
                "Not archived: 1 new file, the oldest from 2023-11-14. Run `gleanings harvest`.",
                "Summaries: none yet.",
            ],
        )

    def test_after_a_harvest_nothing_is_waiting(self) -> None:
        self.write(SIDE, b"output")
        self.harvest()
        lines, _ = self.status()
        self.assertRegex(lines[0], r"^Last harvest: \d{4}-\d\d-\d\d \d\d:\d\d UTC, just now$")
        self.assertEqual(lines[1:], [NOTHING, "Summaries: there are no sessions to summarise yet."])

    def test_new_and_changed_files_are_what_harvest_copies(self) -> None:
        self.write(SIDE, b"output")
        self.write("-other/same-size.jsonl", b"a")
        self.write("-other/same-time.jsonl", b"a")
        self.harvest()
        times = os.stat(self.source / "-other/same-time.jsonl")
        self.write("-other/same-size.jsonl", b"b")
        longer = self.write("-other/same-time.jsonl", b"ab")
        os.utime(longer, ns=(times.st_atime_ns, times.st_mtime_ns))
        self.write("-other/new.jsonl", b"new")
        lines, _ = self.status()
        self.assertEqual(
            lines[1],
            "Not archived: 1 new file and 2 changed files, the oldest from 2023-11-14. "
            "Run `gleanings harvest`.",
        )
        out = self.harvest()
        self.assertEqual(sum(map(int, re.findall(r"(\d+) (?:copied|updated|rewritten)", out))), 3)
        self.assertEqual(self.status()[0][1], NOTHING)

    def test_oldest_is_the_one_left_longest(self) -> None:
        for name, day in (("a", 9), ("b", 3), ("c", 20)):
            time = datetime(2026, 1, day, 23, 59, tzinfo=UTC).timestamp()
            os.utime(self.write(f"-other/{name}.jsonl", b"x"), (time, time))
        self.harvest()
        for name in ("b", "c"):
            self.copy(f"-other/{name}.jsonl").unlink()
        self.assertIn("2 new files, the oldest from 2026-01-03.", self.status()[0][1])

    def test_copy_with_a_damaged_header_is_waiting(self) -> None:
        self.harvest()
        copy = self.copy()
        times = copy.stat()
        copy.write_bytes(b"not a copy")
        os.utime(copy, ns=(times.st_atime_ns, times.st_mtime_ns))
        self.assertIn(": 1 changed file, ", self.status()[0][1])

    def test_unreadable_file_is_not_taken_for_an_archived_one(self) -> None:
        self.harvest()
        path = self.source / SESSION
        path.chmod(0)
        self.addCleanup(path.chmod, 0o600)
        lines, err = self.status(1)
        self.assertEqual(err, f"unreadable (Permission denied): {SESSION}\n")
        self.assertTrue(
            lines[1].startswith(
                "Not archived: 1 thing that couldn't be checked, named above. Otherwise, nothing is"
            )
        )

    def test_unreadable_copy_is_not_blamed_on_the_transcript(self) -> None:
        self.harvest()
        folder = self.copy().parent
        folder.chmod(0)
        self.addCleanup(folder.chmod, 0o700)
        lines, err = self.status(1)
        self.assertIn(f"in the archive, unreadable (Permission denied): {SESSION}.zst\n", err)
        self.assertNotIn(f"unreadable (Permission denied): {SESSION}\n", err)
        self.assertIn("1 thing that couldn't be checked", lines[1])

    def test_unreadable_home_is_not_taken_for_an_empty_one(self) -> None:
        self.harvest()
        self.home.chmod(0)
        self.addCleanup(self.home.chmod, 0o700)
        lines, err = self.status(1)
        self.assertIn("the database can't be read: Permission denied\n", err)
        self.assertEqual(lines[0], "Last harvest: not known, as its record can't be read.")
        self.assertEqual(lines[2], "Summaries: not known, as the database can't be read.")

    def test_database_that_has_gone(self) -> None:
        self.harvest()
        (self.home / "gleanings.db").unlink()
        self.assertEqual(
            self.status()[0][2],
            "Summaries: not known, as there is no database. Run `gleanings harvest` to build it.",
        )

    def test_harvest_that_copied_nothing_does_not_count(self) -> None:
        self.archive.mkdir(parents=True)
        self.archive.chmod(0o500)
        self.addCleanup(self.archive.chmod, 0o700)
        code, out, _ = self.run_command("harvest")
        self.assertEqual((code, out.split(",")[0].strip()), (1, "1 failed"))
        self.assertFalse((self.home / "last-harvest").exists())

    def test_files_waiting_and_others_unreadable(self) -> None:
        (self.source / "-made-up-project/link.jsonl").symlink_to(self.source / SESSION)
        folder = self.source / "-shut"
        folder.mkdir(mode=0)
        self.addCleanup(folder.chmod, 0o700)
        lines, err = self.status(1)
        self.assertEqual(len(err.splitlines()), 2)
        self.assertIn(
            "2023-11-14, and 2 things that couldn't be checked, named above. Run", lines[1]
        )

    def test_empty_folder_does_not_pass(self) -> None:
        self.harvest()
        before = b"2026-01-14T09:30:00+00:00\n"
        (self.home / "last-harvest").write_bytes(before)
        (self.source / SESSION).unlink()
        lines, err = self.status(1)
        self.assertIn("no files found in", err)
        self.assertEqual(lines[1], "Not archived: not known, as there are no transcripts there.")
        self.assertEqual(self.run_command("harvest")[0], 1)
        self.assertEqual((self.home / "last-harvest").read_bytes(), before)

    def test_time_of_the_last_harvest_that_is_not_known(self) -> None:
        self.harvest()
        path = self.home / "last-harvest"
        unknown = "Last harvest: at a time that isn't known. The next one will record it."
        for contents in (b"", b"yesterday\n", b"\xff\xfe"):
            path.write_bytes(contents)
            with self.subTest(contents):
                self.assertEqual(self.status()[0][0], unknown)
        path.unlink()
        self.assertEqual(self.status()[0][0], unknown)
        path.mkdir()
        lines, err = self.status(1)
        self.assertEqual(lines[0], "Last harvest: not known, as its record can't be read.")
        self.assertIn("the time of the last harvest can't be read", err)

    def test_harvest_says_so_if_it_cannot_record_the_time(self) -> None:
        (self.home / "last-harvest" / "in the way").mkdir(parents=True)
        code, out, err = self.run_command("harvest")
        self.assertEqual(code, 1)
        self.assertIn("1 copied", out)
        self.assertIn("the time of this harvest wasn't recorded", err)
        self.assertEqual(list(self.home.glob(".last-harvest*")), [])

    def test_time_is_in_utc_wherever_it_was_written(self) -> None:
        self.harvest()
        (self.home / "last-harvest").write_text("2026-01-14T01:30:00+02:00\n")
        self.assertIn("Last harvest: 2026-01-13 23:30 UTC, ", self.status()[0][0])

    def test_summaries(self) -> None:
        for session in (OWN, OTHER):
            said = record("user", session, "hello", sessionId=session)
            self.transcript(said, name=f"-made-up-project/{session}.jsonl")
        empty = "33333333-3333-3333-3333-333333333333"
        silent = record("user", "m", "added", sessionId=empty, isMeta=True)
        self.transcript(silent, name=f"-made-up-project/{empty}.jsonl")
        self.harvest()
        self.assertEqual(self.status()[0][2], "Summaries: 0 of 2 sessions have one.")
        self.summary(OWN, "USER: hello")
        self.assertEqual(self.status()[0][2], "Summaries: 1 of 2 sessions have one.")
        self.summary(OTHER, "something else")
        self.assertEqual(
            self.status()[0][2], "Summaries: 2 of 2 sessions have one, and 1 is out of date."
        )

    def test_damaged_summary_is_reported(self) -> None:
        self.transcript(record("user", "a", "hello"))
        self.harvest()
        (self.archive / "-made-up-project" / f"{OWN}.summary.json").write_text("{")
        lines, err = self.status(1)
        self.assertIn("summary not loaded", err)
        self.assertEqual(lines[2], "Summaries: 0 of 1 session has one.")

    def test_database_that_cannot_be_read(self) -> None:
        self.harvest()
        path = self.home / "gleanings.db"
        with closing(sqlite3.connect(path)) as database:
            database.execute("PRAGMA user_version = 1")
        unknown = "Summaries: not known, as the database can't be read."
        lines, err = self.status(1)
        self.assertEqual((lines[1], lines[2]), (NOTHING, unknown))
        self.assertIn("run harvest to rebuild it", err)
        path.write_bytes(b"not a database" * 100)
        lines, err = self.status(1)
        self.assertEqual((lines[1], lines[2]), (NOTHING, unknown))
        self.assertIn("the database can't be read", err)

    def test_nothing_is_written(self) -> None:
        before = snapshot(self.root)
        self.status()
        self.assertEqual(snapshot(self.root), before)
        self.assertFalse(self.home.exists())
        self.harvest()
        self.write(SIDE, b"output")
        before = snapshot(self.root)
        self.status()
        self.assertEqual(snapshot(self.root), before)

    def test_control_characters_are_not_printed(self) -> None:
        (self.source / "red\x1b[31m").symlink_to(self.source)
        self.assertNotIn("\x1b", self.status(1)[1])

    def test_no_command_prints_the_same(self) -> None:
        user = self.root / "user"
        (user / ".claude").mkdir(parents=True)
        self.source.rename(user / ".claude/projects")
        self.source, self.home = user / ".claude/projects", user / ".local/share/gleanings"
        self.harvest()
        self.write(SIDE, b"output")
        with mock.patch.dict(os.environ, HOME=str(user)):
            expected = self.run_command("status")
            self.assertIn("1 new file", expected[1])
            with mock.patch.object(self, "with_folders", return_value=[]):
                self.assertEqual(self.run_command("status"), expected)
            with (
                mock.patch.object(self, "with_folders", return_value=None),
                mock.patch("sys.argv", ["gleanings"]) as given,
            ):
                self.assertEqual(self.run_command("status"), expected)
                given.append("check")
                self.assertNotEqual(self.run_command("check")[1], expected[1])
