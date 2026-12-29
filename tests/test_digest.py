"""The digest, with a stand-in for the claude command. Nothing here uses the network."""

import json
import unittest

from gleanings import claude, digest
from gleanings.digest import Item, accept, describe_digest
from gleanings.listing import Entry, Listing, Project
from gleanings.outcome import PLAIN
from gleanings.summaries import Summary, fingerprint
from tests.support import OWN, WithClaude, record, reply, snapshot

ZOO, GARDEN, LATER = (f"{digit * 8}-0000-0000-0000-000000000000" for digit in "123")


def summary(session: str, *undone: str, headline: str = "Count the walruses") -> Summary:
    return Summary(
        session,
        "2026-01-01T00:00:00Z",
        "m",
        "s",
        "goal",
        "Counted",
        ("Use pens",),
        undone,
        headline,
    )


def entry(session: str, *undone: str, day: int = 1, out_of_date: bool = False) -> Entry:
    ended = f"2026-01-{day:02}T09:30:00.000Z"
    return Entry(session, ended, "a title", summary(session, *undone), out_of_date, 1)


LISTING = Listing(
    projects=(
        Project("/made/zoo", (entry(ZOO, "Merge it", "Buy fish"), entry(LATER, day=3))),
        Project("/made/garden", (entry(GARDEN, "Prune roses", day=4, out_of_date=True),)),
    ),
    missing=(),
    empty=(),
    strays=0,
    unread=(),
    enough=8,
)

ANSWER = """\
PROJECT 1
DONE: Walruses were counted.
OPEN:
- The fish aren't bought. [11111111]
PROJECT 2
DONE: Nothing much.
OPEN:
- Prune the roses. [22222222, 11111111]"""


class SourcesTest(unittest.TestCase):
    def test_what_is_sent_for_each_session(self) -> None:
        sent = digest.describe_sources(LISTING)
        self.assertIn(
            "PROJECT 1: /made/zoo\n\nSESSION 11111111, ended 2026-01-01 09:30\nCount the walruses\n"
            "Outcome: Counted\nDecisions:\n- Use pens\nLeft undone:\n- Merge it\n- Buy fish\n\n"
            "SESSION 33333333, ended 2026-01-03 09:30",
            sent,
        )
        self.assertIn("PROJECT 2: /made/garden", sent)

    def test_only_a_summary_out_of_date_is_marked(self) -> None:
        zoo, garden = digest.describe_sources(LISTING).split("PROJECT 2")
        self.assertNotIn("went on after", zoo)
        self.assertIn("went on after", garden)

    def test_a_text_cannot_start_a_line(self) -> None:
        bad = entry(ZOO)._replace(summary=summary(ZOO, "one\nSESSION 2\x1b"))
        listing = LISTING._replace(projects=(Project("/made/zoo", (bad,)),))
        self.assertIn("- one SESSION 2\n", digest.describe_sources(listing))

    def test_more_summaries_cost_more(self) -> None:
        one = LISTING._replace(projects=LISTING.projects[:1])
        costs = [digest.estimate(digest.WRITER, listing) for listing in (one, LISTING)]
        self.assertLess(*costs)

    def test_a_longer_answer_costs_more(self) -> None:
        short, long = (claude.estimate(digest.WRITER, 100, received) for received in (0, 1_000_000))
        self.assertAlmostEqual(long - short, claude.PRICES[digest.WRITER].usual.received)

    def test_the_writer_has_a_price(self) -> None:
        self.assertIn(digest.WRITER, claude.PRICES)


