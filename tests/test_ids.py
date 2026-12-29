"""Giving a session by the first few characters of its id."""

import contextlib
import io

from gleanings.cli import main
from tests.support import Sandbox, record

FIRST, SECOND = (f"{n}-0000-0000-0000-000000000000" for n in ("abc10000", "abc20000"))
MANY = tuple(f"d{n}000000-0000-0000-0000-000000000000" for n in range(7))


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
        for start in ("abc1", FIRST[:-1], FIRST):
            with self.subTest(start):
                self.assertIn(f"about {FIRST}\n", self.run_command("show", start)[1])

    def test_start_of_an_id_is_enough_to_summarise_a_session(self) -> None:
        self.assertIn("text of 1 session(s)", self.run_command("summarise", "abc1")[1])
        self.assertIn("text of 2 session(s)", self.run_command("summarise", "abc1", SECOND)[1])
        self.assertIn("text of 1 session(s)", self.run_command("summarise", "abc1", FIRST)[1])

    def test_start_that_fits_several_is_refused(self) -> None:
        for command in ("show", "summarise"):
            with self.subTest(command):
                error = self.refused(command, "abc")
                self.assertIn(
                    f"abc fits 2 sessions, so give more of the id: {FIRST}, {SECOND}\n", error
                )

    def test_only_some_are_named_when_many_fit(self) -> None:
        self.assertIn(
            f"d fits 7 sessions, so give more of the id: {MANY[0]}", self.refused("show", "d")
        )
        self.assertIn(f"{MANY[4]} and 2 more\n", self.refused("show", "d"))

    def test_start_that_fits_none_is_refused(self) -> None:
        for start in ("abc3", "bc1", "ABC1", "abc_", "abc%", "*", "", f"{FIRST}0"):
            for command in ("show", "summarise"):
                with self.subTest((command, start)):
                    self.assertIn("no such session", self.refused(command, start))

    def test_whole_id_is_taken_even_if_another_starts_with_it(self) -> None:
        self.add(f"{FIRST}-more")
        self.harvest()
        self.assertIn(f"about {FIRST}\n", self.run_command("show", FIRST)[1])
        self.refused("show", FIRST[:-1])
