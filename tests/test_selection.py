"""Choosing sessions by date, which works the same way in every command that does."""

import re
import tempfile
import unittest
from datetime import UTC, date, datetime
from pathlib import Path
from unittest import mock

from gleanings.folders import as_name
from gleanings.selection import as_day
from gleanings.summaries import Summary, fingerprint, store
from tests.support import Sandbox, record

TODAY = date(2026, 1, 17)
# A session ends on each of these days. The middle one started the day before.
ENDS = {
    "10000000-0000-0000-0000-000000000000": "2026-01-09",
    "20000000-0000-0000-0000-000000000000": "2026-01-10",
    "30000000-0000-0000-0000-000000000000": "2026-01-11",
}
FIRST, NIGHT, LAST = ENDS


class DayTest(unittest.TestCase):
    def test_forms(self) -> None:
        for text, expected in (
            ("2026-01-02", date(2026, 1, 2)),
            ("today", TODAY),
            ("Yesterday", date(2026, 1, 16)),
            ("0d", TODAY),
            ("7d", date(2026, 1, 10)),
            ("17d", date(2025, 12, 31)),
            ("2w", date(2026, 1, 3)),
            ("2W", date(2026, 1, 3)),
        ):
            with self.subTest(text):
                self.assertEqual(as_day(text, TODAY), expected)

    def test_anything_else_is_refused(self) -> None:
        for text in (
            "",
            "7",
            "d",
            "-7d",
            "1.5d",
            "7 d",
            "7days",
            "1m",
            "٧d",
            "tomorrow",
            "2026-02-30",
            "999999d",
            "99999999999w",
            "9" * 5000 + "d",
        ):
            with self.subTest(text[:20]), self.assertRaises(ValueError):
                as_day(text, TODAY)


