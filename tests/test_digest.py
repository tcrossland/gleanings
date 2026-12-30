"""The digest, with a stand-in for the claude command. Nothing here uses the network."""

import fcntl
import json
import shutil
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

from gleanings import claude, digest
from gleanings.digest import Digest, Item, accept, describe_digest, gaps, without_temporary
from gleanings.listing import Bare, Entry, Listing, Project
from gleanings.outcome import PLAIN
from gleanings.status import RECORD
from gleanings.summaries import Summary, Unread, fingerprint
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
    return Entry(session, ended, "a title", summary(session, *undone), out_of_date, 1, "", "")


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

DONE = """\
PROJECT 1
DONE: Walruses were counted.
PROJECT 2
DONE: Nothing much.
"""
ANSWER = f"""{DONE}OPEN:
- Prune the roses. [22222222, 11111111]
- The fish aren't bought. [11111111]"""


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
        bad = entry(ZOO)._replace(summary=replace(summary(ZOO), outcome="one\nSESSION 2\x1b"))
        listing = LISTING._replace(projects=(Project("/made/zoo", (bad,)),))
        self.assertIn("Outcome: one SESSION 2\n", digest.describe_sources(listing))

    def test_more_summaries_cost_more(self) -> None:
        one = LISTING._replace(projects=LISTING.projects[:1])
        costs = [digest.estimate(digest.WRITER, listing) for listing in (one, LISTING)]
        self.assertLess(*costs)

    def test_a_summary_has_more_tokens_than_its_length_suggests(self) -> None:
        long = LISTING._replace(projects=(Project("/made/zoo", (entry(ZOO, "x" * 1_000_000),)),))
        sent = 1_000_000 / digest.CHARACTERS * claude.PRICES[digest.WRITER].usual.sent / 1_000_000
        self.assertGreater(digest.estimate(digest.WRITER, long), sent)

    def test_a_longer_answer_costs_more(self) -> None:
        short, long = (claude.estimate(digest.WRITER, 100, received) for received in (0, 1_000_000))
        self.assertAlmostEqual(long - short, claude.PRICES[digest.WRITER].usual.received)

    def test_the_trials_would_now_be_estimated_about_right(self) -> None:
        # What was sent then: 136,621 characters of summaries, and about 3,000 of instructions.
        received = digest.ANSWER + digest.FOR_EACH * 90
        sent = claude.estimate("claude-opus-4-8", 139_600, received, digest.CHARACTERS)
        self.assertAlmostEqual(sent, 0.71, delta=0.07)
        refused = claude.estimate("claude-opus-5-6", 139_600, 0, digest.CHARACTERS)
        self.assertAlmostEqual(refused, 0.42, delta=0.04)

    def test_the_most_items_is_in_the_instructions(self) -> None:
        self.assertIn("at most 25 items", digest.INSTRUCTIONS)

    def test_the_writer_has_a_price(self) -> None:
        self.assertIn(digest.WRITER, claude.PRICES)


