"""Deleting a session with rm, and all that it must leave alone. A stand-in plays claude."""

import contextlib
import fcntl
import io
import json
import os
import re
import sqlite3
import subprocess
import sys
from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from unittest import mock

from gleanings import claude, database, removing
from gleanings.summaries import Summary, store
from tests.support import OWN, SESSION, Sandbox, call, record, snapshot

OTHER = "22222222-2222-2222-2222-222222222222"
PROJECT = SESSION.partition("/")[0]
STAND_IN = """#!{python}
import pathlib, sys
if sys.argv[1:] != ["agents", "--json"]:
    sys.exit("not understood")
print((pathlib.Path(__file__).parent / "running.json").read_text())
"""


class RemovingTest(Sandbox):
    def setUp(self) -> None:
        super().setUp()
        self.tools = self.root / "tools"
        self.tools.mkdir()
        self.stand_in = self.tools / "claude"
        self.stand_in.write_text(STAND_IN.format(python=sys.executable))
        self.stand_in.chmod(0o755)
        change = mock.patch.dict(os.environ, PATH=str(self.tools), CLAUDE_CONFIG_DIR=str(self.root))
        change.start()
        self.addCleanup(change.stop)
        self.running(OTHER)
        self.history = self.root / "file-history"
        self.session(OWN)
        self.session(OTHER)
        self.harvest()

    def running(self, *ids: str) -> None:
        self.says(json.dumps([{"sessionId": id_, "status": "idle"} for id_ in ids]))

    def says(self, answer: str) -> None:
        (self.tools / "running.json").write_text(answer)

    def session(self, id_: str, project: str = PROJECT) -> None:
        """Add a session with one of everything that Claude Code keeps for it."""
        said = record("user", f"message-{id_}", f"walrus of {id_}", sessionId=id_)
        self.transcript(said, name=f"{project}/{id_}.jsonl")
        aside = record("assistant", f"aside-{id_}", "aside", sessionId=id_, agentId="helper")
        self.transcript(aside, name=f"{project}/{id_}/subagents/agent-a.jsonl")
        self.write(f"{project}/{id_}/tool-results/b.txt", b"output")
        self.write(f"{project}/{id_}.desktop-released.json", b"{}")
        kept = self.history / id_ / "0123@v1"
        kept.parent.mkdir(parents=True, exist_ok=True)
        kept.write_text("an old file")

    def summary(self, id_: str = OWN, **others: object) -> Path:
        path = self.archive / PROJECT / f"{id_}.summary.json"
        fields = {"session": id_, "created": "2026-03-01T00:00:00Z", "model": "made-up"}
        texts = {"source": "", "goal": "Count.", "outcome": "Forty.", "headline": "Count them"}
        store(path, Summary(**fields | texts | {"decisions": (), "undone": ()} | others))
        return path

    def rm(self, *arguments: str) -> tuple[int, str, str]:
        return self.run_command("rm", *arguments)

    def removed(self, *arguments: str) -> str:
        code, out, err = self.rm(*arguments, "--yes")
        self.assertEqual((code, err), (0, ""))
        return out

    def removed_without_a_database(self, *arguments: str) -> None:
        code, _, err = self.rm(*arguments, "--yes")
        self.assertEqual(code, 0)
        self.assertRegex(err, r"\Athe database can't say more about them: no database at .*\n\Z")

    def rows(self, query: str) -> list[tuple]:
        with closing(sqlite3.connect(self.home / "gleanings.db")) as opened:
            return opened.execute(query).fetchall()

    def files(self) -> dict[str, tuple[int, int, str]]:
        """All files in all three places, but for what rm makes again and the lock."""
        ours = ("home/gleanings.db", "home/.lock", "home/.summarising")
        return {
            name: state
            for name, state in snapshot(self.root).items()
            if (self.root / name).is_file() and name not in ours
        }

    def test_without_yes_it_only_lists(self) -> None:
        self.summary()
        self.harvest()
        before = snapshot(self.root)
        code, out, err = self.rm(OWN[:4])
        self.assertEqual((code, err), (0, ""))
        for expected in (
            f"\n\n2026-01-01  Count them\n    {OWN}\n    {self.history}: 1 file, 11 B\n",
            f"    {self.source / PROJECT}: 4 files, ",
            f"    {self.archive / PROJECT}: 5 files, ",
            f"    prompts typed in a terminal, in {self.root / 'history.jsonl'}\n",
            "\nNothing has been deleted. Add --yes to go ahead",
        ):
            with self.subTest(expected):
                self.assertIn(expected, out)
        self.assertEqual(snapshot(self.root), before)

    def test_only_what_is_named_after_the_session_goes(self) -> None:
        self.session(OWN, "-moved")
        self.write(f"{PROJECT}/{OWN}-more.jsonl", b"{}\n")
        self.write(f"{PROJECT}/x{OWN}.jsonl", b"{}\n")
        self.write(f"{PROJECT}/memory/{OWN}.md", b"a note that names it")
        self.write(f"{OWN}.jsonl", b"{}\n")  # directly under the folder, which harvest allows
        self.harvest()
        kept = {name: state for name, state in self.files().items() if OWN not in name}
        kept |= {
            name: state
            for name, state in self.files().items()
            if any(part in name for part in (f"{OWN}-more", f"x{OWN}", "memory"))
        }
        self.summary()
        folder = self.archive / PROJECT
        for name in (
            f"{OWN}.jsonl.20260101T000000.zst",
            f"{OWN}.jsonl.damaged-20260101T000000.zst",
            f".{OWN}.jsonl.zst.tmp",  # left when a harvest was killed
        ):
            (folder / name).write_bytes(b"old")
        out = self.removed(OWN)
        self.assertIn("\nDeleting 1 session, then building the database again.\n", out)
        self.assertEqual(self.files(), kept)
        self.assertRegex(
            out, r"\n1 session deleted, \d+ files deleted, \d+ loaded into the database\n$"
        )
        self.assertFalse(list(self.root.rglob(f"*{OWN}")))  # nor any folder

    def test_it_stays_gone(self) -> None:
        self.assertIn(OWN, self.run_command("search", "walrus")[1])
        self.removed(OWN)
        for _ in range(2):
            found = self.run_command("search", "walrus")[1]
            self.assertNotIn(OWN, found)
            self.assertIn(OTHER, found)
            self.assertNotIn(OWN.encode(), (self.home / "gleanings.db").read_bytes())
            self.harvest()
        self.assertEqual(self.run_command("check")[0], 0)
        self.assertIn("no files of such a session", self.refused("rm", OWN, "--yes"))

    def test_fork_keeps_what_it_shared(self) -> None:
        shared = record("user", "a", "shared")
        self.transcript(shared)
        self.harvest()
        made_from = [{"type": "claude_code_session", "via": "fork", "id": OWN}]
        self.transcript(
            {"type": "derived-from", "sessionId": OTHER, "sessions": made_from},
            shared | {"sessionId": OTHER},
            name=f"{PROJECT}/{OTHER}.jsonl",
        )
        self.harvest()
        query = "SELECT session FROM messages WHERE text = 'shared'"
        self.assertEqual(self.rows(query), [(OWN,)])
        for one, related in ((OWN, OTHER), (OTHER, OWN)):
            self.assertIn(f"shares with these stays in them: {related}\n", self.rm(one)[1])
        self.assertNotIn("shares with", self.rm(OWN, OTHER)[1])
        self.removed(OWN)
        self.assertEqual(self.rows(query), [(OTHER,)])

    def test_sessions_that_are_only_in_one_place(self) -> None:
        unharvested, expired, left = (OWN.replace("1", n) for n in "345")
        self.session(expired)
        self.harvest()
        for name in (f"{expired}.jsonl", f"{expired}.desktop-released.json"):
            (self.source / PROJECT / name).unlink()
        self.session(unharvested)
        (self.history / left).mkdir()
        for id_ in (unharvested, expired, left):
            with self.subTest(id_):
                self.removed(id_[:8])
                self.assertFalse(list(self.root.rglob(f"*{id_}*")))

    def test_without_an_archive_none_is_made(self) -> None:
        self.home = self.root / "another"
        self.assertIn(f"Nothing is archived in {self.home / 'archive'}.", self.rm(OWN)[1])
        self.removed_without_a_database(OWN)
        self.assertEqual({path.name for path in self.home.iterdir()}, {".lock", ".summarising"})

    def test_database_that_cannot_be_read_does_not_stop_it(self) -> None:
        (self.home / "gleanings.db").write_bytes(b"not a database" * 100)
        code, _, err = self.rm(OWN, "--yes")
        self.assertEqual(code, 0)
        self.assertIn("the database can't say more about them", err)
        self.assertEqual(self.rows("SELECT id FROM sessions"), [(OTHER,)])

    def test_cut_off_at_any_step_it_can_be_run_again(self) -> None:
        delete, steps = removing.delete, 0
        with mock.patch("gleanings.removing.delete", side_effect=delete) as counted:
            self.removed(OWN)
            steps = counted.call_count
        self.assertGreater(steps, 6)
        for last in range(steps):
            self.session(OWN)
            self.harvest()
            effects = [mock.DEFAULT] * last + [KeyboardInterrupt]
            cut = mock.patch("gleanings.removing.delete", side_effect=effects, wraps=delete)
            with self.subTest(last), cut, self.assertRaises(KeyboardInterrupt):
                self.rm(OWN, "--yes")
            with self.subTest(last):
                self.assertFalse((self.home / "gleanings.db").exists())
                self.removed_without_a_database(OWN)
                self.assertFalse(list(self.root.rglob(f"*{OWN}*")))
        self.session(OWN)
        self.harvest()
        cut = mock.patch("gleanings.database.rebuild", side_effect=KeyboardInterrupt)
        with cut, self.assertRaises(KeyboardInterrupt):
            self.rm(OWN, "--yes")
        self.harvest()
        self.assertEqual(self.rows("SELECT id FROM sessions"), [(OTHER,)])

    def test_transcript_goes_last_of_claude_codes_files_and_copies_after_it(self) -> None:
        self.session(OWN, "-moved")
        with mock.patch("gleanings.removing.delete", wraps=removing.delete) as deleted:
            self.removed(OWN)
        order = [call.args[0] for call in deleted.call_args_list]
        kinds = [
            "history"
            if self.history in path.parents
            else "copy"
            if self.archive in path.parents
            else "transcript"
            if path.suffix == ".jsonl"
            else "beside"
            for path in order
        ]
        self.assertEqual(kinds[:7], ["history", *["beside"] * 4, *["transcript"] * 2])
        self.assertEqual(set(kinds[7:]), {"copy"})

    def test_archive_is_left_when_claude_codes_files_cannot_be_deleted(self) -> None:
        before = {name for name in self.files() if name.startswith("home/")}
        closed = self.source / PROJECT
        closed.chmod(0o500)
        self.addCleanup(closed.chmod, 0o700)
        code, _, err = self.rm(OWN, "--yes")
        self.assertEqual(code, 1)
        self.assertIn("not everything was deleted: ", err)
        self.assertIn("Permission denied", err)
        self.assertEqual({name for name in self.files() if name.startswith("home/")}, before)
        self.assertEqual(self.rows("SELECT count(*) FROM sessions"), [(2,)])
        closed.chmod(0o700)
        self.removed(OWN)

    def test_nothing_goes_if_the_database_cannot(self) -> None:
        (self.home / ".summarising").touch()  # or it would be refused for want of this
        before = self.files()
        self.home.chmod(0o500)
        self.addCleanup(self.home.chmod, 0o700)
        code, _, err = self.rm(OWN, "--yes")
        self.assertEqual(code, 1)
        self.assertIn("nothing was deleted", err)
        self.assertEqual(self.files(), before)

    def test_leftovers_of_the_database_go_too(self) -> None:
        names = [f"gleanings.db{end}" for end in ("-journal", ".new", ".new-journal")]
        for name in names:
            (self.home / name).write_text("walrus")
        database.discard(self.home / "gleanings.db")
        self.assertEqual({path.name for path in self.home.glob("gleanings.db*")}, set())

    def answering(self, answers: str, *arguments: str) -> tuple[int, str]:
        with mock.patch("sys.stdin", io.StringIO(answers)):
            code, out, err = self.rm("-i", *arguments)
        self.assertEqual(err, "")
        return code, out

    def test_several_at_once(self) -> None:
        self.running()
        third = OWN.replace("1", "3")
        self.session(third)
        self.harvest()
        out = self.rm(OTHER[:4], OWN, OTHER)[1]
        self.assertLess(out.index(f"    {OTHER}\n"), out.index(f"    {OWN}\n"))
        self.assertEqual(out.count(f"    {OTHER}\n"), 1)
        self.assertRegex(out, r"\n2 sessions in 1 project: 18 files, ")
        with mock.patch("gleanings.database.rebuild", wraps=database.rebuild) as rebuilt:
            self.removed(OTHER[:4], OWN)
        self.assertEqual(rebuilt.call_count, 1)
        self.assertEqual(self.rows("SELECT id FROM sessions"), [(third,)])

    def test_nothing_goes_if_any_id_is_wrong(self) -> None:
        self.running()
        self.assert_refused("no files of such a session: 3333, 4444", OWN, "3333", OTHER, "4444")

    def resumed(self, id_: str, project: str, *others: str) -> None:
        """Add a session that was made from others."""
        made_from = [{"type": "claude_code_session", "via": "fork", "id": one} for one in others]
        self.transcript(
            {"type": "derived-from", "sessionId": id_, "sessions": made_from},
            record("user", f"message-{id_}", f"walrus of {id_}", sessionId=id_),
            name=f"{project}/{id_}.jsonl",
        )

    def test_sessions_are_listed_by_project(self) -> None:
        one, two, three = (OWN.replace("1", n) for n in "345")
        for id_, folder in ((one, "/made/zoo"), (two, "/other/zoo"), (three, "/made/zoo")):
            said = record("user", f"message-{id_}", "walrus", sessionId=id_, cwd=folder)
            self.transcript(said, name=f"{folder.replace('/', '-')}/{id_}.jsonl")
        self.harvest()
        out = self.rm(one, two, three)[1]
        found = re.findall(
            r"^(/\S+): (\d sessions?), (\d files)|^    ([0-9a-f-]{36})$", out, re.MULTILINE
        )
        self.assertEqual(
            found,
            [
                ("/made/zoo", "2 sessions", "4 files", ""),
                ("", "", "", one),
                ("", "", "", three),
                ("/other/zoo", "1 session", "2 files", ""),
                ("", "", "", two),
            ],
        )
        self.assertIn("\n3 sessions in 2 projects: 6 files, ", out)
        self.assertNotIn("0 files", out)

    def test_sessions_that_a_whole_project_shares_text_with_are_named_once(self) -> None:
        one, two, three = (OWN.replace("1", n) for n in "345")
        self.resumed(one, "-made-zoo", OWN)
        self.resumed(two, "-made-zoo", OWN)
        self.resumed(three, "-made-shop", OWN, OTHER)
        self.harvest()
        out = self.rm(one, two, three)[1]
        shared = f"    Text they share with these stays in them: {OWN}\n"
        self.assertEqual(out.count("Text they share"), 1)
        self.assertLess(out.index(shared), out.index(f"    {one}\n"))
        self.assertIn(f"    Text it shares with these stays in them: {OWN}, {OTHER}\n", out)
        self.assertEqual(out.count("Text it shares"), 1)
        self.resumed(two, "-made-zoo", OWN, OTHER)
        self.harvest()
        out = self.rm(one, two)[1]
        self.assertNotIn("Text they share", out)
        self.assertEqual(out.count("Text it shares"), 2)

    def test_folders_without_files_are_not_listed(self) -> None:
        empty = OWN.replace("1", "3")
        (self.history / empty).mkdir()
        self.assertIn(f"\n{empty}\n    only empty folders\n", self.rm(empty)[1])
        (self.history / OWN / "0123@v1").unlink()
        self.assertNotIn("file-history", self.rm(OWN)[1])

    def test_f_is_short_for_yes(self) -> None:
        self.assertEqual(self.rm("-f", OWN)[0], 0)
        self.assertEqual(self.rows("SELECT id FROM sessions"), [(OTHER,)])
        self.running(OTHER)
        self.assertIn("in use", self.refused("rm", "-f", OTHER))
        for both in (("-i", "-f"), ("-i", "--yes"), ("-if",)):
            self.assertIn("not allowed with", self.refused("rm", OTHER, *both))

    def test_asking_about_each(self) -> None:
        self.running()
        before = snapshot(self.source), snapshot(self.archive), snapshot(self.history)
        for answers in ("n\nno\n", "\n\n", "yep\nall of them\n", "q\n", "QUIT\n"):
            with self.subTest(answers):
                code, out = self.answering(answers, OWN, OTHER)
                self.assertEqual(code, 0)
                self.assertTrue(
                    out.endswith("\nNothing has been deleted: all 2 sessions were kept.\n")
                )
        self.assertEqual(
            (snapshot(self.source), snapshot(self.archive), snapshot(self.history)), before
        )
        code, out = self.answering("n\nY\n", OWN, OTHER)
        self.assertEqual(code, 0)
        self.assertIn("\nDeleting 1 session and keeping 1, then building", out)
        self.assertRegex(out, r"\n1 session deleted, \d+ files deleted, ")
        self.assertEqual(self.rows("SELECT id FROM sessions"), [(OWN,)])
        self.assertTrue((self.source / SESSION).exists())
        self.assertFalse(list(self.root.rglob(f"*{OTHER}*")))

    def test_one_session_is_deleted_only_by_yes(self) -> None:
        self.running()
        for answer in ("a", "all", "q", "", "n"):
            with self.subTest(answer):
                code, out = self.answering(f"{answer}\n", OWN, OWN[:4])
                self.assertEqual(code, 0)
                self.assertEqual(out.count(f"Delete {OWN[:8]}? [y/N] "), 1)
                self.assertTrue(out.endswith("\nNothing has been deleted: the session was kept.\n"))
        self.assertIn("1 session deleted", self.answering(" YES \n", OWN)[1])

    def test_what_each_answer_chooses(self) -> None:
        groups = (removing.Group("one", ("a1", "a2", "a3")), removing.Group("two", ("b1", "b2")))
        for answers, expected in (
            ("nnnnn", ""),
            ("yyyyy", "a1 a2 a3 b1 b2"),
            ("ynyny", "a1 a3 b2"),
            ("ann", "a1 a2 a3"),
            ("nann", "a2 a3"),
            ("nnann", "a3"),
            ("nnna", "b1 b2"),
            ("aa", "a1 a2 a3 b1 b2"),
            ("aq", "a1 a2 a3"),
            ("q", ""),
            ("yq", "a1"),
            ("ynnyq", "a1 b1"),
            (["", "Y", "yes", "all", "?"], ""),  # which are for whoever asks to make sense of
        ):
            left = iter(answers)
            with self.subTest(answers):
                self.assertEqual(
                    removing.agreed(groups, lambda *_, left=left: next(left)),
                    tuple(expected.split()),
                )
                self.assertEqual(list(left), [])

    def test_all_stops_at_the_end_of_the_project(self) -> None:
        first, last = self.zoo()
        third = OWN.replace("1", "5")
        self.session(third, "-made-Zoo")  # ends before the others
        self.harvest()
        kept = {name: state for name, state in self.files().items() if first not in name}
        kept = {name: state for name, state in kept.items() if last not in name}
        code, out = self.answering("n\na\nn\nq\n", third, first, last, OWN, OTHER)
        self.assertEqual(code, 0)
        asked = re.findall(r"^Delete (\w{8}) \((\d) of 5\)\? \[y/N/a/q\] ", out, re.MULTILINE)
        expected = [(third, "1"), (first, "2"), (OWN, "4"), (OTHER, "5")]
        self.assertEqual(asked, [(id_[:8], at) for id_, at in expected])
        self.assertIn("\nDeleting 2 sessions and keeping 3, then building", out)
        self.assertEqual(self.files(), kept)

    def test_quitting_keeps_the_answers_before_it(self) -> None:
        first, last = self.zoo()
        self.answering("y\nq\n", first, last, OWN, OTHER)
        self.assertEqual(
            self.rows("SELECT id FROM sessions ORDER BY id"), [(OWN,), (OTHER,), (last,)]
        )

    def test_details_come_just_before_the_question(self) -> None:
        self.zoo()
        self.summary(headline="Count \x1b[31m them")
        self.harvest()
        out = self.answering("n\n" * 4, "--project", "made")[1]
        self.assertNotIn("\x1b", out)
        start, *parts = re.split(r"(?<=\[y/N/a/q\] )", out)
        shown = [start, *parts[:-1]]
        ids = [OWN, OTHER, *self.zoo()]
        self.assertEqual(len(shown), 4)
        for part, id_ in zip(shown, ids, strict=True):
            details = f"\n    {id_}\n    {self.history}: 1 file, 11 B\n    {self.source}"
            self.assertEqual(part.count(details), 1)
            self.assertTrue(part.splitlines()[-1].startswith(f"Delete {id_[:8]} ("))
            self.assertFalse([one for one in ids if one != id_ and f"    {one}\n" in part])
        self.assertIn("\n    2026-01-01  11111111  Count [31m them\n    2026-01-01  2222", start)
        self.assertIn("\n-made-Zoo: 2 sessions, 18 files, ", shown[2])
        self.assertIn(f"\n    2026-01-03  {ids[3][:8]}  (no title)\n", shown[2])
        self.assertNotIn("sessions, ", shown[1] + shown[3])
        self.assertLess(start.index("Not deleted:"), start.index("y deletes the session"))

    def test_related_sessions_are_named_though_they_are_asked_about(self) -> None:
        self.running()
        self.resumed(OTHER, PROJECT, OWN)
        self.harvest()
        self.assertNotIn("Text it shares", self.rm(OWN, OTHER)[1])
        out = self.answering("n\nn\n", OWN, OTHER)[1]
        self.assertIn(f"Text it shares with these stays only if you keep them: {OTHER}\n", out)
        self.assertIn(f"Text it shares with these stays in them: {OWN}\n", out)
        out = self.answering("y\nn\n", OWN, OTHER)[1]
        self.assertEqual(out.count("Text it shares"), 1)  # none stays in one that is to go

    def test_related_sessions_of_a_project_are_named_by_what_was_answered(self) -> None:
        self.running()
        one, two = (OWN.replace("1", n) for n in "34")
        self.resumed(one, "-made-zoo", OWN, OTHER)
        self.resumed(two, "-made-zoo", OWN, OTHER)
        self.harvest()
        text = "    Text they share with these stays"
        out = self.answering("n\nn\nn\nn\n", one, two, OWN, OTHER)[1]
        self.assertEqual(out.count(f"{text} only if you keep them: {OWN}, {OTHER}\n"), 1)
        out = self.answering("y\nn\nn\nn\n", OWN, OTHER, one, two)[1]
        self.assertEqual(out.count(f"{text} in them: {OTHER}\n"), 1)
        self.assertNotIn("if you keep them: 1111", out.partition("-made-zoo: ")[2])

    def test_sessions_related_to_only_some_of_a_project_are_named_before_all(self) -> None:
        self.running()
        one, two, fork = (OWN.replace("1", n) for n in "345")
        self.session(one, "-made-zoo")
        self.resumed(two, "-made-zoo", one)
        self.resumed(fork, "-made-shop", two)
        self.harvest()
        text = "    Text some of them share with these stays"
        out = self.answering("n\nn\n", one, two)[1]
        first = out.partition("[y/N/a/q] ")[0]
        self.assertIn(f"{text} in them: {fork}\n", first)  # but not one that "all" would delete
        self.assertEqual(out.count("some of them"), 1)
        out = self.answering("n\nn\nn\n", one, two, fork)[1]
        self.assertIn(f"{text} only if you keep them: {fork}\n", out)
        out = self.answering("y\na\n", fork, one, two)[1]
        self.assertNotIn("some of them", out)

    def test_sessions_that_were_kept_are_named_again_before_all(self) -> None:
        self.running()
        one, two, three, four = (OWN.replace("1", n) for n in "3456")
        for id_ in (one, two, four):
            self.session(id_, "-made-zoo")
        self.resumed(three, "-made-zoo", one)
        self.harvest()
        text = f"    Text some of the rest share with these stays in them: {one}\n"
        out = self.answering("n\nn\nn\nn\n", one, two, three, four)[1]
        self.assertEqual(out.count("some of the rest"), 1)
        self.assertTrue(out.partition(text)[2].startswith(f"Delete {two[:8]} (2 of 4)"))
        self.assertNotIn("some of the rest", self.answering("y\na\n", one, two, three, four)[1])

    def test_a_name_that_stands_for_two_folders_is_two_projects(self) -> None:
        self.running()
        one, two = (OWN.replace("1", n) for n in "34")
        for id_, folder in ((one, "/made/my.zoo"), (two, "/made/my-zoo")):
            said = record("user", f"message-{id_}", "walrus", sessionId=id_, cwd=folder)
            self.transcript(said, name=f"-made-my-zoo/{id_}.jsonl")
        self.harvest()
        out = self.answering("a\nn\n", one, two)[1]
        self.assertTrue(out.startswith("2 sessions in 2 projects: "))
        self.assertIn("\n/made/my.zoo: 1 session, ", out)
        self.assertIn("\nDeleting 1 session and keeping 1, ", out)
        self.assertTrue(list(self.source.rglob(f"{two}.jsonl")))

    def test_ids_that_start_alike_are_told_apart_when_asking(self) -> None:
        self.running()
        one, two = (f"{OWN[:-1]}{end}" for end in "23")
        self.session(one, "-made-zoo")
        self.session(two, "-made-zoo")
        self.harvest()
        out = self.answering("n\nn\n", one, two)[1]
        for id_ in (one, two):
            self.assertIn(f"\nDelete {id_} (", out)
            self.assertIn(f"\n    2026-01-01  {id_}  (no title)\n", out)

    def test_many_related_sessions_are_named_once_and_counted(self) -> None:
        self.running()
        one, two = (OWN.replace("1", n) for n in "34")
        others = [f"{OWN[:-1]}{end}" for end in "2345678"]
        for id_ in others:
            self.session(id_, "-made-shop")
        self.resumed(one, "-made-zoo", *others)
        self.resumed(two, "-made-zoo", *others)
        self.harvest()
        out = self.answering("n\nn\n", one, two)[1]
        self.assertIn(f"these stays in them: {', '.join(others[:5])} and 2 more\n", out)
        self.assertEqual(out.count("with these stays"), 1)

    def test_opening_says_how_many_the_database_lacks(self) -> None:
        self.running()
        self.session(OWN.replace("1", "3"), "-made-zoo")  # not harvested
        out = self.rm(OWN, OWN.replace("1", "3"))[1]
        self.assertRegex(out, r"\n2 sessions, 1 of them not in the database: \d+ files, ")

    def test_interrupted_at_a_question_nothing_is_deleted(self) -> None:
        self.running()
        before = self.files()
        for answers in ([], ["y"]):
            given = [*answers, KeyboardInterrupt]
            with self.subTest(answers), mock.patch("builtins.input", side_effect=given):
                code, out, err = self.rm("-i", OWN, OTHER)
                self.assertEqual((code, err), (130, ""))
                self.assertTrue(out.endswith("\n\nNothing has been deleted.\n"))
                self.assertEqual(self.files(), before)

    def test_input_that_ends_keeps_the_rest(self) -> None:
        self.running()
        for answers, last, left in (("", OWN, {OWN, OTHER}), ("y\n", OTHER, {OTHER})):
            with self.subTest(answers), mock.patch("sys.stdin", io.StringIO(answers)):
                code, _, err = self.rm("-i", OWN, OTHER)
                self.assertEqual(code, 0)
                self.assertRegex(
                    err,
                    rf"\AThe input ended before an answer about {last}, .* yes to still go\. .* -o\.\n\Z",
                )
                self.assertEqual({id_ for (id_,) in self.rows("SELECT id FROM sessions")}, left)

    def test_closed_input_or_output_is_refused(self) -> None:
        before = self.files()
        for closed in ("<&-", ">&-"):
            command = [sys.executable, "-m", "gleanings", *self.with_folders("rm", "-i", OWN)]
            with self.subTest(closed):
                ran = subprocess.run(
                    ["/bin/sh", "-c", f'exec "$@" {closed}', "sh", *command],
                    check=False,
                    capture_output=True,
                )
                self.assertEqual(ran.returncode, 2)
                self.assertIn(b"-i can't ask anything", ran.stderr)
                self.assertNotIn(b"Traceback", ran.stderr)
        self.assertEqual(self.files(), before)

    def test_session_opened_while_it_was_asking_is_refused(self) -> None:
        def answer(_: str) -> str:
            self.running(OWN)
            return "y"

        self.running()
        before = self.files()
        with mock.patch("builtins.input", answer):
            self.assertIn("in use, so nothing was deleted", self.refused("rm", "-i", OWN))
        self.assertEqual(
            {name for name in self.files() if "running" not in name},
            {name for name in before if "running" not in name},
        )

    def test_in_use_is_said_before_anything_is_asked(self) -> None:
        with mock.patch("builtins.input", side_effect=AssertionError):
            self.assertIn("in use", self.refused("rm", "-i", OWN, OTHER))

    def test_asking_without_a_database(self) -> None:
        self.running()
        (self.home / "gleanings.db").unlink()
        before = self.files()
        with mock.patch("sys.stdin", io.StringIO("a\nall\n")):  # they may be of several projects
            out = self.rm("-i", OWN, OTHER)[1]
        self.assertEqual(self.files(), before)
        self.assertEqual(out.count("[y/N/q] "), 2)
        self.assertTrue(out.startswith("2 sessions, not in the database: 18 files, "))
        self.assertIn(f"\nnot in the database: 2 sessions, 18 files, 2.0 kB\n    {OWN}\n", out)
        self.assertIn(f"\n{OTHER}\n    {self.history}: 1 file", out)

    def zoo(self) -> tuple[str, str]:
        """Add two sessions of a project, the first to end being the last by id."""
        self.running()
        first, last = (OWN.replace("1", n) for n in "43")
        for id_, time in ((first, "2026-01-02T00:00:00Z"), (last, "2026-01-03T00:00:00Z")):
            self.session(id_, "-made-Zoo")
            said = record("user", f"later-{id_}", "bye", sessionId=id_, timestamp=time)
            self.transcript(said, name=f"-made-Zoo/{id_}.jsonl")
        self.harvest()
        return first, last

    def test_project_chooses_the_sessions_that_ls_lists(self) -> None:
        first, last = self.zoo()
        before = snapshot(self.root)
        for part, expected in (
            ("zoo", [first, last]),
            ("made-zoo/", [first, last]),
            ("project", [OWN, OTHER]),
            ("made/up", [OWN, OTHER, first, last]),  # the directory that they ran in
        ):
            with self.subTest(part):
                listed = self.run_command("ls", "--project", part)[1].splitlines()
                code, out, err = self.rm("--project", part)
                self.assertEqual((code, err), (0, ""))
                found = re.findall(r"^    ([0-9a-f-]{36})$", out, re.MULTILINE)
                self.assertEqual(found, expected)
                self.assertEqual([line.split()[1] for line in listed], [id_[:8] for id_ in found])
                self.assertIn("\nNothing has been deleted. Add --yes to go ahead", out)
        self.assertEqual(snapshot(self.root), before)

    def test_only_the_sessions_of_the_project_go(self) -> None:
        chosen = self.zoo()
        kept = {
            name: state
            for name, state in self.files().items()
            if not any(id_ in name for id_ in chosen)
        }
        self.removed("--project", "zoo")
        self.assertEqual(self.files(), kept)
        self.assertEqual(self.rows("SELECT id FROM sessions ORDER BY id"), [(OWN,), (OTHER,)])

    def test_asking_about_each_session_of_a_project(self) -> None:
        first, last = self.zoo()
        code, out = self.answering("n\ny\n", "--project", "zoo")
        self.assertEqual(code, 0)
        self.assertLess(
            out.index(f"Delete {first[:8]} (1 of 2)"), out.index(f"Delete {last[:8]} (")
        )
        self.assertEqual(out.count("[y/N/a/q] "), 2)
        self.assertEqual(
            self.rows("SELECT id FROM sessions ORDER BY id"), [(OWN,), (OTHER,), (first,)]
        )
        self.assertTrue((self.source / "-made-Zoo" / f"{first}.jsonl").exists())
        self.assertFalse(list(self.root.rglob(f"*{last}*")))

    def test_projects_that_are_refused(self) -> None:
        for arguments, expected in (
            ((), "say which sessions: give their ids, --project, --since or --until"),
            (("--project", "zoo", OWN), "either ids, or --project, --since and --until, not both"),
            (("--project", "", OWN), "either ids, or --project, --since and --until, not both"),
            (("--since", "2026-01-01", OWN), "either ids, or --project, --since and"),
            (("--until", "2026-01-01", OWN), "either ids, or --project, --since and"),
            (("--since", "0001-01-01", "--until", "9999-12-31"), "say which sessions: "),
            (("--since", "2026-01-02", "--until", "2026-01-01"), "is later than --until"),
            (("--project", "", "--until", "2026-01-01"), "--project '' has no letter or digit"),
            (("--until", "2025-12-31"), "no session to delete matches --until 2025-12-31"),
            (
                ("--project", "aquarium", "--since", "2026-01-01"),
                "no session to delete matches --project aquarium --since 2026-01-01",
            ),
            (("--until", "2026-01-01"), f"in use, so nothing was deleted: {OTHER}. "),
            (("--project", ""), "--project '' has no letter or digit in it"),
            *(
                ((f"--project={part}",), "has no letter or digit in it")
                for part in ("/", " ", " //", ".", "..", "./", "-", "~")
            ),
            (("--project", "aquarium"), "no session to delete matches --project aquarium"),
            (("--project", "project"), f"in use, so nothing was deleted: {OTHER}. "),
        ):
            with self.subTest(arguments):
                self.assert_refused(expected, *arguments)
        for contents in (None, b"not a database" * 100):
            (self.home / "gleanings.db").unlink()
            if contents:
                (self.home / "gleanings.db").write_bytes(contents)
            before = self.files()
            with self.subTest(contents):
                said = self.refused("rm", "--project", "project", "--yes")
                self.assertIn("can't tell which sessions match --project", said)
                said = self.refused("rm", "--until", "2026-01-01", "--yes")
                self.assertIn("can't tell which sessions match --until 2026-01-01: ", said)
                self.assertEqual(self.files(), before)
            (self.home / "gleanings.db").touch()

    def test_sessions_of_a_project_that_the_database_lacks_are_named(self) -> None:
        chosen = self.zoo()
        new, only_copied, direct = (OWN.replace("1", n) for n in "567")
        self.session(new, "-made-Zoo")
        left_over = self.archive / "-made-Zoo" / f"{only_copied}.summary.json"
        left_over.write_text("{}")  # as when rm was cut off
        self.write(f"{direct}.jsonl", b"{}\n")  # in no project's folder
        said = (
            f"left out, as the database doesn't have them: {new}, {only_copied}. Run harvest first. "
            "Any still named after that may be only leftovers, or may have a transcript that harvest "
            "couldn't read or put under another session, so look at their files before you delete "
            "them by id\n"
        )
        code, out, err = self.rm("--project", "Zoo")
        self.assertEqual((code, err), (1, said))
        self.assertNotIn(new, out)
        self.assertEqual(self.rm("--project", "project")[::2], (0, ""))
        code, _, err = self.rm("--project", "zoo", "--yes")
        self.assertEqual(code, 1)
        self.assertTrue(err.startswith(said))
        for id_ in chosen:
            self.assertFalse(list(self.root.rglob(f"*{id_}*")))
        self.assertTrue((self.source / "-made-Zoo" / f"{new}.jsonl").exists())
        self.assertTrue(left_over.exists())
        for path in (self.source / "-made-Zoo").glob("*"):
            path.rename(self.root / path.name)
        self.run_command("harvest")
        self.assertIn(f"have them: {only_copied}. ", self.refused("rm", "--project", "zoo"))

    def test_leftovers_without_messages_can_be_deleted_as_it_says(self) -> None:
        self.zoo()
        released, output = (OWN.replace("1", n) for n in "56")
        self.write(f"-made-Zoo/{released}.desktop-released.json", b"{}")
        self.write(f"-made-Zoo/{output}/tool-results/b.txt", b"output")
        self.harvest()
        code, _, err = self.rm("--project", "zoo", "--yes")
        self.assertEqual(code, 1)
        self.assertIn(f"doesn't have them: {released}, {output}. Run harvest first. Any still", err)
        self.removed(released, output)
        self.assertIn("no session to delete", self.refused("rm", "--project", "zoo"))
        self.assertFalse(list(self.root.rglob("-made-Zoo/*")))

    def test_sessions_that_ls_does_not_list_for_a_folder_that_fits_are_named(self) -> None:
        self.zoo()
        here, ended_elsewhere, moved = (OWN.replace("1", n) for n in "567")
        for id_, folder in ((here, "/made/zoo"), (ended_elsewhere, "/elsewhere")):
            said = record("user", f"message-{id_}", "walrus", sessionId=id_, cwd=folder)
            # Not "-made-zoo", as then the second would be taken to be in /made/zoo, like the first.
            self.transcript(said, name=f"-made-Zoo/{id_}.jsonl")
        self.session(moved, "-made-aquarium")
        last = "2026-01-04T00:00:00Z"
        said = record("user", "moved", "bye", sessionId=moved, timestamp=last)
        self.transcript(said, name=f"-made-shop/{moved}.jsonl")
        self.harvest()
        for part, chosen, left in (
            ("/made/zoo", here, {ended_elsewhere, OWN.replace("1", "4"), OWN.replace("1", "3")}),
            ("shop", moved, set()),
        ):
            with self.subTest(part):
                code, out, err = self.rm("--project", part)
                self.assertEqual(re.findall(r"^    ([0-9a-f-]{36})$", out, re.MULTILINE), [chosen])
                self.assertEqual(set(re.findall(r"[0-9a-f-]{36}", err)), left)
                self.assertEqual(code, 1 if left else 0)
        self.assertRegex(
            self.refused("rm", "--project", "aquarium"),
            f"no session to delete .* as ls doesn't list them for this --project, .*: {moved}. To",
        )
        before = self.files()
        code, _, err = self.rm("--project", "/made/zoo", "--yes")
        self.assertEqual(code, 1)
        self.assertIn(ended_elsewhere, err)
        self.assertEqual(
            self.files(), {name: state for name, state in before.items() if here not in name}
        )

    def test_a_whole_path_takes_all_of_a_project_and_no_other(self) -> None:
        self.running()
        there, elsewhere, never, sibling, lookalike, new, other_new = (
            f"{n}0000000-0000-0000-0000-000000000000" for n in "3456789"
        )
        for id_, project, *folders in (
            (there, "-made-zoo", "/made/zoo"),
            (elsewhere, "-made-zoo", "/made/zoo", "/elsewhere"),
            (never, "-made-zoo", "/elsewhere"),
            (sibling, "-made-zoo2", "/made/zoo2"),
            (lookalike, "-made-zoo-2", "/made/zoo-2"),  # its name starts as one in the folder would
        ):
            records = (
                record("user", f"{id_}{number}", "walrus", sessionId=id_, cwd=folder)
                for number, folder in enumerate(folders)
            )
            self.transcript(*records, name=f"{project}/{id_}.jsonl")
        self.harvest()
        self.write(f"-made-zoo/{new}.jsonl", b"{}\n")
        self.write(f"-made-zoo-2/{other_new}.jsonl", b"{}\n")
        before, gone = self.files(), (there, elsewhere, never)
        code, _, err = self.rm("--project", "/made/zoo", "--yes")
        # The second isn't known to be in zoo-2, and /made/zoo/2 would have the same name.
        self.assertEqual(re.findall(r"[0-9a-f-]{36}", err), [new, other_new])
        self.assertEqual(code, 1)
        kept = {name: at for name, at in before.items() if not any(map(name.count, gone))}
        self.assertEqual(self.files(), kept)
        for path in ("/made/zo", "/zoo"):
            self.assertIn("no session to delete", self.refused("rm", "--project", path))

    def test_folders_of_projects_that_are_not_known_are_told_by_name(self) -> None:
        self.running()
        ids = [f"{n}0000000-0000-0000-0000-000000000000" for n in "3456"]
        folders = ("-made-zoo", "-made-zoo-docs", "-made-zoo2", "-tmp--made-zoo")
        for id_, folder in zip(ids, folders, strict=True):
            self.write(f"{folder}/{id_}.jsonl", b"{}\n")
        for part, expected in (("/made/zoo", ids[:2]), ("/made/zoo/", ids[:2]), ("made/zoo", ids)):
            with self.subTest(part):
                said = self.refused("rm", "--project", part)
                self.assertEqual(re.findall(r"[0-9a-f-]{36}", said), expected)

    def test_two_folders_with_one_name_are_told_apart(self) -> None:
        self.running()
        one, other, unknown = (f"{n}0000000-0000-0000-0000-000000000000" for n in "345")
        for id_, *folders in (
            (one, "/made/my.zoo", "/elsewhere"),
            (other, "/made/my-zoo"),
            (unknown, "/other"),
        ):
            records = (
                record("user", f"{id_}{number}", "walrus", sessionId=id_, cwd=folder)
                for number, folder in enumerate(folders)
            )
            self.transcript(*records, name=f"-made-my-zoo/{id_}.jsonl")
        self.harvest()
        code, out, err = self.rm("--project", "/made/my.zoo")
        self.assertEqual(re.findall(r"^    ([0-9a-f-]{36})$", out, re.MULTILINE), [one])
        self.assertEqual(re.findall(r"[0-9a-f-]{36}", err), [unknown])
        self.assertEqual(code, 1)

    def test_sessions_in_a_folder_that_shares_its_name_with_a_known_one_are_named(self) -> None:
        self.running()
        known, assumed, below, new, sibling = ids = tuple(
            f"{n}0000000-0000-0000-0000-000000000000" for n in "34567"
        )
        for id_, project, folder in (
            (known, "-made-My-zoo", "/made/My-zoo"),
            (assumed, "-made-My-zoo", "/elsewhere"),
            (below, "-made-my-zoo-docs", "/made/my/zoo/docs"),
            (sibling, "-made-my-zoo-2", "/made/my-zoo-2"),
        ):
            said = record("user", id_, "walrus", sessionId=id_, cwd=folder)
            self.transcript(said, name=f"{project}/{id_}.jsonl")
        self.harvest()
        self.write(f"-made-My-zoo/{new}.jsonl", b"{}\n")
        before = self.files()
        for text in ("/made/MY/zoo", "/made/my", "my/zoo", "made/my/zoo"):
            with self.subTest(text):
                code, out, err = self.rm("--project", text)
                self.assertEqual({one for one in ids if f"    {one}\n" in out}, {below})
                self.assertEqual({one for one in ids if one in err}, {assumed, new})
                self.assertEqual(code, 1)
        code, _, _ = self.rm("--project", "/made/my/zoo", "--yes")
        self.assertEqual(code, 1)
        kept = {name: at for name, at in before.items() if below not in name}
        self.assertEqual(self.files(), kept)
        self.assertIn(new, self.refused("rm", "--project", "/made/my/zoo"))

    def test_a_folder_that_is_only_assumed_is_said_to_be(self) -> None:
        self.running()
        known, assumed, unknown = (f"{n}0000000-0000-0000-0000-000000000000" for n in "345")
        for id_, project, folder in (
            (known, "-made-my-zoo", "/made/my-zoo"),
            (assumed, "-made-my-zoo", "/elsewhere"),
            (unknown, "-made-shop", "/elsewhere"),  # there is no folder to assume
        ):
            said = record("user", id_, "walrus", sessionId=id_, cwd=folder)
            self.transcript(said, name=f"{project}/{id_}.jsonl")
        self.harvest()
        note = "folder assumed, as its transcript doesn't name it; last in /elsewhere"
        for given in (("--project", "/made/my-zoo"), (known, assumed, unknown)):
            with self.subTest(given):
                _, out, _ = self.rm(*given)
                self.assertEqual(out.count("folder assumed"), 1)
                self.assertIn(f"    {assumed}\n    {note}\n", out)
        # Whoever answers for them all at the first question has seen only the list above it.
        _, shown = self.answering("q", "--project", "/made/my-zoo")
        marked = [line for line in shown.splitlines() if line.endswith("  (folder assumed)")]
        self.assertEqual([assumed[:8] in line for line in marked], [True])

    def test_a_database_without_folders_deletes_nothing(self) -> None:
        before = self.files()
        with mock.patch.object(database, "SCHEMA_VERSION", database.SCHEMA_VERSION + 1):
            said = self.refused("rm", "--project", "project", "--yes")
        self.assertIn("another version of gleanings made the database: run harvest", said)
        self.assertEqual(self.files(), before)

    def test_a_transcript_that_harvest_could_not_load_is_not_called_empty(self) -> None:
        self.zoo()
        unreadable, under_another = (OWN.replace("1", n) for n in "56")
        said = record("user", "other", "walrus", sessionId=OWN)
        self.transcript(said, name=f"-made-Zoo/{under_another}.jsonl")
        self.session(unreadable, "-made-Zoo")
        self.harvest()
        self.copy(f"-made-Zoo/{unreadable}.jsonl").write_bytes(b"damaged")
        self.copy(f"-made-Zoo/{unreadable}/subagents/agent-a.jsonl").unlink()
        for path in list((self.source / "-made-Zoo").glob(f"{unreadable}*")):
            path.rename(self.root / path.name)
        (self.home / "gleanings.db").unlink()
        self.assertEqual(self.run_command("harvest")[0], 1)
        err = self.rm("--project", "zoo")[2]
        self.assertIn(f"doesn't have them: {unreadable}, {under_another}. ", err)
        self.assertIn("couldn't read or put under another session, so look at their files", err)

    def test_only_the_sessions_that_ended_on_the_days_given_go(self) -> None:
        first, last = self.zoo()  # which ended on the second and the third
        self.running()
        for arguments, expected, days in (
            (("--until", "2026-01-01"), {OWN, OTHER}, "on 2026-01-01 or before"),
            (("--since", "2026-01-02"), {first, last}, "on 2026-01-02 or after"),
            (("--since", "2026-01-02", "--until", "2026-01-02"), {first}, "on 2026-01-02"),
            (
                ("--since", "2026-01-01", "--until", "2026-01-02"),
                {OWN, OTHER, first},
                "from 2026-01-01 to 2026-01-02",
            ),
            (("--project", "zoo", "--until", "2026-01-02"), {first}, "on 2026-01-02 or before"),
            (
                ("--project", "zoo", "--since", "2026-01-01"),
                {first, last},
                "on 2026-01-01 or after",
            ),
        ):
            with self.subTest(arguments):
                self.zoo()
                self.session(OWN)
                self.session(OTHER)
                self.harvest()
                before = self.files()
                code, out, err = self.rm(*arguments)
                self.assertEqual((code, err), (0, ""))
                self.assertEqual(
                    set(re.findall(r"^    ([0-9a-f-]{36})$", out, re.MULTILINE)), expected
                )
                self.assertIn(f"\n\nSessions that ended {days}, in UTC.\n{len(expected)} sess", out)
                self.assertEqual(self.files(), before)
                self.assertIn(f"Sessions that ended {days}, in UTC.\n", self.removed(*arguments))
                kept = {
                    name: at for name, at in before.items() if not any(map(name.count, expected))
                }
                self.assertEqual(self.files(), kept)
        self.assertNotIn("Sessions that ended", self.rm(OWN)[1])

    def test_asking_about_sessions_that_ended_on_the_days_given(self) -> None:
        first, last = self.zoo()
        code, out = self.answering("a\n", "--since", "2026-01-02")
        self.assertEqual(code, 0)
        self.assertTrue(
            out.startswith("Sessions that ended on 2026-01-02 or after, in UTC.\n2 sess")
        )
        self.assertEqual(self.rows("SELECT id FROM sessions ORDER BY id"), [(OWN,), (OTHER,)])
        self.assertFalse([one for one in (first, last) if list(self.root.rglob(f"*{one}*"))])

    def test_sessions_without_a_known_day_are_counted_and_left(self) -> None:
        self.running()
        new, history = (OWN.replace("1", n) for n in "56")
        self.session(new, "-made-zoo")  # not harvested
        code, _, err = self.rm("--until", "2026-01-01")
        self.assertEqual(code, 0)
        self.assertEqual(
            err,
            "1 other session has files but isn't in the database, so the day it ended isn't known\n",
        )
        (self.history / history).mkdir()
        kept = {
            name: at for name, at in self.files().items() if OWN not in name and OTHER not in name
        }
        code, _, err = self.rm("--until", "2026-01-01", "--yes")
        self.assertEqual(code, 0)
        self.assertEqual(
            err,
            "2 other sessions have files but aren't in the database, so the day they ended isn't "
            "known\n",
        )
        self.assertEqual(self.files(), kept)
        self.assertTrue((self.history / history).exists())
        said = self.refused("rm", "--until", "2026-01-01")
        self.assertIn("matches --until 2026-01-01. 2 other sessions have files", said)

    def test_sessions_that_have_gone_on_since_the_last_harvest_are_left(self) -> None:
        first, last = self.zoo()
        self.running()
        more = record("user", "more", "still here", sessionId=OWN, timestamp="2026-01-09T00:00:00Z")
        with (self.source / SESSION).open("ab") as transcript:
            transcript.write(json.dumps(more).encode() + b"\n")
        moved = record("user", "moved", "hi", sessionId=first, timestamp="2026-01-09T00:00:00Z")
        self.transcript(moved, name=f"-made-elsewhere/{first}.jsonl")  # which has no copy
        before = self.files()
        said = (
            "left out, as the database doesn't have the latest of their transcripts, so they may "
            f"have ended after the day that it gives: {OWN}, {first}. Run harvest first. If it "
            "can't load one, it says why\n"
        )
        code, out, err = self.rm("--until", "2026-01-03", "--yes")
        self.assertEqual((code, err), (1, said))
        self.assertIn("\n2 sessions deleted, ", out)
        kept = {name: at for name, at in before.items() if OTHER not in name and last not in name}
        self.assertEqual(self.files(), kept)
        said = self.refused("rm", "--until", "2026-01-03", "--project", "project", "--yes")
        self.assertIn(f"the day that it gives: {OWN}. Run harvest first", said)
        self.assertEqual(self.rm("--since", "2026-01-01")[0], 0)  # it can't have ended before
        self.assertEqual(self.rm("--project", "project")[0], 0)
        self.harvest()
        self.assertIn("no session to delete", self.refused("rm", "--until", "2026-01-03"))
        self.assertIn(OWN, self.rm("--until", "2026-01-09")[1])

    def go_on(self, id_: str = OWN, aside: str = "") -> None:
        """Add a message to a session or its subagent, from days after the others."""
        said = record(
            "user", f"later-{id_}", "more", sessionId=id_, timestamp="2026-01-09T00:00:00Z"
        )
        with (self.source / PROJECT / f"{id_}{aside}.jsonl").open("ab") as transcript:
            transcript.write(json.dumps(said).encode() + b"\n")

    def assert_left(self, *ids: str, copied: bool = False) -> None:
        """Some sessions are left out by their day, and nothing of them is deleted. If a harvest runs
        meanwhile, it may have copied them again."""
        kept = {name: at for name, at in self.files().items() if any(map(name.count, ids))}
        code, _, err = self.rm("--until", "2026-01-03", "--yes")
        self.assertEqual(code, 1)
        self.assertIn(f"after the day that it gives: {', '.join(ids)}. Run harvest first", err)
        after = self.files()
        self.assertLessEqual(set(kept), set(after))
        if copied:
            kept = {name: at for name, at in kept.items() if not name.startswith("home/")}
        self.assertEqual({name: after[name] for name in kept}, kept)

    def test_session_whose_subagent_has_gone_on_is_left(self) -> None:
        self.running()
        self.go_on(aside="/subagents/agent-a")
        self.assert_left(OWN)

    def test_sessions_that_were_copied_but_not_loaded_are_left(self) -> None:
        self.running()
        third = OWN.replace("1", "3")
        self.session(third)
        self.harvest()
        self.go_on()
        self.go_on(third, "/subagents/agent-a")
        cut = mock.patch("gleanings.database.update", side_effect=KeyboardInterrupt)
        with cut, self.assertRaises(KeyboardInterrupt):
            self.run_command("harvest")
        self.assert_left(OWN, third)

    def test_harvest_that_runs_while_sessions_are_chosen_hides_none(self) -> None:
        self.running()
        steps = (
            (removing, "unharvested"),
            (database, "find_new"),
            (removing, "known_ids"),
            (removing, "matching"),
        )
        for number, (module, name) in enumerate(steps, 3):
            with self.subTest(name):
                id_, step, harvests = OWN.replace("1", str(number)), getattr(module, name), []
                self.session(id_)
                self.session(OTHER)
                self.harvest()
                self.go_on(id_)

                def after_a_harvest(
                    *given: object,
                    step: Callable[..., object] = step,
                    harvests: list[bool] = harvests,
                ) -> object:
                    if not harvests:
                        harvests.append(True)
                        self.harvest()
                    return step(*given)

                before = (self.source / PROJECT / f"{id_}.jsonl").read_bytes()
                with mock.patch.object(module, name, after_a_harvest):
                    self.rm("--until", "2026-01-03", "--yes")
                self.assertTrue(harvests)
                self.assertEqual((self.source / PROJECT / f"{id_}.jsonl").read_bytes(), before)
                self.assertFalse(list(self.root.rglob(f"*{OTHER}*")))

    def test_harvest_that_has_only_copied_when_sessions_are_chosen_hides_none(self) -> None:
        self.running()
        self.go_on()
        find_new, harvests = database.find_new, []

        def then_a_harvest(*given: object) -> object:
            found = find_new(*given)
            if not harvests:
                harvests.append(True)
                cut = mock.patch("gleanings.database.update", side_effect=KeyboardInterrupt)
                with cut, self.assertRaises(KeyboardInterrupt):
                    self.run_command("harvest")
            return found

        with mock.patch("gleanings.database.find_new", then_a_harvest):
            self.assert_left(OWN, copied=True)
        self.assertTrue(harvests)

    def test_nothing_goes_if_a_session_goes_on_after_it_was_chosen(self) -> None:
        running = claude.running
        for number, (options, harvested) in enumerate(
            ((("--yes",), False), (("--yes",), True), (("-i",), False), (("-i",), True)), 3
        ):
            with self.subTest(options=options, harvested=harvested):
                id_, asked = OWN.replace("1", str(number)), []
                self.session(id_, "-made-zoo")
                self.harvest()
                path = self.source / "-made-zoo" / f"{id_}.jsonl"

                def go_on(
                    *_: object,
                    path: Path = path,
                    id_: str = id_,
                    asked: list[bool] = asked,
                    harvested: bool = harvested,
                ) -> frozenset[str]:
                    if not asked:
                        asked.append(True)
                        at = "2026-01-09T00:00:00Z"
                        said = record("user", f"on-{id_}", "more", sessionId=id_, timestamp=at)
                        with path.open("ab") as transcript:
                            transcript.write(json.dumps(said).encode() + b"\n")
                        if harvested:
                            self.harvest()
                    return frozenset()

                chosen = ("--project", "zoo", "--until", "2026-01-03", *options)
                with (
                    mock.patch.object(claude, "running", go_on),
                    mock.patch("builtins.input", return_value="y"),
                    mock.patch("sys.stdin", io.StringIO("y\n")),
                ):
                    said = self.refused("rm", *chosen)
                self.assertTrue(asked)
                self.assertIn(f"chosen, so nothing was deleted: {id_}. Run harvest, then", said)
                self.assertIn("on-", path.read_text())
                self.assertTrue(list(self.archive.rglob(f"{id_}*")))
                self.harvest()
        self.assertIs(claude.running, running)

    def test_sessions_that_may_have_gone_on_into_the_days_given_are_named(self) -> None:
        third, last = OWN.replace("1", "3"), "2026-01-05T00:00:00Z"
        self.running()
        self.session(third)
        said = record("user", "third", "hi", sessionId=third, timestamp=last)
        self.transcript(said, name=f"{PROJECT}/{third}.jsonl")
        self.harvest()
        self.go_on()
        self.go_on(third)
        for days, chosen, left in (
            (("--since", "2026-01-04"), {third}, [OWN]),  # third ended late enough already
            (("--since", "2026-01-04", "--project", "project"), {third}, [OWN]),
        ):
            with self.subTest(days):
                code, out, err = self.rm(*days)
                self.assertEqual(code, 1)
                found = re.findall(r"^    ([0-9a-f-]{36})$", out, re.MULTILINE)
                self.assertEqual(set(found), chosen)
                self.assertEqual(re.findall(r"[0-9a-f-]{36}", err), left)
        said = self.refused("rm", "--since", "2026-01-04", "--until", "2026-01-10")
        self.assertIn(f"after the day that it gives: {OWN}, {third}. Run harvest first", said)
        said = self.refused("rm", "--until", "2025-12-31")
        self.assertIn("no session to delete", said)
        self.assertNotIn("Run harvest", said)  # as they had ended after that already
        self.assertNotIn(OWN, self.refused("rm", "--since", "2026-01-04", "--project", "aquarium"))
        self.assertEqual(self.rm("--since", "2026-01-04", "--yes")[0], 1)
        self.assertFalse(list(self.root.rglob(f"*{third}*")))
        self.assertTrue((self.source / SESSION).exists())

    def test_leftovers_in_a_session_s_folder_do_not_hold_it_back(self) -> None:
        self.running()
        folder = self.source / PROJECT / OWN
        (folder / "tool-results" / "c.jsonl").write_text("{}")  # output, which isn't loaded
        (folder / "subagents" / "link.jsonl").symlink_to(self.root / "elsewhere.jsonl")
        self.assertIn(OWN, self.removed("--until", "2026-01-03"))

    def test_sessions_of_a_project_that_ended_on_other_days_are_not_named(self) -> None:
        lost = OWN.replace("1", "7")
        found, early, late = (OWN.replace("1", n) for n in "568")
        for id_, folder, day in (
            (found, "/made/zoo", "02"),
            (early, "/elsewhere", "02"),
            (late, "/elsewhere", "03"),
        ):
            at = f"2026-01-{day}T00:00:00Z"
            said = record("user", f"at-{id_}", "hi", sessionId=id_, cwd=folder, timestamp=at)
            self.transcript(said, name=f"-made-zoo/{id_}.jsonl")
            if id_ != found:  # it went on in another project, which the database gives it
                at = f"2026-01-{day}T00:00:01Z"
                said = record("user", f"on-{id_}", "hi", sessionId=id_, cwd=folder, timestamp=at)
                self.transcript(said, name=f"-elsewhere/{id_}.jsonl")
        self.harvest()
        days = ("--since", "2026-01-02", "--until", "2026-01-02")
        code, out, err = self.rm("--project", "/made/zoo", *days)
        self.assertEqual(code, 1)
        self.assertEqual(re.findall(r"^    ([0-9a-f-]{36})$", out, re.MULTILINE), [found])
        self.assertIn("as ls doesn't list them for this --project, ", err)
        self.assertEqual(re.findall(r"[0-9a-f-]{36}", err), [early])
        self.session(lost, "-made-zoo")  # not harvested, so its day isn't known
        err = self.rm("--project", "/made/zoo", *days)[2]
        self.assertEqual(re.findall(r"[0-9a-f-]{36}", err), [early, lost])
        self.assertNotIn("the day", err)  # as it was named

    def test_days_that_were_cut_off_can_be_finished_after_a_harvest(self) -> None:
        self.running()
        self.zoo()
        with (
            mock.patch("gleanings.removing.delete", side_effect=KeyboardInterrupt),
            self.assertRaises(KeyboardInterrupt),
        ):
            self.rm("--since", "2026-01-02", "--yes")
        self.assertIn("can't tell which", self.refused("rm", "--since", "2026-01-02", "--yes"))
        self.harvest()
        self.removed("--since", "2026-01-02")
        self.assertEqual(self.rows("SELECT id FROM sessions ORDER BY id"), [(OWN,), (OTHER,)])

    def test_text_that_fits_every_folder_once_it_is_a_name_accuses_none(self) -> None:
        self.running()
        here = OWN.replace("1", "3")
        said = record("user", "here", "walrus", sessionId=here, cwd="/made/é")
        self.transcript(said, name=f"-made--/{here}.jsonl")
        self.harvest()
        code, out, err = self.rm("--project", "é")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(re.findall(r"^    ([0-9a-f-]{36})$", out, re.MULTILINE), [here])

    def test_a_known_folder_is_told_by_its_path_even_without_a_letter_in_its_name(self) -> None:
        self.running()
        here, new = (f"{n}0000000-0000-0000-0000-000000000000" for n in "34")
        self.transcript(
            record("user", "here", "walrus", sessionId=here, cwd="/é"), name=f"--/{here}.jsonl"
        )
        self.harvest()
        self.write(f"--/{new}.jsonl", b"{}\n")
        for text in ("é", "/é"):
            with self.subTest(text):
                code, out, err = self.rm("--project", text)
                self.assertIn(here, out)
                self.assertIn(new, err)
                self.assertEqual(code, 1)

    def test_nothing_deleted_still_fails_if_any_was_left_out(self) -> None:
        self.zoo()
        self.session(OWN.replace("1", "5"), "-made-Zoo")
        with mock.patch("sys.stdin", io.StringIO("n\nn\n")):
            code, out, _ = self.rm("-i", "--project", "zoo")
        self.assertEqual(code, 1)
        self.assertTrue(out.endswith("Nothing has been deleted: all 2 sessions were kept.\n"))

    def test_a_worktree_is_listed_with_its_project(self) -> None:
        self.running()
        worktree, main = (OWN.replace("1", n) for n in "34")
        self.session(worktree, "-made-up--claude-worktrees-x")
        self.session(main, "-made-up")  # whose folder can be told
        self.harvest()
        self.assertIn("/made/up: 2 sessions, ", self.rm(worktree, main)[1])

    def test_sessions_of_a_project_without_files_are_named(self) -> None:
        self.running()
        resumed = OWN.replace("1", "3")
        self.transcript(
            record("user", "kept", "walrus that was resumed", sessionId=resumed),
            record("user", "new", "said after that", sessionId=OTHER),
            name=f"{PROJECT}/{OTHER}.jsonl",
        )
        self.harvest()
        code, out, err = self.rm("--project", PROJECT[1:])
        self.assertEqual(code, 1)
        self.assertRegex(err, rf"\Aleft out: no files are named after {resumed}, though .*\n\Z")
        self.assertIn(f"    {OWN}\n", out)
        self.assertIn(f"    {OTHER}\n", out)

    def test_project_that_was_cut_off_can_be_finished_after_a_harvest(self) -> None:
        chosen = self.zoo()
        delete, steps = removing.delete, 0
        with mock.patch("gleanings.removing.delete", wraps=delete) as counted:
            self.removed("--project", "zoo")
            steps = counted.call_count
        for last in range(0, steps, 3):
            self.zoo()
            effects = [mock.DEFAULT] * last + [KeyboardInterrupt]
            cut = mock.patch("gleanings.removing.delete", side_effect=effects, wraps=delete)
            with self.subTest(last):
                with cut, self.assertRaises(KeyboardInterrupt):
                    self.rm("--project", "zoo", "--yes")
                self.assertIn("run harvest first", self.refused("rm", "--project", "zoo", "--yes"))
                self.run_command("harvest")
                left = {id_ for id_ in chosen if list(self.root.rglob(f"*{id_}*"))}
                _, out, err = self.rm("--project", "zoo")
                self.assertEqual({id_ for id_ in chosen if id_ in out + err}, left)
                self.rm("--project", "zoo", "--yes")

    def assert_refused(self, expected: str, *arguments: str) -> None:
        before = self.files()
        self.assertIn(expected, self.refused("rm", *arguments, "--yes"))
        self.assertEqual(self.files(), before)
        self.assertEqual(self.rows("SELECT count(*) FROM sessions"), [(2,)])

    def test_session_in_use_is_refused(self) -> None:
        self.assert_refused(f"in use, so nothing was deleted: {OTHER}. ", OWN, OTHER)
        self.assertEqual(self.rm(OTHER)[0], 0)  # though it can be listed

    def test_it_is_refused_if_nothing_says_what_is_in_use(self) -> None:
        for answer in (
            "",
            "no",
            "{}x",
            '{"error": 1}',
            "[1]",
            '[{"pid": 1}]',
            '[{"sessionId": 1}]',
        ):
            with self.subTest(answer):
                self.says(answer)
                self.assert_refused("can't tell whether a session is in use", OWN)
        self.says("[]")
        self.stand_in.write_text(f"#!{sys.executable}\nimport sys\nprint('[]')\nsys.exit(1)\n")
        self.assert_refused("claude agents failed", OWN)
        self.stand_in.write_text(f"#!{sys.executable}\nimport time\ntime.sleep(60)\n")
        with mock.patch.object(claude, "SOON", 0.2):
            self.assert_refused("claude agents failed", OWN)
        self.stand_in.unlink()
        self.assert_refused("can't run claude", OWN)

    def test_ids_that_are_refused(self) -> None:
        close = f"{OWN[:-1]}2"
        self.write(f"{PROJECT}/{close}.jsonl", b"{}\n")
        self.write(f"{PROJECT}/memory/notes.md", b"a note")
        self.write(f"{PROJECT}/notes.jsonl", b"{}\n")
        for given, expected in (
            (OWN[:-1], f"fits 2 sessions, so give more of the id: {OWN}, {close}"),
            (OWN[:3], "at least the first 4 characters"),
            ("", "at least the first 4 characters"),
            ("memory", "no files of such a session: memory"),
            ("notes", "no files of such a session: notes"),
            (PROJECT[1:], "no files of such a session"),
            ("../..", "no files of such a session"),
            (f"{OWN}*", "no files of such a session"),
        ):
            with self.subTest(given):
                self.assert_refused(expected, given)

    def test_symlinks_are_not_followed(self) -> None:
        elsewhere = self.root / "elsewhere"
        (elsewhere / OWN).mkdir(parents=True)
        (elsewhere / OWN / "precious.txt").write_text("keep")
        inside = self.source / PROJECT / OWN / "link"
        inside.symlink_to(elsewhere)
        project = self.source / "-linked"
        project.symlink_to(elsewhere)
        code, _, err = self.rm(OWN, "--yes")
        self.assertEqual((code, err), (1, f"symlink, not looked in: {project}\n"))
        self.assertFalse((self.source / PROJECT / OWN).exists())
        self.assertEqual((elsewhere / OWN / "precious.txt").read_text(), "keep")
        project.unlink()
        named = self.source / PROJECT / f"{OTHER}.linked"
        named.symlink_to(elsewhere)
        self.running()
        self.assertIn("is a symlink", self.refused("rm", OTHER, "--yes"))
        self.assertTrue((self.source / PROJECT / f"{OTHER}.jsonl").exists())

    def test_folders_that_are_symlinks_are_not_looked_in(self) -> None:
        elsewhere = self.root / "elsewhere"
        self.history.rename(elsewhere)
        self.history.symlink_to(elsewhere)
        code, _, err = self.rm(OWN, "--yes")
        self.assertEqual((code, err), (1, f"symlink, not looked in: {self.history}\n"))
        self.assertTrue((elsewhere / OWN / "0123@v1").exists())

    def test_file_history_is_found_when_only_the_transcripts_are_elsewhere(self) -> None:
        del os.environ["CLAUDE_CONFIG_DIR"]  # which setUp puts back
        usual = self.root / "nobody" / ".claude"
        usual.mkdir(parents=True)
        (usual / "projects").symlink_to(self.source)
        self.history.rename(usual / "file-history")
        self.assertIn(f"{usual / 'history.jsonl'}".replace(str(usual.parent), "~"), self.rm(OWN)[1])
        self.removed(OWN)
        self.assertEqual([path.name for path in (usual / "file-history").iterdir()], [OTHER])

    def test_file_history_is_found_beside_a_link_in_the_folder_that_claude_uses(self) -> None:
        own = self.root / "config"
        own.mkdir()
        (own / "projects").symlink_to(self.source)
        self.history.rename(own / "file-history")
        with mock.patch.dict(os.environ, CLAUDE_CONFIG_DIR=str(own)):
            self.removed(OWN)
        self.assertEqual([path.name for path in (own / "file-history").iterdir()], [OTHER])

    def test_what_it_makes_is_private(self) -> None:
        os.umask(0o022)  # as harvest has already changed it in this process
        self.removed(OWN)
        self.assertEqual((self.home / "gleanings.db").stat().st_mode & 0o077, 0)

    def test_archive_and_source_must_be_apart(self) -> None:
        before = self.files()
        for home in (self.source, self.source / "inside", self.root):
            self.home = home
            with self.subTest(home):
                self.assertIn("must not be inside one another", self.refused("rm", OWN, "--yes"))
        self.assertEqual(self.files(), before)

    def test_folder_that_cannot_be_read_stops_it(self) -> None:
        for name in ("projects/-closed", "home/archive/-closed", "file-history"):
            closed = self.root / name
            closed.mkdir(exist_ok=True)
            closed.chmod(0)
            self.addCleanup(closed.chmod, 0o700)
            with self.subTest(name):
                self.assertIn(f"can't read {closed}", self.refused("rm", OWN, "--yes"))
            closed.chmod(0o700)
            self.assertTrue((self.source / SESSION).exists())

    def test_folder_of_a_session_that_cannot_be_read_stops_it(self) -> None:
        closed = self.source / PROJECT / OWN / "subagents"
        closed.chmod(0)
        self.addCleanup(closed.chmod, 0o700)
        self.assertIn(f"can't read {closed}", self.refused("rm", OWN))

    def test_what_changed_while_it_was_asking_stops_it(self) -> None:
        self.running()
        away, link = self.root / "away", self.source / PROJECT / f"{OWN}.txt"
        before = self.files()
        for change, undo, expected in (
            (
                lambda: self.archive.rename(away),
                lambda: away.rename(self.archive),
                "there is no archive at",
            ),
            (lambda: link.symlink_to(away), link.unlink, f"{link} is a symlink"),
        ):

            def answer(_: str, change: Callable[[], object] = change) -> str:
                change()
                return "y"

            with self.subTest(expected), mock.patch("builtins.input", answer):
                self.assertIn(expected, self.refused("rm", "-i", OWN))
            undo()
            self.assertEqual(self.files(), before)

    def test_it_waits_for_no_harvest(self) -> None:
        with (self.home / ".lock").open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.assert_refused("another harvest or rm is running", OWN)

    def test_it_asks_about_the_folder_that_it_deletes_from(self) -> None:
        self.running()  # as claude would say of another folder
        usual = self.root / "nobody" / ".claude"
        for folder in (self.root / "other", self.root / "missing", Path("relative"), Path("")):
            if folder.name == "other":
                folder.mkdir()
            with (
                self.subTest(folder),
                mock.patch.dict(os.environ, CLAUDE_CONFIG_DIR=str(folder)),
            ):
                self.assert_refused(f"set CLAUDE_CONFIG_DIR to {self.root}", OWN)
                self.assertEqual(self.rm(OWN)[0], 0)  # though it can be listed
        named = mock.patch.dict(os.environ, CLAUDE_CONFIG_DIR=self.root.name)
        with named, contextlib.chdir(self.root.parent):  # but claude is run in another folder
            self.assert_refused(f"set CLAUDE_CONFIG_DIR to {self.root}", OWN)
        with mock.patch.dict(os.environ):
            del os.environ["CLAUDE_CONFIG_DIR"]
            self.assert_refused(f"set CLAUDE_CONFIG_DIR to {self.root}", OWN)
        usual.parent.mkdir()
        usual.symlink_to(self.root)
        with mock.patch.dict(os.environ, CLAUDE_CONFIG_DIR=str(self.root / "other")):
            self.assert_refused("To go ahead, unset CLAUDE_CONFIG_DIR", OWN)
        with mock.patch.dict(os.environ):
            del os.environ["CLAUDE_CONFIG_DIR"]
            self.removed(OWN)

    def test_not_while_summarise_runs(self) -> None:
        with (self.home / ".summarising").open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_SH)
            self.assert_refused("summarise is running", OWN)
            self.assertEqual(self.rm(OWN)[0], 0)  # though it can be listed
        self.removed(OWN)

    def test_plans_are_named_and_left(self) -> None:
        plans = self.root / "plans"
        plans.mkdir()
        for name in (f"some-made-up-words-{OWN}.md", f"other-words-{OTHER}.md", "notes.md"):
            (plans / name).write_text("a plan")
        out = self.rm(OWN)[1]
        self.assertIn(f"    a plan, in {plans}/some-made-up-words-{OWN}.md\n", out)
        self.assertNotIn("other-words", out)
        self.assertNotIn("notes.md", out)
        self.assertLess(out.index("Not deleted:"), out.index("a plan, in"))
        self.assertIn("such as debug logs, task lists and pasted text\n", out)
        self.removed(OWN)
        self.assertEqual(len(list(plans.iterdir())), 3)

    def test_database_behind_a_symlink_is_replaced_where_it_is(self) -> None:
        link, real = self.home / "gleanings.db", self.root / "disk" / "real.db"
        real.parent.mkdir()
        link.rename(real)
        link.symlink_to(real)
        beside_either = [link.with_name("gleanings.db.new"), real.with_name("real.db-journal")]
        for left in beside_either:
            left.write_text("walrus")
        cut = mock.patch("gleanings.database.rebuild", side_effect=KeyboardInterrupt)
        with cut, self.assertRaises(KeyboardInterrupt):
            self.rm(OWN, "--yes")
        self.assertEqual(real.read_bytes(), b"")  # made by looking for a database there
        self.assertFalse([left for left in beside_either if left.exists()])
        self.session(OWN)
        self.harvest()
        self.removed(OWN)
        self.assertTrue(link.is_symlink())
        self.assertNotIn(OWN.encode(), real.read_bytes())
        self.assertEqual(self.rows("SELECT id FROM sessions"), [(OTHER,)])

    def test_archive_or_database_on_a_disk_that_is_away(self) -> None:
        disk, away = self.root / "disk", self.root / "away"
        disk.mkdir()
        for name in ("archive", "gleanings.db"):
            (self.home / name).rename(disk / name)
            (self.home / name).symlink_to(disk / name)
            disk.rename(away)
            before = snapshot(self.source), snapshot(self.history), snapshot(away)
            with self.subTest(name):
                self.assertIn(f"at {disk / name}", self.refused("rm", OWN))  # nor is it listed
                said = self.refused("rm", OWN, "--yes")
                self.assertIn(f"at {disk / name}", said)
                self.assertIn("If its disk is away, connect it", said)
                after = snapshot(self.source), snapshot(self.history), snapshot(away)
                self.assertEqual(after, before)
            away.rename(disk)
            (self.home / name).unlink()
            (disk / name).rename(self.home / name)

    def test_advice_for_an_archive_that_has_gone_for_good_works(self) -> None:
        database_file, kept = self.home / "gleanings.db", self.root / "kept.db"
        unlink, move = f"remove the symlink {self.archive}", f"move {database_file} somewhere safe"
        for case, advice in (
            ("missing", {move}),
            ("empty", {move}),
            ("broken", {unlink, move}),
            ("broken, no database", {unlink}),
        ):
            self.session(OWN)
            self.harvest()
            self.archive.rename(self.root / case)
            if case == "empty":  # as the folder of a disk is while the disk is away
                self.archive.mkdir()
            if "broken" in case:
                self.archive.symlink_to(self.root / "nowhere")
            if "no database" in case:
                database_file.unlink()
            before = self.files() if case == "empty" else snapshot(self.source)
            with self.subTest(case):
                said = self.refused("rm", OWN, "--yes")
                self.assertIn("If its disk is away, connect it. If it has gone for good, ", said)
                self.assertEqual({one for one in (unlink, move) if one in said}, advice)
                self.assertEqual("may be the only copy of old sessions" in said, move in advice)
                self.assertNotIn("delete", said)
                after = self.files() if case == "empty" else snapshot(self.source)
                self.assertEqual(after, before)
                if unlink in advice:
                    self.archive.unlink()
                if move in advice:
                    database_file.rename(kept)
                self.removed_without_a_database(OWN)
                self.assertFalse((self.source / SESSION).exists())

    def test_empty_archive_that_nothing_was_loaded_from_is_no_obstacle(self) -> None:
        for path in self.source.iterdir():
            path.rename(self.root / path.name)
        self.home = self.root / "another"
        self.run_command("harvest")  # finds nothing, and makes a database
        (self.home / "archive").mkdir(exist_ok=True)
        (self.root / PROJECT).rename(self.source / PROJECT)
        self.assertTrue((self.home / "gleanings.db").exists())
        self.assertIn("Nothing is archived in", self.rm(OWN)[1])
        self.removed(OWN)

    def test_archive_that_cannot_be_read_stops_it(self) -> None:
        self.archive.chmod(0)
        self.addCleanup(self.archive.chmod, 0o700)
        self.assertIn(f"can't read {self.archive}", self.refused("rm", OWN, "--yes"))
        self.assertTrue((self.source / SESSION).exists())

    def test_it_says_when_another_transcript_still_holds_the_session(self) -> None:
        self.running()
        self.transcript(
            record("user", "kept-1", "walrus that was resumed", sessionId=OWN),
            record("user", "kept-2", "more of it", sessionId=OWN),
            record("user", "new", "said after that", sessionId=OTHER),
            name=f"{PROJECT}/{OTHER}.jsonl",
        )
        self.harvest()
        code, out, err = self.rm(OWN, "--yes")
        self.assertEqual(code, 0)
        self.assertIn("files deleted", out)
        self.assertRegex(err, rf"\A{OWN} can still be found: .* hold 2 of its messages")
        self.assertIn(OWN, self.run_command("search", "resumed")[1])
        for given in (OWN, OWN[:8]):
            said = self.refused("rm", given, "--yes")
            self.assertIn(
                f"no files are named after {OWN}, though the database has something", said
            )
        self.removed(OTHER)
        self.assertEqual(self.rows("SELECT id FROM sessions"), [])

    def test_it_says_when_a_call_is_still_held(self) -> None:
        self.running()
        self.transcript(
            call("one", "Bash", command="ls") | {"sessionId": OWN},
            record("user", "new", "said after that", sessionId=OTHER),
            name=f"{PROJECT}/{OTHER}.jsonl",
        )
        self.harvest()
        # The record is a message, without text, and what it ran is a call.
        self.assertIn("hold 2 of its messages and tool calls", self.rm(OWN, "--yes")[2])

    def test_it_says_when_the_session_is_still_listed(self) -> None:
        self.running()
        third = OWN.replace("1", "3")
        made_from = [{"type": "claude_code_session", "via": "fork", "id": OTHER}]
        told = {"type": "derived-from", "sessionId": OWN, "sessions": made_from}
        first = record("user", "first", "said in the first")
        self.transcript(first | {"sessionId": OTHER}, name=f"{PROJECT}/{OTHER}.jsonl")
        self.transcript(told, first, record("user", "own", "said in its fork"))
        self.transcript(
            told,
            first,
            {"type": "custom-title", "sessionId": OWN, "customTitle": "A secret title"},
            record("user", "new", "said in the fork of that", sessionId=third),
            name=f"{PROJECT}/{third}.jsonl",
        )
        self.harvest()
        code, out, err = self.rm(OWN, "--yes")
        self.assertEqual(code, 0)
        self.assertIn("1 session deleted", out)
        self.assertRegex(err, rf"\A{OWN} is still listed, with its title if it had one: .*\n\Z")
        self.assertFalse(self.rows(f"SELECT * FROM messages WHERE session = '{OWN}'"))
        self.assertIn("A secret title", self.run_command("ls")[1])
        self.assertIn(f"no files are named after {OWN}", self.refused("rm", OWN, "--yes"))
        self.removed(third)
        self.assertNotIn("A secret title", self.run_command("ls")[1])

    def test_no_control_characters_are_printed(self) -> None:
        self.summary(headline="Red \x1b[31m")
        self.write(f"-a\x1b[31mb/{OWN}.jsonl", b"{}\n")
        self.harvest()
        self.assertNotIn("\x1b", self.rm(OWN)[1])
        odd = self.root / "home\x1b[31m"
        self.home.rename(odd)
        self.home = odd
        (odd / "gleanings.db").unlink()
        said = self.rm(OWN)[2]
        self.assertIn("can't say more about them: no database at ", said)
        self.assertNotIn("\x1b", said)