class ChoosingTest(Sandbox):
    def setUp(self) -> None:
        super().setUp()
        for id_, day in ENDS.items():
            started = "2026-01-09T23:50:00Z" if id_ == NIGHT else f"{day}T00:00:00Z"
            here = {"sessionId": id_, "cwd": "/made/zoo"}
            self.transcript(
                record("user", f"a{id_}", "Count the walruses", timestamp=started, **here),
                record("user", f"b{id_}", "Thanks", timestamp=f"{day}T23:59:59.500Z", **here),
                name=f"-made-zoo/{id_}.jsonl",
            )
        self.harvest()

    def summary(self, id_: str) -> None:
        said = fingerprint("USER: Count the walruses\n\nUSER: Thanks")
        path = self.archive / "-made-zoo" / f"{id_}.summary.json"
        store(path, Summary(id_, "2026-03-01T00:00:00Z", "made-up", said, "Count", "Forty", (), ()))

    def listed(self, *arguments: str) -> set[str]:
        """The sessions that ls lists, by the start of their ids."""
        _, out, _ = self.run_command("ls", *arguments)
        return {id_ for id_ in ENDS if f"  {id_[:8]}  " in out}

    def found(self, *arguments: str) -> set[str]:
        _, out, _ = self.run_command("search", "walruses", *arguments)
        return {id_ for id_ in ENDS if id_ in out}

    def deleted(self, *arguments: str) -> set[str]:
        """The sessions that rm would delete."""
        _, out, _ = self.run_command("rm", *arguments)
        return {id_ for id_ in ENDS if f"    {id_}\n" in out}

    def test_commands_choose_the_same_sessions(self) -> None:
        for arguments, expected in (
            (("--since", "2026-01-10"), {NIGHT, LAST}),
            (("--until", "2026-01-10"), {FIRST, NIGHT}),
            (("--until", "2026-01-09"), {FIRST}),
            (("--since", "2026-01-10", "--until", "2026-01-10"), {NIGHT}),
            (("--since", "2026-01-12"), set()),
            (("--until", "2026-01-08"), set()),
        ):
            with self.subTest(arguments):
                self.assertEqual(self.listed(*arguments), expected)
                self.assertEqual(self.found(*arguments), expected)
                _, out, _ = self.run_command("summarise", *arguments)
                if expected:
                    self.assertIn(f"text of {len(expected)} session(s)", out)
                    self.assertEqual(self.deleted(*arguments), expected)
                else:
                    self.assertEqual(out, "nothing done\n")
                    self.assertIn("no session to delete", self.refused("rm", *arguments))

    def test_date_printed_is_the_day_a_session_ended(self) -> None:
        self.summary(NIGHT)
        self.harvest()
        for arguments in (
            ("ls", "--project", "zoo", "--since", "2026-01-10", "--until", "2026-01-10"),
            ("search", "walruses", "--since", "2026-01-10", "--until", "2026-01-10"),
            ("summarise", NIGHT),
            ("show", NIGHT),
        ):
            with self.subTest(arguments):
                self.assertEqual(self.run_command(*arguments)[1][:12], "2026-01-10  ")
        shown = self.run_command("show", NIGHT)[1]
        self.assertIn("From 2026-01-09 23:50 to 2026-01-10 23:59 UTC", shown)

    def test_days_ago_are_counted_from_today_in_utc(self) -> None:
        clock = mock.Mock(now=mock.Mock(return_value=datetime(2026, 1, 17, 0, 30, tzinfo=UTC)))
        with mock.patch("gleanings.cli.datetime", clock):
            self.assertEqual(self.listed("--since", "1w"), {NIGHT, LAST})
            self.assertEqual(self.listed("--until", "7d"), {FIRST, NIGHT})
            self.assertEqual(self.deleted("--until", "7d"), {FIRST, NIGHT})
        clock.now.assert_called_with(UTC)

    def test_dates_that_are_refused(self) -> None:
        for command in (("ls",), ("search", "walruses"), ("summarise",), ("rm",)):
            for option in ("--since", "--until"):
                with self.subTest(command=command, option=option):
                    err = self.refused(*command, option, "1m\x1b")
                    self.assertIn(f"{option}: '1m ' isn't a date such as", err)
            with self.subTest(command):
                err = self.refused(*command, "--since", "2026-01-11", "--until", "2026-01-10")
                self.assertIn("--since 2026-01-11 is later than --until 2026-01-10", err)

    def test_dates_in_the_wrong_order_are_refused_before_the_database_is_opened(self) -> None:
        self.home = self.root / "nothing here"
        for command in (("ls",), ("search", "walruses"), ("summarise",), ("rm",)):
            with self.subTest(command):
                err = self.refused(*command, "--since", "1d", "--until", "7d")
                self.assertIn("is later than", err)

    def test_summarise_takes_sessions_in_the_order_in_which_they_ended(self) -> None:
        early = "40000000-0000-0000-0000-000000000000"  # starts before all others, and ends last
        times = ("2026-01-01T00:00:00Z", "2026-01-12T00:00:00Z")
        said = [
            record("user", f"{at}{early}", "hello", sessionId=early, cwd="/made/zoo", timestamp=at)
            for at in times
        ]
        self.transcript(*said, name=f"-made-zoo/{early}.jsonl")
        for id_ in ENDS:
            self.summary(id_)
        path = self.archive / "-made-zoo" / f"{early}.summary.json"
        source = fingerprint("USER: hello\n\nUSER: hello")
        store(path, Summary(early, "2026-03-01T00:00:00Z", "made-up", source, "g", "o", (), ()))
        self.harvest()
        # With ids, it prints the summaries that they already have.
        _, out, _ = self.run_command("summarise", early, LAST, NIGHT, FIRST)
        self.assertEqual(
            re.findall(r"^    (\d{8}-.*)$", out, re.MULTILINE), [FIRST, NIGHT, LAST, early]
        )

    def test_summarise_needs_to_be_told_which_sessions(self) -> None:
        self.assertIn("give their ids, --project, --since or --until", self.refused("summarise"))


