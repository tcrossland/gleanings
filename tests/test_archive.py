"""Harvesting files into the archive, and checking it."""

import os
from unittest import mock

from gleanings import archive, copies
from tests.support import SESSION, Sandbox, snapshot


class ArchiveTest(Sandbox):
    def test_harvest_then_check_passes(self) -> None:
        self.write("-made-up-project/session/tool-results/a.txt", b"output")
        self.write("-made-up-project/session/empty.json", b"")
        self.assertIn("3 copied", self.harvest())
        self.assertEqual(self.run_command("check"), (0, "3 good\n", ""))

    def test_memory_is_left_out(self) -> None:
        self.write("-made-up-project/memory/note.md", b"note")
        self.write("-made-up-project/session/memory/kept.txt", b"not Claude's memory folder")
        self.write("-made-up-project/.DS_Store", b"x")
        files, problems = archive.find_files(self.source)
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
        old, compress = (self.source / SESSION).read_bytes(), copies.compress
        self.harvest()
        self.write(SESSION, old[:100])

        def then_restore(*arguments):
            result = compress(*arguments)
            self.write(SESSION, old)
            return result

        with mock.patch.object(copies, "compress", then_restore):
            self.assertIn("older copy kept", self.harvest())
        self.assertEqual(self.copies(), sorted([old, old[:100]]))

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
                mock.patch.object(copies.os, step, side_effect=KeyboardInterrupt),
                self.assertRaises(KeyboardInterrupt),
            ):
                copies.copy_file(self.source / SESSION, self.copy(), "stamp")
            self.assertEqual(self.copies(), [old])
            self.assertEqual(list(self.archive.rglob("*.tmp")), [])
        self.assertIn("1 updated", self.harvest())

    def test_bad_new_copy_is_not_used(self) -> None:
        with mock.patch.object(copies, "digest", return_value=b"wrong"):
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
        old, compress = path.read_bytes(), copies.compress

        def grow_first(*arguments):
            self.write(SESSION, old + b"more\n")
            return compress(*arguments)

        with mock.patch.object(copies, "compress", grow_first):
            self.harvest()
        self.assertEqual(self.copies(), [old])
        self.assertIn("1 updated", self.harvest())
