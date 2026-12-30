"""Highlighting: where it goes, when there is none, and that it changes nothing else."""

import re
import subprocess
import sys
import unittest

from gleanings.outcome import HIGHLIGHTED, PLAIN, style_for, styled
from gleanings.search import END, START, Part, as_parts, one_line
from gleanings.summaries import Summary, fingerprint, store
from tests.support import OWN, Sandbox, record

CODE = re.compile(r"\x1b\[[0-9;]*m")
NAME = "2026-01-01  Count the walruses"


class StyleTest(unittest.TestCase):
    def test_only_a_terminal_that_wants_it_is_highlighted(self) -> None:
        for terminal, environment, expected in (
            (True, {}, HIGHLIGHTED),
            (True, {"TERM": "xterm"}, HIGHLIGHTED),
            (True, {"NO_COLOR": ""}, HIGHLIGHTED),
            (True, {"NO_COLOR": "1"}, PLAIN),
            (True, {"NO_COLOR": "0"}, PLAIN),
            (True, {"TERM": "dumb"}, PLAIN),
            (False, {"TERM": "xterm"}, PLAIN),
        ):
            with self.subTest(terminal=terminal, environment=environment):
                self.assertEqual(style_for(terminal, environment), expected)

    def test_nothing_is_added_without_a_code_or_text(self) -> None:
        self.assertEqual([styled("", "a"), styled("1", "")], ["a", ""])

    def test_matches_are_split_off(self) -> None:
        for marked, expected in (
            ("", ()),
            (" \n ", ()),
            ("plain", (Part("plain", False),)),
            (f"{START}all{END}", (Part("all", True),)),
            (
                f"\n a  {START}b{END}\n\x1b c {START}d{END} \n",
                (Part("a ", False), Part("b", True), Part(" c ", False), Part("d", True)),
            ),
            (f"a {START} b{END}", (Part("a ", False), Part("b", True))),
            (f"never {START}closed", (Part("never ", False), Part("closed", True))),
            (f"{END}stray", (Part("stray", False),)),
            ("one\x02two\x03[three]", (Part("one two [three]", False),)),
            (f"\x02{START}a]{END}\x03b", (Part("a]", True), Part(" b", False))),
        ):
            with self.subTest(marked):
                self.assertEqual(as_parts(marked), expected)
                plain = one_line(marked.replace(START, "").replace(END, ""))
                self.assertEqual("".join(part.text for part in expected), plain)


class HighlightingTest(Sandbox):
    def setUp(self) -> None:
        super().setUp()
        said = f"How many \x1b[31mwalruses{END}?\n{START}One walrus, or two walruses {'more ' * 30}"
        self.transcript(record("user", "a", said, cwd="/made/zoo"))
        path = self.copy().parent / f"{OWN}.summary.json"
        path.parent.mkdir(parents=True)
        source = fingerprint(f"USER: {said}")
        fields = ("Keep \x1b[31mcount " + "again " * 30, "Forty", ("Use pens",), ())
        named = Summary(
            OWN, "2026-03-01T00:00:00Z", "made-up", source, *fields, "Count the walruses"
        )
        store(path, named)
        self.harvest()

    def commands(self) -> tuple[tuple[str, ...], ...]:
        show = ("show", OWN, "--source", str(self.source))
        return (
            ("search", "walrus"),
            ("ls",),
            ("ls", "-l"),
            ("ls", "-ll"),
            ("summarise", OWN),
            show,
        )

    def test_names_headings_and_speakers(self) -> None:
        project = "-made-up-project: 1 summary, 2026-01-01"
        speaker = "2026-01-01 00:00  USER"
        search, brief, long, full, summarise, show = (
            self.in_terminal(*command).split("\n") for command in self.commands()
        )
        for lines, expected in (
            (search, [f"\x1b[1m{NAME}\x1b[0m"]),
            (brief, []),
            (long, [f"\x1b[1;4m{project}\x1b[0m", f"\x1b[1m{NAME}\x1b[0m"]),
            (full, [f"\x1b[1;4m{project}\x1b[0m", f"\x1b[1m{NAME}\x1b[0m"]),
            (summarise, [f"\x1b[1m{NAME}\x1b[0m"]),
            (show, [f"\x1b[1m{NAME}\x1b[0m", f"\x1b[1m{speaker}\x1b[0m"]),
        ):
            with self.subTest(expected):
                self.assertEqual([one for one in lines if one.startswith("\x1b")], expected)

    def test_words_that_match_in_any_form(self) -> None:
        said = "How many walruses? One walrus was deleted, an otter was not."
        self.transcript(record("user", "new", said, cwd="/made/zoo"))
        self.harvest()
        out = self.in_terminal("search", "walrus", "delete")
        self.assertEqual(
            re.findall(r"\x1b\[1;31m(.*?)\x1b\[0m", out), ["walruses", "walrus", "deleted"]
        )

    def test_plain_unless_it_goes_to_a_terminal_that_wants_it(self) -> None:
        for command in self.commands():
            with self.subTest(command):
                _, piped, _ = self.run_command(*command)
                self.assertNotIn("\x1b", piped)
                self.assertNotIn("\x1b", self.in_terminal(*command, NO_COLOR="1"))
                self.assertNotIn("\x1b", self.in_terminal(*command, TERM="dumb"))

    def test_output_that_was_closed(self) -> None:
        for command in self.commands():
            with self.subTest(command):
                ran = subprocess.run(
                    ["/bin/sh", "-c", 'exec "$@" >&-', "sh", sys.executable, "-m", "gleanings"]
                    + self.with_folders(*command),
                    check=False,
                    capture_output=True,
                )
                totals = b"\n1 summary. Every matching session has one.\n"
                expected = totals if command == ("ls",) else b""
                self.assertEqual((ran.returncode, ran.stderr), (0, expected))

    def test_nothing_else_differs(self) -> None:
        for command in self.commands():
            with self.subTest(command):
                plain = self.in_terminal(*command, NO_COLOR="1")
                self.assertEqual(CODE.sub("", self.in_terminal(*command)), plain)
                self.assertNotIn(START, plain)
                self.assertNotIn(END, plain)
