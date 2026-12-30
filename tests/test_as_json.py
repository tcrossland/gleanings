"""What ls and search print with --json."""

import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path
from unittest import mock

from gleanings.listing import as_name
from gleanings.summaries import Summary, fingerprint, store
from tests.support import OWN, SESSION, Sandbox, record

OTHER = "00000000-0000-0000-0000-000000000000"  # sorts before OWN, which must not matter
ODD = 'Sea "animals"\\ \x1b[1m\n\x07\x7f\x9b1m é \u202e' + " and more" * 50
DEEP = "/made/up/project/deep"


class JsonTest(Sandbox):
    def setUp(self) -> None:
        super().setUp()
        # Neither the width of a terminal nor the home folder may change anything.
        for change in (
            mock.patch.dict(os.environ, COLUMNS="40"),
            mock.patch.object(Path, "home", return_value=Path("/made")),
        ):
            change.start()
            self.addCleanup(change.stop)
        self.transcript(
            record("user", "a", "Which walrus?", cwd=DEEP),
            record("assistant", "bb", [{"type": "text", "text": "This walrus."}], cwd=DEEP),
            {"type": "custom-title", "customTitle": ODD, "sessionId": OWN},
        )
        self.pad(self.source / SESSION, 2300)
        self.transcript(
            record("user", "o", "one more walrus among many others " + "and more " * 50)
            | {"sessionId": OTHER, "cwd": "", "timestamp": "2026-02-01T00:00:00Z"},
            name=f"-elsewhere/{OTHER}.jsonl",
        )
        self.harvest()

    def summary(
        self,
        source: str = "USER: Which walrus?\n\nCLAUDE: This walrus.",
        headline: str = "Choose a \x1b walrus",
    ) -> None:
        summary = Summary(
            session=OWN,
            created="2026-03-01T00:00:00Z",
            model="made-up",
            source=fingerprint(source),
            goal="Choose\x1b one",
            outcome="Chosen",
            decisions=("Use pens", "Count twice"),
            undone=(),
            headline=headline,
        )
        store(self.copy().parent / f"{OWN}.summary.json", summary)
        self.harvest()

    def printed(self, *arguments: str, code: int = 0, err: str = "") -> list[dict]:
        found, out, problems = self.run_command(*arguments, "--json")
        self.assertEqual((found, problems), (code, err))
        self.assertTrue(out.isascii() and out.replace("\n", "").isprintable(), out)
        return json.loads(out)

    def test_listing(self) -> None:
        self.summary()
        first, second = self.printed("ls")
        self.assertEqual(
            first,
            {
                "id": OWN,
                "project": "/made/up/project",
                "directory": DEEP,
                "title": ODD,
                "headline": "Choose a \x1b walrus",
                "started": "2026-01-01T00:00:01.000Z",
                "ended": "2026-01-01T00:00:02.000Z",
                "size": 2300,
                "out_of_date": False,
                "summary": {
                    "created": "2026-03-01T00:00:00Z",
                    "model": "made-up",
                    "goal": "Choose\x1b one",
                    "outcome": "Chosen",
                    "decisions": ["Use pens", "Count twice"],
                    "undone": [],
                },
                "no_summary": None,
            },
        )
        self.assertEqual(
            second | {"size": None},
            {
                "id": OTHER,
                "project": "-elsewhere",
                "directory": None,
                "title": None,
                "headline": None,
                "started": "2026-02-01T00:00:00Z",
                "ended": "2026-02-01T00:00:00Z",
                "size": None,
                "out_of_date": None,
                "summary": None,
                "no_summary": "missing",
            },
        )

    def test_search_gives_the_same_and_an_extract(self) -> None:
        for summarised in (False, True):
            if summarised:
                self.summary()
            listed = {one["id"]: one for one in self.printed("ls")}
            found = self.printed("search", "walrus")
            self.assertEqual([one["id"] for one in found], [OWN, OTHER])  # best first
            for one in found:
                with self.subTest(one["id"], summarised=summarised):
                    self.assertIn("walrus", one.pop("extract"))
                    del listed[one["id"]]["summary"], listed[one["id"]]["no_summary"]
                    self.assertEqual(one, listed[one["id"]])

    def test_out_of_date(self) -> None:
        self.summary("something older")
        for arguments in (("ls",), ("search", "which")):
            self.assertIs(self.printed(*arguments)[0]["out_of_date"], True)

    def test_search_without_it_stays_printable_and_blames_only_a_headline(self) -> None:
        self.transcript(record("user", "toast", "Which toaster?", cwd="/made\x1b[1m/up"))
        self.harvest()
        for headline, marked in (("Toast", True), ("", False)):
            self.summary("something older", headline)
            _, out, _ = self.run_command("search", "toaster")
            self.assertNotIn("\x1b", out)
            self.assertIn("/made [1m/up", out)
            self.assertEqual("Headline out of date" in out, marked)

    def test_size_that_is_not_known(self) -> None:
        self.copy().write_bytes(b"damaged")
        for arguments in (("ls",), ("search", "which")):
            self.assertIsNone(self.printed(*arguments)[0]["size"])

    def test_options_still_choose(self) -> None:
        for command in (("ls",), ("search", "walrus")):
            found = self.printed(*command, "--since", "2026-01-15")
            self.assertEqual([one["id"] for one in found], [OTHER])

    def test_nothing_found_is_an_empty_array(self) -> None:
        for arguments in (("ls", "--project", "nowhere"), ("search", "toaster"), ("search", "?")):
            self.assertEqual(self.printed(*arguments, code=1), [])

    def test_problems_go_to_stderr_and_make_it_fail(self) -> None:
        path = self.copy().parent / f"{OWN}.summary.json"
        path.write_text("{}")
        _, _, err = self.run_command("ls")
        self.assertIn("summary not loaded", err)
        found = self.printed("ls", code=1, err=err.partition("\n\n")[0] + "\n")
        self.assertEqual([one["no_summary"] for one in found], ["unreadable", "missing"])
        self.assertEqual([one["summary"] for one in found], [None, None])

    def test_a_folder_that_cannot_be_read_could_hold_any_summary(self) -> None:
        folder = self.archive / "-made-up-other"
        folder.mkdir()
        folder.chmod(0)
        self.addCleanup(folder.chmod, 0o700)
        _, _, err = self.run_command("ls")
        found = self.printed("ls", code=1, err=err.partition("\n\n")[0] + "\n")
        self.assertEqual([one["no_summary"] for one in found], ["unreadable", "unreadable"])

    def session(self, digit: str, time: str, **others: object) -> str:
        """Add a session that ended at a time, and return its id."""
        id_ = f"{digit * 8}-0000-0000-0000-000000000000"
        fields = {"sessionId": id_, "timestamp": time, "cwd": "/made/zoo"} | others
        name = as_name(str(fields["cwd"]))
        self.transcript(
            record("user", f"message-{digit}", "a walrus", **fields), name=f"{name}/{id_}.jsonl"
        )
        return id_

    def test_every_session_is_there_in_the_order_of_plain_ls(self) -> None:
        nothing_said = self.session("7", "2025-12-02T00:00:00Z", isMeta=True)
        self.session("8", "2025-12-02T00:00:00Z")  # they ended together, so the id decides
        self.session("9", "2025-12-01T00:00:00Z")
        self.summary()  # of a session that ended after those and before the last
        found = self.printed("ls")
        lines = self.run_command("ls")[1].splitlines()
        self.assertEqual(len(found), 5)
        for one, line in zip(found, lines, strict=True):
            self.assertTrue(one["id"].startswith(line.split()[1]), (one["id"], line))
        self.assertEqual(
            [(one["id"], one["summary"]) for one in found if one["no_summary"] == "empty"],
            [(nothing_said, None)],
        )

    def test_a_worktree_belongs_to_its_project_in_both(self) -> None:
        self.session("8", "2025-12-02T00:00:00Z")
        worktree = self.session("9", "2025-12-03T00:00:00Z", cwd="/made/zoo/.claude/worktrees/x")
        # Claude Code's name for this one looks like a worktree's, but its directory tells.
        alike = self.session("7", "2025-12-04T00:00:00Z", cwd="/made/zoo/_claude/worktrees/y")
        self.harvest()
        for arguments in (("ls",), ("search", "walrus")):
            projects = {one["id"]: one["project"] for one in self.printed(*arguments)}
            self.assertEqual(projects[worktree], "/made/zoo")
            self.assertEqual(projects[alike], "/made/zoo/_claude/worktrees/y")

    def test_only_strays_is_an_empty_array(self) -> None:
        self.summary()
        with closing(sqlite3.connect(self.home / "gleanings.db")) as database, database:
            database.execute("DELETE FROM sessions")
        self.assertIn("1 more is for sessions not in the database", self.run_command("ls")[2])
        said = "1 summary is for sessions not in the database\n"
        self.assertEqual(self.printed("ls", code=1, err=said), [])

    def test_it_replaces_the_longer_formats(self) -> None:
        for long in ("-l", "-ll"):
            self.assertIn("not allowed with", self.refused("ls", long, "--json"))