class AcceptTest(unittest.TestCase):
    def test_parts_and_items(self) -> None:
        found = accept(ANSWER, LISTING)
        self.assertEqual(found.parts, ((0, "Walruses were counted."), (1, "Nothing much.")))
        self.assertEqual(
            found.open,
            (
                Item("Prune the roses.", ("22222222", "11111111")),
                Item("The fish aren't bought.", ("11111111",)),
            ),
        )

    def test_nothing_open(self) -> None:
        for nothing in ("none", "- none", "None."):
            found = accept(f"PROJECT 2\nDONE: x\nOPEN:\n{nothing}", LISTING)
            self.assertEqual(found, Digest(((1, "x"),), ()))

    def test_labels_in_bold_or_another_case(self) -> None:
        for form in (
            "**Project 1**\n**Done:** x\n**Open:**\n",
            "## PROJECT 1: zoo\nDone: x\n## open:\n",
        ):
            found = accept(f"{form}- fish [11111111]", LISTING)
            self.assertEqual(found, Digest(((0, "x"),), (Item("fish", ("11111111",)),)))

    def test_an_id_that_no_session_has_is_dropped(self) -> None:
        found = accept(
            "PROJECT 1\nDONE: x\nOPEN:\n- a [99999999, 11111111].\n- b [99999999]\n- c", LISTING
        )
        self.assertEqual(
            found.open, (Item("a", ("11111111",)), Item("b [99999999]", ()), Item("c", ()))
        )

    def test_ids_are_found_wherever_they_are_in_an_item(self) -> None:
        both = ("11111111", "22222222")
        for text, expected in {
            "fish [11111111] (likely done)": Item("fish [11111111] (likely done)", both[:1]),
            "fish [11111111] [22222222]": Item("fish", both),
            "fish [11111111] and roses [22222222].": Item("fish [11111111] and roses", both),
            "fish [11111111], again [11111111]": Item("fish [11111111], again", both[:1]),
            "fish [optional] [11111111]": Item("fish [optional]", both[:1]),
            "fish (see [11111111])": Item("fish (see [11111111])", both[:1]),
            "fish [11111111]\n\nThat is all.": Item("fish [11111111] That is all.", both[:1]),
        }.items():
            with self.subTest(text):
                found = accept(f"PROJECT 1\nDONE: x\nOPEN:\n- {text}", LISTING)
                self.assertEqual(found.open, (expected,))

    def test_an_id_repeated_without_end(self) -> None:
        found = accept(f"PROJECT 1\nDONE: x\nOPEN:\n- fish{' [11111111]' * 2_000}", LISTING)
        self.assertEqual(found.open, (Item("fish", ("11111111",)),))

    def test_no_escape_code_is_left_in_it(self) -> None:
        found = accept("PROJECT 1\nDONE: x\x1b[1my\nOPEN:\n- fish\x1b[1m [11111111]", LISTING)
        self.assertNotIn("\x1b", f"{found.parts[0].done}{found.open[0].text}")

    def test_the_wrong_form(self) -> None:
        for answer in (
            "",
            "Here you are.\n" + ANSWER,
            "OPEN:\nnone",
            "PROJECT 3\nDONE: x\nOPEN:\nnone",
            "PROJECT 0\nDONE: x\nOPEN:\nnone",
            "PROJECT 1\nDONE: x\nPROJECT 1\nDONE: x\nOPEN:\nnone",
            "PROJECT 1\nDONE: x\nOPEN:\nnone\nPROJECT 2\nDONE: x\nOPEN:\nnone",
            "PROJECT 1\nDONE: x\nOPEN:\nnone\nOPEN:\n- the fish",
            "PROJECT 1\nDONE: x",
            "PROJECT 1\nx\nOPEN:\nnone",
            "PROJECT 1\nDONE: x\nOPEN:\nthe fish",
        ):
            with self.subTest(answer), self.assertRaises(ValueError):
                accept(answer, LISTING)


class DescribeTest(unittest.TestCase):
    def printed(self, answer: str = ANSWER) -> str:
        return describe_digest(accept(answer, LISTING), LISTING, 80, PLAIN)

    def test_what_may_be_open_comes_first_in_one_list(self) -> None:
        self.assertTrue(
            self.printed().startswith(
                "What may still be open\n\n"
                "- Prune the roses. (zoo: 11111111; garden: 22222222 out of date)\n"
                "- The fish aren't bought. (zoo: 11111111)\n\n"
                "What was done\n\n/made/zoo\n    Walruses were counted.\n\n"
            ),
            self.printed(),
        )

    def test_how_many_things_were_left_undone(self) -> None:
        out = " ".join(self.printed().split())
        self.assertIn("The summaries list 3 things left undone", out)
        self.assertIn("open still: 2 items.", out)

    def test_a_project_left_out_is_named(self) -> None:
        self.assertNotIn("says nothing of", self.printed())
        out = self.printed("PROJECT 1\nDONE: x\nOPEN:\nnone")
        self.assertIn("The digest says nothing of: /made/garden", out)
        self.assertIn("Nothing, as far as the summaries show.", out)

    def test_an_item_without_a_session_says_so(self) -> None:
        self.assertIn("- fish (no session named)", self.printed(f"{DONE}OPEN:\n- fish"))


