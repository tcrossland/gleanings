"""The commands' guards: where they refuse to run, and what they leave alone."""

import contextlib
import fcntl
import io
import pkgutil
import tomllib
import unittest
from pathlib import Path

from gleanings.cli import main, parse
from tests.support import SESSION, Sandbox, snapshot


class PackageTest(unittest.TestCase):
    def setUp(self) -> None:
        text = (Path(__file__).parent.parent / "pyproject.toml").read_text()
        self.project = tomllib.loads(text)["project"]

    def test_installed_command_runs_main(self) -> None:
        self.assertIs(pkgutil.resolve_name(self.project["scripts"]["gleanings"]), main)

    def test_nothing_else_is_installed(self) -> None:
        self.assertEqual(self.project["dependencies"], [])


class CommandTest(Sandbox):
    def test_unwritable_home_is_explained(self) -> None:
        self.home.mkdir(mode=0o500)
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit):
            main(["harvest", "--source", str(self.source), "--home", str(self.home)])
        self.assertIn("can't write to", err.getvalue())

    def test_archive_is_private(self) -> None:
        self.harvest()
        for path in [self.home, *self.home.rglob("*")]:
            self.assertEqual(path.stat().st_mode & 0o077, 0, path)

    def test_no_test_can_reach_the_real_folders(self) -> None:
        commands = ("harvest", "check", "status", "ls", "summarise", "rm x", "show x", "search x")
        for command in commands:
            _, options = parse(command.split())
            for folder in (options.home, getattr(options, "source", options.home)):
                with self.subTest(command=command, folder=folder):
                    self.assertIn(self.root, folder.parents)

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

    def test_source_is_untouched(self) -> None:
        before = snapshot(self.source)
        self.harvest()
        self.run_command("check")
        self.assertEqual(snapshot(self.source), before)