class ProjectTest(Sandbox):
    """Sessions of a project, near it, and with a name like its own."""

    def test_commands_choose_the_same_projects(self) -> None:
        elsewhere, never, tree, sibling, visitor, below = ids = tuple(
            f"{n}0000000-0000-0000-0000-000000000000" for n in "123456"
        )
        for id_, project, *folders in (
            (elsewhere, "-made-zoo", "/made/zoo", "/other/place"),
            (never, "-made-zoo", "/nowhere"),
            (tree, "-made-zoo--claude-worktrees-cats", "/made/zoo/.claude/worktrees/cats"),
            (sibling, "-made-zoo2", "/made/zoo2"),
            (visitor, "-made-shop", "/made/shop", "/made/zoo/docs"),
            (below, "-made-zoo-docs", "/made/zoo/docs"),
        ):
            records = (
                record("user", f"{id_}{number}", "Count the walruses", sessionId=id_, cwd=folder)
                for number, folder in enumerate(folders)
            )
            self.transcript(*records, name=f"{project}/{id_}.jsonl")
        self.harvest()
        whole = {elsewhere, never, tree, visitor, below}
        for text, expected in (
            ("/made/zoo", whole),
            ("/made/zoo/", whole),
            ("/MADE/Zoo", whole),
            ("/made", set(ids)),
            ("/made/zoo2", {sibling}),
            ("/made/shop", {visitor}),
            ("/other/place", {elsewhere}),
            ("/made/zoo/.claude/worktrees/cats", {tree}),
            ("/made/zo", set()),
            ("/zoo", set()),
            ("made/zoo", set(ids)),
            ("zoo", set(ids)),
            ("ZOO/", set(ids)),
            ("zoo2", {sibling}),
            ("-made-zoo", {elsewhere, never, tree, sibling, below}),
            ("made-shop", {visitor}),
        ):
            with self.subTest(text):
                given = f"--project={text}"
                _, listed, _ = self.run_command("ls", given)
                self.assertEqual({one for one in ids if f"  {one[:8]}  " in listed}, expected)
                _, found, _ = self.run_command("search", "walruses", given)
                self.assertEqual({one for one in ids if one in found}, expected)
                _, said, _ = self.run_command("summarise", given)
                if expected:
                    self.assertIn(f"text of {len(expected)} session(s)", said)
                    _, chosen, err = self.run_command("rm", given)
                    self.assertEqual({one for one in ids if f"    {one}\n" in chosen}, expected)
                    self.assertFalse([one for one in ids if one in err])
                else:
                    self.assertEqual(said, "nothing done\n")
                    self.assertIn("no session to delete", self.refused("rm", given))
        _, listed, _ = self.run_command("ls", "--project", "/")
        self.assertEqual(listed, self.run_command("ls")[1])

    def test_a_path_through_a_symlink_is_the_folder_it_leads_to(self) -> None:
        with tempfile.TemporaryDirectory() as made:
            root = Path(made).resolve()
            zoo, link, everything = root / "zoo", root / "link", root / "everything"
            zoo.mkdir()
            link.symlink_to(root)
            everything.symlink_to("/")
            real, moved, other = (f"{n}0000000-0000-0000-0000-000000000000" for n in "123")
            unread, unread_there = (f"{n}0000000-0000-0000-0000-000000000000" for n in "45")
            for id_, folder in (
                (real, str(zoo)),
                (moved, f"{link}/zoo"),  # from when that was a folder
                (other, f"{root}/zoo2"),
            ):
                said = record("user", id_, "Count the walruses", sessionId=id_, cwd=folder)
                self.transcript(said, name=f"{as_name(folder)}/{id_}.jsonl")
            self.harvest()
            self.write(f"{as_name(f'{zoo}/docs')}/{unread}.jsonl", b"{}\n")
            self.write(f"{as_name(f'{link}/zoo/docs')}/{unread_there}.jsonl", b"{}\n")
            for text, expected, left in (
                (f"{link}/zoo", {real, moved}, [unread, unread_there]),
                (f"{link}/zoo/", {real, moved}, [unread, unread_there]),
                (str(zoo), {real}, [unread]),
            ):
                with self.subTest(text):
                    _, listed, _ = self.run_command("ls", "--project", text)
                    self.assertEqual(
                        {one for one in (real, moved, other) if f"  {one[:8]}  " in listed},
                        expected,
                    )
                    _, chosen, err = self.run_command("rm", "--project", text)
                    self.assertEqual(
                        set(re.findall(r"^    ([0-9a-f-]{36})$", chosen, re.MULTILINE)), expected
                    )
                    self.assertEqual(re.findall(r"[0-9a-f-]{8}-0{4}-[0-9a-f-]{22}", err), left)
            self.assertIn("no session to delete", self.refused("rm", "--project", str(everything)))
