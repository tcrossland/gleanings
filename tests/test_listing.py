"""What the list command shows, and how."""

import json
import os
import subprocess
import sys
from pathlib import Path
from unittest import mock

from gleanings.listing import home_project
from gleanings.summaries import Summary, fingerprint, store
from tests.support import Sandbox, record, snapshot

FIRST, SECOND, THIRD = (f"{n}0000000-0000-0000-0000-000000000000" for n in (3, 2, 1))


class ListingTest(Sandbox):
    def setUp(self) -> None:
        super().setUp()
        change = mock.patch.dict(os.environ, COLUMNS="100")
        change.start()
        self.addCleanup(change.stop)

    def session(
        self, id_: str, day: str, folder: str = "/made/zoo", said: str = "", project: str = ""
    ) -> str:
        """Add a session that ended on a day, and return the name of its project."""
        name = project or "".join(c if c.isalnum() else "-" for c in folder)
        self.transcript(
            record(
                "user",
                f"message-{id_}",
                said or f"about {id_}",
                sessionId=id_,
                cwd=folder,
                timestamp=f"{day}T23:59:59.500Z",
            ),
            {"type": "custom-title", "customTitle": f"Title {id_[0]}", "sessionId": id_},
            name=f"{name}/{id_}.jsonl",
        )
        return name

    def summary(self, id_: str, project: str, said: str = "", **others: object) -> Path:
        path = self.archive / project / f"{id_}.summary.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        fields = {
            "session": id_,
            "created": "2026-03-01T00:00:00Z",
            "model": "made-up",
            "source": fingerprint(f"USER: {said or f'about {id_}'}"),
            "goal": "Count walruses.",
            "outcome": "Forty.",
            "decisions": ("Use pens", "Count twice"),
            "undone": ("Count otters",),
        }
        store(path, Summary(**fields | others))
        return path

    def both(self, id_: str, day: str, folder: str = "/made/zoo", **others: str) -> Path:
        return self.summary(id_, self.session(id_, day, folder, **others))

    def listed(self, *arguments: str) -> str:
        code, out, err = self.run_command("list", *arguments)
        self.assertEqual((code, err), (0, ""))
        return out

    def test_listing(self) -> None:
        self.both(FIRST, "2026-01-01")
        self.both(SECOND, "2026-01-02")
        self.harvest()
        before = snapshot(self.home)
        entry = (
            "2026-01-0{}  Title {}\n    {}\n    Goal: Count walruses.\n    Outcome: Forty.\n"
            "    Decisions: 2, left undone: 1\n\n"
        )
        self.assertEqual(
            self.listed(),
            "/made/zoo: 2 summaries, 2026-01-01 to 2026-01-02\n\n"
            + entry.format(1, 3, FIRST)
            + entry.format(2, 2, SECOND)
            + "2 summaries. Every matching session has one.\n",
        )
        self.assertEqual(snapshot(self.home), before)

    def test_full_gives_the_lists(self) -> None:
        self.both(FIRST, "2026-01-01")
        self.harvest()
        out = self.listed("--full")
        self.assertIn(
            "    Decisions:\n    - Use pens\n    - Count twice\n"
            "    Left undone:\n    - Count otters\n",
            out,
        )
        self.assertNotIn("Decisions: 2", out)

    def test_filters_go_by_the_day_a_session_ended_and_include_both_ends(self) -> None:
        self.both(FIRST, "2026-01-01")
        self.both(SECOND, "2026-01-02", "/made/shop")
        self.both(THIRD, "2026-01-03")
        self.harvest()
        for arguments, expected in (
            (("--since", "2026-01-02"), {SECOND, THIRD}),
            (("--until", "2026-01-02"), {FIRST, SECOND}),
            (("--since", "2026-01-02", "--until", "2026-01-02"), {SECOND}),
            (("--project", "ZOO"), {FIRST, THIRD}),
        ):
            with self.subTest(arguments):
                out = self.listed(*arguments)
                self.assertEqual({id_ for id_ in (FIRST, SECOND, THIRD) if id_ in out}, expected)

    def test_project_used_last_comes_last(self) -> None:
        self.both(FIRST, "2026-01-01", "/made/zoo")
        self.both(SECOND, "2026-01-02", "/made/shop")
        self.both(THIRD, "2026-01-03", "/made/zoo")
        self.harvest()
        headings = [line for line in self.listed().splitlines() if line.startswith("/")]
        self.assertEqual(
            headings,
            [
                "/made/shop: 1 summary, 2026-01-02",
                "/made/zoo: 2 summaries, 2026-01-01 to 2026-01-03",
            ],
        )

    def test_worktrees_are_listed_under_their_project(self) -> None:
        self.both(FIRST, "2026-01-01", "/made/zoo")
        self.both(SECOND, "2026-01-02", "/made/zoo/.claude/worktrees/big-cats")
        self.harvest()
        self.assertIn("/made/zoo: 2 summaries", self.listed())

    def test_folder_comes_from_another_session_if_this_one_ended_elsewhere(self) -> None:
        self.both(FIRST, "2026-01-01", "/somewhere/else", project="-made-zoo")
        self.harvest()
        self.assertIn("-made-zoo: 1 summary", self.listed())
        self.session(SECOND, "2026-01-02", "/made/zoo/docs", project="-made-zoo")
        self.harvest()
        self.assertIn("/made/zoo: 1 summary", self.listed())

    def test_home_project(self) -> None:
        tree = "-made-my-zoo--claude-worktrees-cats"
        for project, directory, expected in (
            ("-made-my-zoo", "/made/my.zoo/docs", ("-made-my-zoo", "/made/my.zoo")),
            (tree, "/made/my.zoo/.claude/worktrees/cats/a", ("-made-my-zoo", "/made/my.zoo")),
            (tree, "/elsewhere", ("-made-my-zoo", "")),
            ("-made-my-zoo", "", ("-made-my-zoo", "")),
        ):
            with self.subTest(project=project, directory=directory):
                self.assertEqual(home_project(project, directory), expected)

    def test_sessions_without_a_summary_are_counted(self) -> None:
        self.both(FIRST, "2026-01-01")
        self.session(SECOND, "2026-01-02")
        self.harvest()
        self.assertTrue(self.listed().endswith("\n1 summary. 1 matching session has none.\n"))
        self.transcript(
            record("user", "meta", "added", isMeta=True, sessionId=THIRD),
            name=f"-made-zoo/{THIRD}.jsonl",
        )
        self.harvest()
        self.assertIn("1 matching session had nothing to summarise.", self.listed())

    def test_nothing_to_list(self) -> None:
        self.session(FIRST, "2026-01-01")
        self.harvest()
        self.assertEqual(
            self.run_command("list")[:2], (1, "0 summaries. 1 matching session has none.\n")
        )
        self.assertEqual(
            self.run_command("list", "--project", "aquarium")[:2], (1, "nothing found\n")
        )

    def test_out_of_date_summary_says_so(self) -> None:
        self.both(FIRST, "2026-01-01")
        self.harvest()
        self.assertNotIn("Out of date", self.listed())
        self.session(FIRST, "2026-01-01", said="something more")
        self.summary(FIRST, "-made-zoo", said="what was said before")
        self.harvest()
        self.assertIn("    Out of date: the session has gone on since.\n", self.listed())

    def test_damaged_summary_is_reported_if_its_session_matches(self) -> None:
        self.both(FIRST, "2026-01-01")
        damaged = self.both(SECOND, "2026-01-02", "/made/shop")
        self.harvest()
        damaged.write_text(json.dumps({"goal": "only"}))
        code, out, err = self.run_command("list")
        self.assertEqual(code, 1)
        self.assertIn(SECOND, err)
        self.assertIn(FIRST, out)
        self.assertIn("1 matching session has none", out)
        self.listed("--project", "zoo")  # which reports nothing

    def test_long_text_is_wrapped_and_names_stay_whole(self) -> None:
        project = self.session(FIRST, "2026-01-01")
        name = "a-very-long/" * 12
        self.summary(FIRST, project, goal=f"{'word ' * 40}{name}\x1b[31m")
        self.harvest()
        out = self.listed()
        self.assertIn(f"      {name}", out)
        self.assertNotIn("\x1b", out)
        self.assertTrue(all(len(line) <= 100 for line in out.splitlines() if name not in line))
        with mock.patch.dict(os.environ, COLUMNS="60"):
            self.assertTrue(
                all(len(line) <= 60 for line in self.listed().splitlines() if name not in line)
            )

    def test_reader_that_stops_early_is_not_an_error(self) -> None:
        project = self.session(FIRST, "2026-01-01")
        self.summary(FIRST, project, goal="word " * 100_000)
        self.harvest()
        command = [sys.executable, "-m", "gleanings", "list", "--home", str(self.home)]
        with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as running:
            running.stdout.readline()
            running.stdout.close()
            self.assertEqual(running.stderr.read(), b"")