class TemporaryTest(unittest.TestCase):
    def test_folders(self) -> None:
        for name, expected in {
            "/tmp": True,
            "/private/tmp/claude/trial": True,
            "-private-tmp-claude-trial": True,
            "/private/var/folders/ab/T/x": True,
            "/tmpfiles/zoo": False,
            "/made/tmp": False,
            "-made-tmp-zoo": False,
        }.items():
            with self.subTest(name):
                self.assertEqual(digest.is_temporary(name), expected)

    def test_every_session_there_is_left_out_and_counted(self) -> None:
        trial = Project("/tmp/trial", (entry(OWN), entry(OWN)))
        bare = [Bare(OWN, "", "", folder, None, "", "") for folder in ("/tmp/trial", "/made/zoo")]
        listing = LISTING._replace(
            projects=(trial, *LISTING.projects), missing=tuple(bare), empty=tuple(bare)
        )
        kept, left_out = without_temporary(listing)
        self.assertEqual((kept.projects, left_out), (LISTING.projects, 4))
        self.assertEqual((kept.missing, kept.empty), ((bare[1],), (bare[1],)))

    def test_what_could_not_be_read_counts_only_for_sessions_that_are_kept(self) -> None:
        trial, zoo = (
            Bare(id_, "", "", folder, None, "", "")
            for id_, folder in ((OWN, "/tmp/trial"), (ZOO, "/made/zoo"))
        )
        unread = (Unread(OWN, "one"), Unread(ZOO, "two"), Unread(None, "a folder"))
        for missing, expected in (((trial,), ()), ((trial, zoo), unread[1:])):
            listing = LISTING._replace(missing=missing, unread=unread)
            self.assertEqual(without_temporary(listing)[0].unread, expected)

    def test_what_is_said_of_them(self) -> None:
        self.assertNotIn("temporary", gaps(LISTING, 0))
        self.assertIn("1 session that ran in a temporary folder is left out.", gaps(LISTING, 1))
        self.assertIn("4 sessions that ran in temporary folders are left out.", gaps(LISTING, 4))