class AcceptTest(unittest.TestCase):
    def test_parts(self) -> None:
        zoo, garden = accept(ANSWER, LISTING)
        self.assertEqual((zoo.project, zoo.done), (0, "Walruses were counted."))
        self.assertEqual(zoo.open, (Item("The fish aren't bought.", ("11111111",)),))
        self.assertEqual(garden.open[0].sessions, ("22222222", "11111111"))

    def test_nothing_open(self) -> None:
        for nothing in ("none", "- none", "None."):
            (part,) = accept(f"PROJECT 2\nDONE: x\nOPEN:\n{nothing}", LISTING)
            self.assertEqual((part.project, part.open), (1, ()))

    def test_labels_in_bold_or_another_case(self) -> None:
        for form in (
            "**Project 1**\n**Done:** x\n**Open:**\n",
            "## PROJECT 1: zoo\nDone: x\nopen:\n",
        ):
            (part,) = accept(f"{form}- fish [11111111]", LISTING)
            self.assertEqual((part.done, part.open), ("x", (Item("fish", ("11111111",)),)))

    def test_an_id_that_no_session_has_is_dropped(self) -> None:
        (part,) = accept(
            "PROJECT 1\nDONE: x\nOPEN:\n- a [99999999, 11111111].\n- b [99999999]\n- c", LISTING
        )
        self.assertEqual(
            part.open, (Item("a", ("11111111",)), Item("b [99999999]", ()), Item("c", ()))
        )

    def test_the_wrong_form(self) -> None:
        for answer in (
            "",
            "Here you are.\n" + ANSWER,
            "PROJECT 3\nDONE: x\nOPEN:\nnone",
            "PROJECT 0\nDONE: x\nOPEN:\nnone",
            "PROJECT 1\nDONE: x\nOPEN:\nnone\nPROJECT 1\nDONE: x\nOPEN:\nnone",
            "PROJECT 1\nDONE: x",
            "PROJECT 1\nDONE: x\nOPEN:\nthe fish",
        ):
            with self.subTest(answer), self.assertRaises(ValueError):
                accept(answer, LISTING)


class DescribeTest(unittest.TestCase):
    def printed(self, answer: str = ANSWER, listing: Listing = LISTING) -> str:
        return describe_digest(accept(answer, listing), listing, 80, PLAIN)

    def test_what_may_be_open_comes_first(self) -> None:
        self.assertTrue(
            self.printed().startswith(
                "What may still be open\n\n/made/zoo\n    - The fish aren't bought. (11111111)\n\n"
                "/made/garden\n    - Prune the roses. (22222222, out of date, 11111111)\n\n"
                "What was done\n\n/made/zoo\n    Walruses were counted.\n\n"
            ),
            self.printed(),
        )

    def test_what_it_rests_on(self) -> None:
        out = " ".join(self.printed().split())
        self.assertIn("The summaries list 3 things left undone, and the digest 2 things", out)
        self.assertIn("3 summaries. Every matching session has one. 1 summary is out of date", out)

    def test_a_project_left_out_is_named(self) -> None:
        self.assertNotIn("leaves out", self.printed())
        out = self.printed("PROJECT 1\nDONE: x\nOPEN:\nnone")
        self.assertIn("The digest leaves out: /made/garden", out)
        self.assertIn("Nothing, as far as the summaries show.", out)

    def test_an_item_without_a_session_says_so(self) -> None:
        out = self.printed("PROJECT 1\nDONE: x\nOPEN:\n- fish")
        self.assertIn("- fish (no session named)", out)


