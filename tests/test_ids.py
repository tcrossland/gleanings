"""Giving a session by the first few characters of its id."""

import contextlib
import io
from unittest import mock

from gleanings.cli import main, show_summary
from gleanings.summaries import Summary
from gleanings.summarise import Session
from tests.support import Sandbox, record

FIRST, SECOND = (f"{n}-0000-0000-0000-000000000000" for n in ("abcde100", "abcde200"))
MANY = tuple(f"dddd{n}000-0000-0000-0000-000000000000" for n in range(7))


class IdsTest(Sandbox):
    def setUp(self) -> None:
        super().setUp()
        for id_ in (FIRST, SECOND, *MANY):
            self.add(id_)
        self.harvest()

    def add(self, id_: str) -> None:
        said = record("user", f"message-{id_}", f"about {id_}", sessionId=id_)
        self.transcript(said, name=f"-made-up-project/{id_}.jsonl")

    def refused(self, *arguments: str) -> str:
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as stopped:
            main([*arguments, "--home", str(self.home)])
        self.assertEqual(stopped.exception.code, 2)
        return err.getvalue()

    def test_start_of_an_id_is_enough_to_show_a_session(self) -> None:
        for start in ("abcde1", FIRST[:-1], FIRST):
            with self.subTest(start):
                self.assertIn(f"about {FIRST}\n", self.run_command("show", start)[1])

    def test_start_of_an_id_is_enough_to_summarise_a_session(self) -> None:
        self.assertIn("text of 1 session(s)", self.run_command("summarise", "abcde1")[1])
        self.assertIn("text of 2 session(s)", self.run_command("summarise", "abcde1", SECOND)[1])
        self.assertIn("text of 1 session(s)", self.run_command("summarise", "abcde1", FIRST)[1])

    def test_start_that_fits_several_is_refused(self) -> None:
        for command in ("show", "summarise"):
            with self.subTest(command):
                error = self.refused(command, "abcd")
                self.assertIn(
                    f"abcd fits 2 sessions, so give more of the id: {FIRST}, {SECOND}\n", error
                )

    def test_control_characters_in_ids_are_not_printed(self) -> None:
        ids = [f"zzzz\x1b[31m{n}" for n in range(2)]
        for id_ in ids:
            self.add(id_)
        self.harvest()
        texts = [
            self.refused("show", "zzzz"),
            self.refused("summarise", ids[0], "--project", "nowhere"),
            self.run_command("search", "about")[1],
            self.run_command("show", ids[0])[1],
        ]
        with mock.patch("gleanings.summarise.VERY_LONG", 1):
            texts.append(self.run_command("summarise", ids[0])[1])
        session = Session(ids[0], "", "2026-01-01", "", "")
        shown = io.StringIO()
        with contextlib.redirect_stdout(shown):
            show_summary(session, Summary(ids[0], "", "made-up", "", "Goal.", "Outcome.", (), ()))
        for text in (*texts, shown.getvalue()):
            with self.subTest(text):
                self.assertIn("zzzz [31m", text)
                self.assertNotIn("\x1b", text)

    def test_only_some_are_named_when_many_fit(self) -> None:
        self.assertIn(
            f"dddd fits 7 sessions, so give more of the id: {MANY[0]}", self.refused("show", "dddd")
        )
        self.assertIn(f"{MANY[4]} and 2 more\n", self.refused("show", "dddd"))

    def test_start_that_fits_none_is_refused(self) -> None:
        for start in ("abcde3", "bcde1", "ABCDE1", "abcd_", "abcd%", "****", f"{FIRST}0"):
            for command in ("show", "summarise"):
                with self.subTest((command, start)):
                    self.assertIn("no such session", self.refused(command, start))

    def test_very_short_start_is_refused_even_if_only_one_fits(self) -> None:
        self.add("e1000000-0000-0000-0000-000000000000")
        self.add("f1")  # a whole id
        self.harvest()
        for start in ("e10", "e", ""):
            for command in ("show", "summarise"):
                with self.subTest((command, start)):
                    self.assertIn("at least the first 4 characters", self.refused(command, start))
        self.assertIn("e1000000-", self.run_command("show", "e100")[1])
        self.assertIn("about f1\n", self.run_command("show", "f1")[1])

    def test_whole_id_is_taken_even_if_another_starts_with_it(self) -> None:
        self.add(f"{FIRST}-more")
        self.harvest()
        self.assertIn(f"about {FIRST}\n", self.run_command("show", FIRST)[1])
        self.refused("show", FIRST[:-1])