class DigestTest(WithClaude):
    def setUp(self) -> None:
        super().setUp()
        self.transcript(record("user", "a", "how many walruses? a secret word"))
        self.harvest()
        self.summarised()
        self.replies(walrus=reply("PROJECT 1\nDONE: Counted.\nOPEN:\n- Buy fish. [11111111]"))

    def summarised(
        self, folder: Path | None = None, source: str = "USER: how many walruses? a secret word"
    ) -> None:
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
        path = (folder or self.copy().parent) / f"{OWN}.summary.json"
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
        self.assertIn("- Buy fish. (-made-up-project: 11111111)", out)
        self.assertIn("Every matching session has one.", out)
        (run,) = self.runs()
        self.assertIn("The walruses were counted", run["text"])
        self.assertNotIn("secret word", json.dumps(run["text"]))
        self.assertIn(digest.WRITER, run["arguments"])
        after = snapshot(self.home)
        self.assertEqual(after.pop(".summarising")[0], 0)  # the lock, which is empty
        self.assertEqual(after, before)

    def test_rm_is_kept_out_until_it_has_finished(self) -> None:
        lock, held = self.home / ".summarising", []
        self.digest()
        self.assertFalse(lock.exists())  # it only gave the cost

        def ask(*arguments: str) -> claude.Reply:
            with lock.open("w") as other, self.assertRaises(BlockingIOError):
                fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
            held.append(True)
            return claude.Reply("PROJECT 1\nDONE: x\nOPEN:\nnone", "", 0.02)

        with mock.patch("gleanings.claude.ask", ask):
            self.assertEqual(self.digest("--yes")[0], 0)
        self.assertEqual(held, [True])
        with lock.open("w") as other:
            fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
            said = self.refused("summarise", "--digest", "--since", "2026-01-01", "--yes")
        self.assertIn("rm is running", said)
        self.assertEqual(self.runs(), [])

    def test_another_model(self) -> None:
        self.digest("--yes", "--model", "claude-haiku-5-5")
        self.assertIn("claude-haiku-5-5", self.runs()[0]["arguments"])

    def test_sessions_that_it_does_not_cover_are_counted(self) -> None:
        self.summarised(source="something older")
        name = "-made-up-project/22222222-2222-2222-2222-222222222222.jsonl"
        self.transcript(record("user", "o", "a toaster", sessionId=name[17:53]), name=name)
        self.harvest()
        for arguments in ((), ("--yes",)):
            out = " ".join(self.digest(*arguments)[1].split())
            self.assertIn("1 matching session has none.", out)
            self.assertIn("1 summary is out of date", out)

    def test_it_says_when_the_last_harvest_was_and_what_is_waiting(self) -> None:
        for arguments in ((), ("--yes",)):
            out = self.digest(*arguments)[1]
            self.assertRegex(out, r"Last harvest: \d{4}-.*\nNot archived: nothing is new")
        self.write("-made-up-project/33333333.jsonl", b"{}\n")
        self.assertIn("Not archived: 1 new file,", self.digest()[1])
        unreadable = self.write("-made-up-project/44444444.jsonl", b"{}\n")
        unreadable.chmod(0)
        for arguments in ((), ("--yes",)):
            code, _, err = self.digest(*arguments)
            self.assertEqual(code, 1)
            self.assertIn("44444444.jsonl", err)
        shutil.rmtree(self.source)
        code, out, err = self.digest("--yes")
        self.assertEqual((code, err), (0, "cost, as claude reports it: $0.02\n"))
        self.assertIn("Last harvest: ", out)
        self.assertNotIn("Not archived", out)

    def test_a_record_of_the_last_harvest_that_cannot_be_read(self) -> None:
        (self.home / RECORD).chmod(0)
        for gone in (False, True):
            if gone:
                shutil.rmtree(self.source)
            with self.subTest(gone=gone):
                code, out, err = self.digest()
                self.assertEqual(code, 1)
                self.assertIn("the time of the last harvest can't be read", err)
                self.assertIn("Last harvest: not known", out)

    def test_a_temporary_folder_is_left_out_unless_it_is_named(self) -> None:
        self.transcript(
            record("user", "a", "how many walruses? a secret word", cwd="/tmp/trial"),
            name=f"-tmp-trial/{OWN}.jsonl",
        )
        shutil.rmtree(self.source / "-made-up-project")
        shutil.rmtree(self.archive)
        (self.home / "gleanings.db").unlink()
        self.harvest()
        self.summarised(self.archive / "-tmp-trial")
        code, out, _ = self.digest("--yes")
        self.assertEqual((code, self.runs()), (1, []))
        self.assertIn("1 session that ran in a temporary folder is left out.", out)
        code, out, _ = self.digest("--yes", "--project", "trial")
        self.assertEqual((code, len(self.runs())), (0, 1))
        self.assertNotIn("temporary", out)

    def test_a_damaged_summary_in_a_temporary_folder_does_not_make_it_fail(self) -> None:
        other = "22222222-2222-2222-2222-222222222222"
        self.transcript(
            record("user", "o", "a toaster", sessionId=other, cwd="/tmp/trial"),
            name=f"-tmp-trial/{other}.jsonl",
        )
        self.harvest()
        (self.archive / "-tmp-trial" / f"{other}.summary.json").write_text("{}")
        code, out, err = self.digest("--yes")
        self.assertEqual((code, err), (0, "cost, as claude reports it: $0.02\n"))
        self.assertIn("1 session that ran in a temporary folder is left out.", out)
        code, _, err = self.digest("--project", "trial")
        self.assertEqual(code, 1)
        self.assertIn("summary not loaded", err)

    def test_an_answer_in_the_wrong_form_is_still_shown(self) -> None:
        self.replies(walrus=reply("Fish are\nneeded\x1b[1m"))
        code, out, err = self.digest("--yes")
        self.assertEqual(code, 1)
        self.assertTrue(out.startswith("Fish are\nneeded [1m\n\n1 summary."), out)
        self.assertIn("Last harvest: ", out)
        self.assertIn("wrong form", err)
        self.assertIn("$0.02", err)

    def test_a_failure_gives_its_cost(self) -> None:
        self.replies(walrus=reply("too\x1b busy", failed=True))
        code, out, err = self.digest("--yes")
        self.assertEqual((code, out), (1, ""))
        self.assertIn("$0.02", err)
        self.assertIn("no digest: too busy", err)

    def test_a_cost_that_is_not_given(self) -> None:
        whole = json.loads(reply("PROJECT 1\nDONE: x\nOPEN:\nnone"))
        del whole["total_cost_usd"]
        self.replies(walrus=json.dumps(whole))
        code, out, err = self.digest("--yes")
        self.assertEqual((code, err), (0, "cost, as claude reports it: not known\n"))
        self.assertIn("What was done", out)

    def test_nothing_to_write_it_from(self) -> None:
        code, out, _ = self.digest("--yes", "--project", "nowhere")
        self.assertEqual(code, 1)
        self.assertTrue(out.startswith("0 summaries.\nLast harvest: "), out)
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