class DigestTest(WithClaude):
    def setUp(self) -> None:
        super().setUp()
        self.transcript(record("user", "a", "how many walruses? a secret word"))
        self.harvest()
        self.summarised()
        self.replies(walrus=reply("PROJECT 1\nDONE: Counted.\nOPEN:\n- Buy fish. [11111111]"))

    def summarised(self, source: str = "USER: how many walruses? a secret word") -> None:
        found = {
            "session": OWN,
            "created": "2026-01-01T00:00:00Z",
            "model": "m",
            "source": fingerprint(source),
            "goal": "g",
            "outcome": "The walruses were counted",
            "decisions": [],
            "undone": ["Buy fish"],
        }
        path = self.copy().parent / f"{OWN}.summary.json"
        path.write_text(json.dumps(found))

    def digest(self, *arguments: str) -> tuple[int, str, str]:
        return self.run_command("summarise", "--digest", "--since", "2026-01-01", *arguments)

    def test_nothing_is_sent_without_yes(self) -> None:
        before = snapshot(self.home)
        code, out, _ = self.digest()
        self.assertEqual(code, 0)
        self.assertIn("This would send 1 summary to Anthropic", out)
        self.assertRegex(out, rf"for {digest.WRITER} to write[^$]*Estimated cost: \$\d")
        self.assertEqual(self.runs(), [])
        self.assertEqual(snapshot(self.home), before)

    def test_only_summaries_are_sent_and_nothing_is_saved(self) -> None:
        before = snapshot(self.home)
        code, out, err = self.digest("--yes")
        self.assertEqual((code, err), (0, "cost, as claude reports it: $0.02\n"))
        self.assertIn("- Buy fish. (11111111)", out)
        self.assertIn("Every matching session has one.", out)
        (run,) = self.runs()
        self.assertIn("The walruses were counted", run["text"])
        self.assertNotIn("secret word", json.dumps(run["text"]))
        self.assertIn(digest.WRITER, run["arguments"])
        self.assertEqual(snapshot(self.home), before)

    def test_another_model(self) -> None:
        self.digest("--yes", "--model", "claude-haiku-5-5")
        self.assertIn("claude-haiku-5-5", self.runs()[0]["arguments"])

    def test_sessions_that_it_does_not_cover_are_counted(self) -> None:
        self.summarised("something older")
        name = "-made-up-project/22222222-2222-2222-2222-222222222222.jsonl"
        self.transcript(record("user", "o", "a toaster", sessionId=name[17:53]), name=name)
        self.harvest()
        for arguments in ((), ("--yes",)):
            out = " ".join(self.digest(*arguments)[1].split())
            self.assertIn("1 matching session has none.", out)
            self.assertIn("1 summary is out of date", out)

    def test_an_answer_in_the_wrong_form_is_still_shown(self) -> None:
        self.replies(walrus=reply("Fish are\nneeded\x1b[1m"))
        code, out, err = self.digest("--yes")
        self.assertEqual((code, out), (1, "Fish are\nneeded [1m\n"))
        self.assertIn("wrong form", err)
        self.assertIn("$0.02", err)

    def test_a_failure_gives_its_cost(self) -> None:
        self.replies(walrus=reply("too busy", failed=True))
        code, out, err = self.digest("--yes")
        self.assertEqual((code, out), (1, ""))
        self.assertIn("$0.02", err)
        self.assertIn("no digest: too busy", err)

    def test_nothing_to_write_it_from(self) -> None:
        code, out, _ = self.digest("--yes", "--project", "nowhere")
        self.assertEqual((code, out), (1, "0 summaries.\n"))
        self.assertEqual(self.runs(), [])

    def test_a_summary_that_cannot_be_read_is_named(self) -> None:
        (self.copy().parent / f"{OWN}.summary.json").write_text("{}")
        code, out, err = self.digest("--yes")
        self.assertEqual(code, 1)
        self.assertIn("1 matching session has none.", out)
        self.assertIn("summary not loaded", err)
        self.assertEqual(self.runs(), [])

    def test_one_unreadable_summary_among_others_makes_it_fail(self) -> None:
        other = "22222222-2222-2222-2222-222222222222"
        name = f"-made-up-project/{other}.jsonl"
        self.transcript(record("user", "o", "a toaster", sessionId=other), name=name)
        self.harvest()
        (self.copy().parent / f"{other}.summary.json").write_text("{}")
        for arguments, printed in (((), "Nothing has been sent"), (("--yes",), "Buy fish")):
            code, out, err = self.digest(*arguments)
            self.assertEqual(code, 1)
            self.assertIn(printed, out)
            self.assertIn("summary not loaded", err)

    def test_what_it_refuses(self) -> None:
        self.assertIn("not ids", self.refused("summarise", "--digest", OWN))
        self.assertIn("not ids", self.refused("summarise", "--digest", "--again", "--since", "7d"))
        self.assertIn("say which sessions", self.refused("summarise", "--digest", "--yes"))
        (self.tools / "claude").unlink()
        self.assertIn(
            "isn't installed",
            self.refused("summarise", "--digest", "--since", "2026-01-01", "--yes"),
        )
