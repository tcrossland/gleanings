"""What search finds, and in what order."""

from pathlib import Path
from unittest import mock

from gleanings.search import PAGE
from tests.support import OWN, Sandbox, call, record

OTHER = "00000000-0000-0000-0000-000000000000"  # sorts before OWN, which must not matter


class SearchTest(Sandbox):
    def setUp(self) -> None:
        super().setUp()
        self.transcript(
            record("user", "a", "Which walrus should we adopt?"),
            record("assistant", "bb", [{"type": "text", "text": "The one that was deleted."}]),
            call("ccc", "Bash", command="make otter-count"),
            {"type": "custom-title", "customTitle": "Sea animals", "sessionId": OWN},
        )
        self.transcript(
            record("user", "dddd", "a walrus among many other words " + "and more " * 50)
            | {
                "sessionId": OTHER,
                "cwd": "/made/up/elsewhere",
                "timestamp": "2026-02-01T00:00:00Z",
            },
            name=f"-elsewhere/{OTHER}.jsonl",
        )
        self.harvest()

    def found(self, *arguments: str) -> list[str]:
        """The sessions listed, in order. Their ids are the last line of each result."""
        code, out, err = self.run_command("search", *arguments)
        self.assertEqual(err, "")
        if out == "nothing found\n":
            self.assertEqual(code, 1)
            return []
        self.assertEqual(code, 0)
        return [result.splitlines()[-1].strip() for result in out.split("\n\n")]

    def test_result_says_when_what_and_where(self) -> None:
        _, out, _ = self.run_command("search", "otter")
        self.assertEqual(
            out, f"2026-01-01  Sea animals\n    /made/up\n    make otter-count\n    {OWN}\n"
        )

    def test_home_folder_is_shortened(self) -> None:
        with mock.patch.object(Path, "home", return_value=Path("/made")):
            self.assertIn("\n    ~/up\n", self.run_command("search", "otter")[1])
        with mock.patch.object(Path, "home", return_value=Path("/ma")):
            self.assertIn("\n    /made/up\n", self.run_command("search", "otter")[1])

    def test_session_with_the_best_passage_comes_first_and_once(self) -> None:
        self.assertEqual(self.found("walrus"), [OWN, OTHER])
        self.assertEqual(self.found("walrus", "adopt", "otter"), [OWN, OTHER])

    def test_other_forms_of_a_word_match(self) -> None:
        self.assertEqual(self.found("deleting"), [OWN])

    def test_plurals_of_words_in_us_match_both_ways(self) -> None:
        self.transcript(record("user", "e", "Which octopuses?"), record("user", "f", "One STATUS"))
        self.harvest()
        for word in ("octopus", "octopuses", "Octopus", "status", "statuses", "STATUSES"):
            with self.subTest(word):
                self.assertEqual(self.found(word), [OWN])
        self.assertIn("Which octopuses?", self.run_command("search", "octopus")[1])

    def test_forms_of_other_words_in_s_match_both_ways(self) -> None:
        families = (
            ("alias", "aliases", "aliased", "aliasing"),
            ("bias", "biases", "biased"),
            ("focus", "focuses", "focused", "focusing"),
            ("iris", "irises"),
            ("canvas", "canvases"),
            ("atlas", "atlases"),
        )
        added = {
            form: self.add(number, f"about {form}")
            for number, form in enumerate(form for family in families for form in family)
        }
        self.harvest()
        for family in families:
            for form in family:
                with self.subTest(form):
                    self.assertEqual(set(self.found(form)), {added[one] for one in family})

    def test_lens_finds_lenses_but_lenses_does_not_find_len(self) -> None:
        lenses, length = self.add(0, "two lenses"), self.add(1, "len")
        self.harvest()
        self.assertEqual(set(self.found("lens")), {lenses, length})
        self.assertEqual(self.found("lenses"), [lenses])

    def test_words_that_only_look_like_such_forms_are_left_alone(self) -> None:
        for number, word in enumerate(("CA", "clo", "ba", "relea", "u")):
            self.add(number, word)
        self.harvest()
        for word in ("cases", "closed", "based", "releases", "using"):
            with self.subTest(word):
                self.assertEqual(self.found(word), [])

    def add(self, number: int, text: str) -> str:
        """Add a session with one prompt, and return its id."""
        session = f"44444444-4444-4444-4444-{number:012}"
        self.transcript(
            record("user", f"added-{number}", text, sessionId=session),
            name=f"-many/{session}.jsonl",
        )
        return session

    def test_rare_plural_does_not_outrank_the_word_typed(self) -> None:
        for number in range(10):
            self.add(number, "nothing to see in these few words")
        typed = [self.add(number, "the status of it") for number in range(10, 15)]
        plural = self.add(1, "the statuses of it all")
        both = self.add(2, "the status and statuses " + "of it all " * 5)
        self.harvest()
        found = self.found("status")
        self.assertEqual(found[:5], typed)
        self.assertEqual(set(found[5:]), {plural, both})
        self.assertEqual(self.found("statuses")[0], plural)  # typed, so now it does count for more

    def test_passage_with_more_of_the_words_comes_first(self) -> None:
        for number in range(10):
            self.add(number, "nothing to see in these few words")
        for number in range(10, 15):
            self.add(number, "the status of it")
        one = self.add(
            15, "only a pelican"
        )  # shorter, so its best word scores more than any in both
        both = self.add(16, "the status of a pelican")
        self.harvest()
        self.assertEqual(self.found("status", "pelican")[:2], [both, one])

    def test_long_question_with_many_such_words(self) -> None:
        words = [f"walrus{letter}{n}us" for letter in "abc" for n in range(200)]
        self.assertEqual(self.found(*words, "otter"), [OWN])

    def test_punctuation_is_not_syntax(self) -> None:
        for text in (
            '"otter',
            "otter)",
            "otter*",
            "NOT otter",
            "text:otter",
            "otter-pup",
            "otter'",
            "^otter?",
        ):
            with self.subTest(text):
                self.assertEqual(self.found(text), [OWN])
        for text in ('"', "?", "", "()", "NEAR"):
            with self.subTest(text):
                self.assertEqual(self.found(text), [])

    def test_filters(self) -> None:
        self.assertEqual(self.found("walrus", "--project", "ELSEWHERE"), [OTHER])
        self.assertEqual(self.found("walrus", "--project", "up/else"), [OTHER])
        self.assertEqual(self.found("walrus", "--project", "/made/up/elsewhere/"), [OTHER])
        self.assertEqual(self.found("walrus", "--since", "2026-02-01"), [OTHER])
        self.assertEqual(self.found("walrus", "--since", "2026-02-02"), [])

    def test_only_a_page_is_shown(self) -> None:
        for n in range(PAGE + 2):
            session = f"33333333-3333-3333-3333-{n:012}"
            self.transcript(
                record("user", f"many-{n}", "pelican", sessionId=session),
                name=f"-many/{session}.jsonl",
            )
        self.harvest()
        self.assertEqual(len(self.found("pelican")), PAGE)

    def test_control_characters_are_not_printed(self) -> None:
        self.transcript(record("user", "e", "heron \x1b[31mred\x07"))
        self.harvest()
        _, out, _ = self.run_command("search", "heron")
        self.assertIn("heron [31mred", out)
        self.assertNotIn("\x1b", out)
        self.assertNotIn("\x07", out)

    def test_missing_or_unusable_database_is_explained(self) -> None:
        path = Path(self.home / "gleanings.db")
        for contents in (b"not a database, " * 100, b"", None):
            path.unlink() if contents is None else path.write_bytes(contents)
            with self.subTest(contents), self.assertRaises(SystemExit) as stopped:
                self.run_command("search", "walrus")
            self.assertEqual(stopped.exception.code, 2)
            self.assertEqual(path.exists(), contents is not None)
