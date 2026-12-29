"""Summaries, with a stand-in for the claude command. Nothing here uses the network."""

import fcntl
import json
import os
import re
import shutil
import sqlite3
import sys
import unittest
from contextlib import closing
from unittest import mock

from gleanings import claude, summarise
from gleanings.summaries import Summary, fingerprint
from gleanings.summarise import Session, accept, items
from tests.support import OWN, SESSION, Sandbox, record, snapshot

OTHER = "22222222-2222-2222-2222-222222222222"


def answer(
    goal: str = "Count walruses", decisions: str = "- Use pens", undone: str = "none"
) -> str:
    return f"GOAL: {goal}\nOUTCOME: Counted\nDECISIONS:\n{decisions}\nUNDONE:\n{undone}"


# Notes how it was run, then prints what the test left for it, chosen by a word in the text.
STAND_IN = """#!{python}
import json, os, pathlib, sys
here = pathlib.Path(__file__).parent
text = sys.stdin.read()
run = dict(arguments=sys.argv[1:], text=text, folder=os.listdir(), environment=dict(os.environ))
(here / f"run-{{os.getpid()}}.json").write_text(json.dumps(run))
replies = json.loads((here / "replies.json").read_text())
print(next((reply for word, reply in replies.items() if word in text), "no reply for this"))
"""


def reply(text: str, failed: bool = False) -> str:
    return json.dumps({"is_error": failed, "total_cost_usd": 0.02, "result": text})


class SummariseTest(Sandbox):
    def setUp(self) -> None:
        super().setUp()
        self.tools = self.root / "tools"
        self.tools.mkdir()
        stand_in = self.tools / "claude"
        stand_in.write_text(STAND_IN.format(python=sys.executable))
        stand_in.chmod(0o755)
        change = mock.patch.dict(os.environ, PATH=str(self.tools))
        change.start()
        self.addCleanup(change.stop)
        self.replies(walrus=reply(answer()))
        self.transcript(
            record("user", "a", "how many walruses? the walrus key is sk-ant-api03-" + "x" * 95),
            record("assistant", "bb", [{"type": "text", "text": "Forty."}]),
            record("user", "ccc", "added by Claude Code", isMeta=True),
            record("assistant", "dddd", [{"type": "text", "text": "aside"}], agentId="helper"),
        )
        self.harvest()

    def replies(self, **by_word: str) -> None:
        (self.tools / "replies.json").write_text(json.dumps(by_word))

    def runs(self) -> list[dict]:
        return [json.loads(path.read_text()) for path in self.tools.glob("run-*.json")]

    def rows(self, query: str) -> list[tuple]:
        with closing(sqlite3.connect(self.home / "gleanings.db")) as database:
            return database.execute(query).fetchall()

    def summarise(self, *arguments: str) -> str:
        code, out, err = self.run_command("summarise", *arguments)
        self.assertEqual(code, 0, err)
        return out

    def add_other(self, text: str = "a toaster") -> None:
        name = f"-other-project/{OTHER}.jsonl"
        self.transcript(record("user", "o", text, sessionId=OTHER, cwd="/other"), name=name)
        self.harvest()

    def test_nothing_is_sent_without_yes(self) -> None:
        before = snapshot(self.home)
        out = self.summarise(OWN)
        self.assertIn("1 session(s)", out)
        self.assertRegex(out, r"Estimated cost: (less than )?\$\d")
        self.assertEqual(self.runs(), [])
        self.assertEqual(snapshot(self.home), before)

    def test_what_is_sent(self) -> None:
        self.summarise(OWN, "--yes")
        (run,) = self.runs()
        self.assertIn("USER: how many walruses?", run["text"])
        self.assertIn("CLAUDE: Forty.", run["text"])
        for left_out in ("sk-ant", "added by Claude Code", "aside"):
            self.assertNotIn(left_out, run["text"])
        self.assertNotIn("walrus", " ".join(run["arguments"]))
        self.assertEqual(run["folder"], [])
        self.assertEqual(run["environment"]["DISABLE_PROMPT_CACHING"], "1")
        self.assertIn("--no-session-persistence", run["arguments"])
        self.assertIn("--safe-mode", run["arguments"])
        self.assertEqual(run["arguments"][run["arguments"].index("--tools") + 1], "")

    def test_summary_is_shown_stored_and_searchable(self) -> None:
        os.umask(0o022)  # as harvest has already changed it in this process
        out = self.summarise(OWN, "--yes")
        self.assertIn("Goal: Count walruses", out)
        self.assertIn("Left undone: none", out)
        self.assertIn("1 summarised", out)
        self.assertIn("Use pens", self.run_command("search", "pens")[1])
        (path,) = self.archive.rglob("*.summary.json")
        self.assertEqual(path.parent, self.copy().parent)
        self.assertEqual(path.stat().st_mode & 0o077, 0)

    def test_headline_is_stored(self) -> None:
        self.replies(walrus=reply(answer() + "\nHEADLINE: Count the walruses"))
        self.summarise(OWN, "--yes")
        (path,) = self.archive.rglob("*.summary.json")
        self.assertEqual(json.loads(path.read_text())["headline"], "Count the walruses")

    def test_headline_is_shown_searched_and_survives_a_rebuild(self) -> None:
        name = {"type": "custom-title", "customTitle": "Zoo", "sessionId": OWN}
        self.transcript(record("user", "a", "how many walruses?"), name)
        self.harvest()
        self.replies(walrus=reply(answer() + "\nHEADLINE: Census of tusked animals"))
        heading = "  Census of tusked animals\n    Title: Zoo\n"
        for _ in range(2):  # as it is written, then as it was kept
            self.assertIn(f"{heading}    {OWN}\n    Goal:", self.summarise(OWN, "--yes"))
        for _ in range(2):
            code, out, _ = self.run_command("search", "tusked")
            self.assertEqual(code, 0)
            self.assertIn(f"{heading}    /made/up\n", out)
            (self.home / "gleanings.db").unlink()
            self.harvest()

    def test_search_says_when_a_headline_is_out_of_date(self) -> None:
        stale = "\n    Headline out of date: the session has gone on since.\n"
        self.replies(walrus=reply(answer() + "\nHEADLINE: Census of tusked animals"))
        self.summarise(OWN, "--yes")
        self.assertNotIn(stale, self.run_command("search", "walruses")[1])
        more = json.dumps(record("user", "eeeee", "and a narwhal")).encode() + b"\n"
        self.write(SESSION, (self.source / SESSION).read_bytes() + more)
        self.harvest()
        self.assertIn(stale, self.run_command("search", "walruses")[1])
        (path,) = self.archive.rglob("*.summary.json")
        path.write_text(json.dumps(json.loads(path.read_text()) | {"headline": ""}))
        self.harvest()
        self.assertNotIn(stale, self.run_command("search", "walruses")[1])

    def test_replaced_headline_is_no_longer_found(self) -> None:
        self.replies(walrus=reply(answer() + "\nHEADLINE: Census of tusked animals"))
        self.summarise(OWN, "--yes")
        (path,) = self.archive.rglob("*.summary.json")
        path.write_text(json.dumps(json.loads(path.read_text()) | {"headline": "Whiskers"}))
        self.harvest()
        self.assertIn("nothing found", self.run_command("search", "tusked")[1])
        self.assertIn("  Whiskers\n", self.run_command("search", "whiskers")[1])
        with closing(sqlite3.connect(self.home / "gleanings.db")) as database:
            check = (
                "INSERT INTO passages_index (passages_index, rank) VALUES ('integrity-check', 1)"
            )
            database.execute(check)  # which fails if the index and the text differ

    def test_summary_from_before_headlines_is_still_good(self) -> None:
        self.summarise(OWN, "--yes")
        (path,) = self.archive.rglob("*.summary.json")
        older = json.loads(path.read_text())
        del older["headline"]
        path.write_text(json.dumps(older))
        self.harvest()  # which fails if anything is reported
        self.assertIn("Count walruses", self.summarise(OWN, "--yes"))
        self.assertEqual(len(self.runs()), 1)

    def test_summary_survives_a_rebuild(self) -> None:
        self.summarise(OWN, "--yes")
        query = "SELECT session, created, model, source, out_of_date, text FROM summaries"
        before = self.rows(query)
        (self.home / "gleanings.db").unlink()
        self.harvest()
        self.assertEqual(self.rows(query), before)
        self.assertEqual(before[0][4], 0)
        self.assertEqual(self.run_command("check")[0], 0)

    def test_up_to_date_summary_is_shown_not_sent_again(self) -> None:
        self.summarise(OWN, "--yes")
        self.assertIn("Count walruses", self.summarise(OWN, "--yes"))
        self.assertIn("1 already up to date", self.summarise("--project", "made", "--yes"))
        self.assertEqual(len(self.runs()), 1)

    def test_again_replaces_a_summary_that_is_up_to_date(self) -> None:
        self.summarise(OWN, "--yes")
        self.replies(walrus=reply(answer(decisions="- Use tusks")))
        self.summarise(OWN, "--again", "--model", "claude-sonnet-5-6", "--yes")
        self.assertEqual(len(self.runs()), 2)
        self.assertEqual(
            self.rows("SELECT model, out_of_date FROM summaries"), [("claude-sonnet-5-6", 0)]
        )
        self.assertIn("nothing found", self.run_command("search", "pens")[1])
        self.assertIn("Use tusks", self.run_command("search", "tusks")[1])
        self.assertEqual(len(list(self.archive.rglob("*.summary.json*"))), 1)

    def test_rm_is_kept_out_until_it_has_finished(self) -> None:
        lock, held = self.home / ".summarising", []
        self.summarise(OWN)
        self.assertFalse(lock.exists())  # it only gave the cost

        def ask(*arguments: str) -> claude.Reply:
            with lock.open("w") as other:
                fcntl.flock(other, fcntl.LOCK_SH | fcntl.LOCK_NB)  # as another summarise would
                with self.assertRaises(BlockingIOError):
                    fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
            held.append(True)
            return claude.Reply(answer(), "", 0.02)

        with mock.patch("gleanings.claude.ask", ask):
            self.summarise(OWN, "--yes")
        self.assertEqual(held, [True])
        self.assertEqual(lock.stat().st_mode & 0o077, 0)
        with lock.open("w") as other:
            fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.assertIn("rm is running", self.refused("summarise", OWN, "--again", "--yes"))
        self.assertEqual(self.runs(), [])

    def test_again_without_yes_says_what_it_would_replace(self) -> None:
        self.summarise(OWN, "--yes")
        self.add_other()
        before = snapshot(self.home)
        out = self.summarise(OWN, OTHER, "--again", "--model", "claude-sonnet-5-6")
        self.assertIn("2 session(s)", out)
        self.assertIn("summaries it would replace: 1, by claude-haiku-5-5.", out)
        self.assertIn("may still be charged", out)
        self.assertNotIn("already up to date", out)
        self.assertEqual(len(self.runs()), 1)
        self.assertEqual(snapshot(self.home), before)

    def test_again_keeps_the_old_summary_if_the_new_one_fails(self) -> None:
        self.summarise(OWN, "--yes")
        self.add_other()
        before = self.rows("SELECT * FROM summaries")
        self.replies(walrus=reply("can't help", failed=True), toaster=reply("BANANA"))
        code, _, err = self.run_command("summarise", OWN, OTHER, "--again", "--yes")
        self.assertEqual(code, 1)
        self.assertIn(f"{OWN}: can't help; its old summary is kept\n", err)
        self.assertNotIn("wrong form; its old", err)
        self.assertEqual(self.rows("SELECT * FROM summaries"), before)
        self.assertEqual(len(self.runs()), 3)  # each was sent once more, and no more than that

    def test_again_needs_ids(self) -> None:
        self.summarise(OWN, "--yes")
        with self.assertRaises(SystemExit):
            self.run_command("summarise", "--project", "made", "--again", "--yes")
        self.assertEqual(len(self.runs()), 1)

    def test_better_model_is_suggested_for_very_long_sessions(self) -> None:
        self.add_other()
        length = len("USER: a toaster")
        for limit, model, suggested in (
            (length - 1, "claude-haiku-5-5", True),
            (length, "claude-haiku-5-5", False),
            (length - 1, "claude-sonnet-5-6", False),
        ):
            with (
                self.subTest(limit=limit, model=model),
                mock.patch.object(summarise, "VERY_LONG", limit),
            ):
                out = self.summarise(OTHER, "--model", model)
                self.assertEqual(f"\n    {OTHER}\n" in out, suggested)
                self.assertEqual(
                    "first run these ids on their own with --model claude-sonnet-5-6:" in out,
                    suggested,
                )

    def test_better_model_with_again_is_not_then_replaced(self) -> None:
        advice = "with --model claude-sonnet-5-6 --again, and leave them out of this run:\n"
        for before in ("no summary", "a summary"):
            with self.subTest(before), mock.patch.object(summarise, "VERY_LONG", 1):
                out = self.summarise(OWN, "--again")
                self.assertIn(f"{advice}    {OWN}\n", out)
                self.assertNotIn("first run", out)
            self.summarise(OWN, "--yes")

    def test_model_in_a_file_is_printed_without_control_characters(self) -> None:
        self.summarise(OWN, "--yes")
        (path,) = self.archive.rglob("*.summary.json")
        path.write_text(json.dumps(json.loads(path.read_text()) | {"model": "red \x1b[31m"}))
        out = self.summarise(OWN, "--again")
        self.assertIn("by red  [31m.", out)

    def test_summary_that_was_never_loaded_is_not_paid_for_again(self) -> None:
        self.summarise(OWN, "--yes")
        with closing(sqlite3.connect(self.home / "gleanings.db")) as database, database:
            database.execute("DELETE FROM summaries")
        self.summarise(OWN, "--yes")
        self.assertEqual(len(self.runs()), 1)

    def test_grown_session_is_out_of_date_and_summarised_again(self) -> None:
        self.summarise(OWN, "--yes")
        lines = (self.source / SESSION).read_bytes()
        more = json.dumps(record("user", "eeeee", "and a narwhal")).encode() + b"\n"
        self.write(SESSION, lines + more)
        self.harvest()
        self.assertEqual(self.rows("SELECT out_of_date FROM summaries"), [(1,)])
        self.replies(narwhal=reply(answer(decisions="- Use tusks")))
        self.summarise(OWN, "--yes")
        self.assertEqual(self.rows("SELECT out_of_date FROM summaries"), [(0,)])
        self.assertIn("nothing found", self.run_command("search", "pens")[1])
        self.assertIn("Use tusks", self.run_command("search", "tusks")[1])
        self.assertEqual(self.rows("SELECT count(*) FROM summaries"), [(1,)])

    def test_name_of_a_new_summary_is_highlighted_in_a_terminal(self) -> None:
        out = self.in_terminal("summarise", OWN, "--yes", PATH=str(self.tools))
        self.assertTrue(out.startswith("\x1b[1m2026-01-01  (no title)\x1b[0m\n"), out)

    def test_choosing_sessions(self) -> None:
        self.add_other()
        self.assertIn("1 session(s)", self.summarise("--project", "OTHER"))
        self.assertIn("2 session(s)", self.summarise("--since", "2026-01-01"))
        self.assertEqual(self.summarise("--since", "2026-01-02"), "nothing done\n")
        for wrong in ([], ["no-such-id"], [OWN, "--project", "other"]):
            with self.subTest(wrong), self.assertRaises(SystemExit):
                self.run_command("summarise", *wrong)

    def test_a_failure_stops_no_other_session_and_stores_nothing(self) -> None:
        self.add_other()
        failures = {
            "refused": reply("API Error: can't help\nwith this", failed=True),
            "empty": reply(""),
            "no goal": reply(answer(goal=" ")),
            "no list": reply(answer(undone="The toaster.")),
            "empty list": reply(answer(decisions="")),
            "missing part": reply("GOAL: g\nOUTCOME: o\nDECISIONS:\nnone"),
            "something before it": reply("Here it is.\n" + answer()),
            "another form": reply("BANANA"),
            "not JSON": "Segmentation fault",
            "another shape of JSON": "[1]",
        }
        for name, failure in failures.items():
            with self.subTest(name):
                self.replies(toaster=failure, walrus=reply(answer()))
                code, _, err = self.run_command("summarise", "--since", "2026-01-01", "--yes")
                self.assertEqual(code, 1)
                self.assertIn(f"not summarised: {OTHER}: ", err)
                self.assertEqual(self.rows("SELECT session FROM summaries"), [(OWN,)])
                self.assertEqual(len(list(self.archive.rglob("*.summary.json*"))), 1)

    def test_cost_of_a_failure_is_counted(self) -> None:
        self.replies(walrus=reply("no", failed=True))
        self.assertIn("$0.02", self.run_command("summarise", OWN, "--yes")[2])

    def test_without_claude_nothing_is_started(self) -> None:
        (self.tools / "claude").unlink()
        self.summarise(OWN)
        with self.assertRaises(SystemExit):
            self.run_command("summarise", OWN, "--yes")

    def test_damaged_summary_is_reported_and_can_be_made_again(self) -> None:
        self.summarise(OWN, "--yes")
        (path,) = self.archive.rglob("*.summary.json")
        whole = json.loads(path.read_text())
        wrong = [whole | {name: None} for name in whole] + [
            whole | {"created": 5},
            whole | {"model": []},
            whole | {"goal": "\ud800"},
            whole | {"decisions": "abc"},
            whole | {"undone": [1]},
        ]
        for damage in ("{", "[]", '{"goal": "g"}', *map(json.dumps, wrong)):
            path.write_text(damage)
            with self.subTest(damage):
                code, _, err = self.run_command("harvest")
                self.assertEqual(code, 1)
                self.assertIn("summary not loaded", err)
        self.assertIn("summary not loaded", self.run_command("summarise", OWN)[2])
        self.summarise(OWN, "--yes")
        self.assertEqual(self.rows("SELECT count(*) FROM summaries"), [(1,)])
        self.harvest()

    def test_symlinked_folder_is_not_written_through(self) -> None:
        folder = self.copy().parent
        folder.rename(self.root / "elsewhere")
        folder.symlink_to(self.source / "-made-up-project")
        before = snapshot(self.source)
        self.assertEqual(self.run_command("summarise", OWN, "--yes")[0], 1)
        self.assertEqual(snapshot(self.source), before)
        self.assertEqual(self.runs(), [])

    def test_folder_that_cannot_be_written_costs_nothing(self) -> None:
        folder = self.copy().parent
        folder.chmod(0)
        self.addCleanup(folder.chmod, 0o700)
        self.assertEqual(self.run_command("summarise", OWN, "--yes")[0], 1)
        self.assertEqual(self.runs(), [])

    def test_archive_among_the_transcripts_is_refused(self) -> None:
        self.archive.rename(self.source / "inside")
        self.archive.symlink_to(self.source / "inside")
        before = snapshot(self.source)
        with self.assertRaises(SystemExit):
            self.run_command("summarise", OWN, "--yes")
        self.assertEqual(snapshot(self.source), before)
        self.assertEqual(self.runs(), [])

    def test_transcripts_may_have_gone(self) -> None:
        shutil.rmtree(self.source)
        self.assertIn("1 summarised", self.summarise(OWN, "--yes"))

    def test_broken_text_in_an_answer_is_replaced(self) -> None:
        self.replies(walrus=reply(answer(goal="half \ud800")))
        self.assertIn("Goal: half ?", self.summarise(OWN, "--yes"))
        self.harvest()

    def test_the_latest_of_two_summaries_is_used(self) -> None:
        self.summarise(OWN, "--yes")
        (path,) = self.archive.rglob("*.summary.json")
        older = json.loads(path.read_text()) | {"created": "2020-01-01T00:00:00Z", "goal": "Old"}
        for project in ("-a", "-z"):  # before and after the other, in the order they are found
            (self.archive / project).mkdir()
            (self.archive / project / path.name).write_text(json.dumps(older))
        self.harvest()
        ((text,),) = self.rows("SELECT text FROM summaries")
        self.assertIn("Count walruses", text)

    def test_conversation_is_in_the_order_it_happened(self) -> None:
        self.transcript(record("user", "zz", "walrus two"), record("user", "y", "walrus one"))
        self.harvest()
        self.summarise(OWN, "--yes")
        text = self.runs()[0]["text"]
        self.assertLess(text.index("walrus one"), text.index("walrus two"))

    def test_session_with_nothing_said_is_not_sent(self) -> None:
        name = f"-other-project/{OTHER}.jsonl"
        self.transcript(record("user", "o", "added", sessionId=OTHER, isMeta=True), name=name)
        self.harvest()
        self.assertIn("1 with nothing to summarise", self.summarise(OTHER, "--yes"))
        self.assertEqual(self.runs(), [])

    def test_summary_is_kept_while_a_harvest_is_running(self) -> None:
        with (self.home / ".lock").open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            code, _, err = self.run_command("summarise", OWN, "--yes")
        self.assertEqual(code, 0)
        self.assertIn("the next one will load the summaries", err)
        self.assertEqual(self.rows("SELECT count(*) FROM summaries"), [(0,)])
        self.harvest()
        self.assertEqual(self.rows("SELECT count(*) FROM summaries"), [(1,)])

    def test_answer_without_a_cost_is_kept(self) -> None:
        whole = json.loads(reply(answer()))
        for without in (whole | {"total_cost_usd": None}, {"result": whole["result"]}):
            with self.subTest(without):
                self.replies(walrus=json.dumps(without))
                code, out, err = self.run_command("summarise", OWN, "--yes")
                self.assertEqual(code, 0)
                self.assertIn("1 summarised", out)
                self.assertIn("not counting 1 session(s) whose cost isn't known", err)
                (path,) = self.archive.rglob("*.summary.json")
                path.unlink()

    def test_error_without_a_cost_is_shown(self) -> None:
        self.replies(walrus=json.dumps({"is_error": True, "result": "Not logged in"}))
        self.assertIn("Not logged in", self.run_command("summarise", OWN, "--yes")[2])

    def test_no_answer_in_time_has_an_unknown_cost(self) -> None:
        slow = f"#!{sys.executable}\nimport time\ntime.sleep(60)\n"
        (self.tools / "claude").write_text(slow)
        with mock.patch.object(claude, "TIMEOUT", 0.2):
            code, _, err = self.run_command("summarise", OWN, "--yes")
        self.assertEqual(code, 1)
        self.assertIn("no answer after", err)
        self.assertIn("not counting 1 session(s) whose cost isn't known", err)

    def test_control_characters_are_not_printed(self) -> None:
        self.replies(walrus=reply(answer(goal="red \x1b[31m")))
        self.assertNotIn("\x1b", self.summarise(OWN, "--yes"))


class AnswerTest(unittest.TestCase):
    def test_items_are_kept_whole(self) -> None:
        text = '\n- Use `a - b`: "quoted"\n- One that\n  runs on\n'
        self.assertEqual(items(text), ('Use `a - b`: "quoted"', "One that runs on"))

    def test_no_items(self) -> None:
        for text in ("none", "\nNone.\n", "- none"):
            self.assertEqual(items(text), ())


class HeadlineTest(unittest.TestCase):
    def accept(self, text: str) -> Summary:
        return accept(Session(OWN, "-zoo", "2026-01-01", "", "walrus"), "a-model", text)

    def test_headline_is_apart_from_what_was_left_undone(self) -> None:
        for undone, expected in (("- Feed them\n- Count again", 2), ("none", 0)):
            with self.subTest(undone):
                summary = self.accept(answer(undone=undone) + "\nHEADLINE: Count the walruses")
                self.assertEqual(len(summary.undone), expected)
                self.assertEqual(summary.headline, "Count the walruses")

    def test_answer_without_a_headline_is_kept(self) -> None:
        for ending in ("", "\nHEADLINE:", "\nHEADLINE: \n"):
            with self.subTest(ending):
                summary = self.accept(answer(undone="- Feed them") + ending)
                self.assertEqual((summary.undone, summary.headline), (("Feed them",), ""))

    def test_label_may_take_other_forms(self) -> None:
        for label in (
            "**HEADLINE:** ",
            "**Headline**: ",
            "Headline: ",
            "  HEADLINE: ",
            "HEADLINE :",
        ):
            for undone, expected in (("- Feed them", ("Feed them",)), ("none", ())):
                with self.subTest(label, undone=undone):
                    summary = self.accept(f"{answer(undone=undone)}\n{label}Count the walruses")
                    self.assertEqual(summary.undone, expected)
                    self.assertEqual(summary.headline, "Count the walruses")

    def test_item_about_a_headline_is_still_an_item(self) -> None:
        undone = "- Headline: choose one\n- Write the headline: soon"
        summary = self.accept(answer(undone=undone) + "\nHEADLINE: Count the walruses")
        self.assertEqual(summary.undone, ("Headline: choose one", "Write the headline: soon"))
        self.assertEqual(summary.headline, "Count the walruses")

    def test_what_surrounds_a_headline_is_dropped(self) -> None:
        for given in ("{}.", '"{}"', '"{}."', '"{}".', "'{}'", "“{}”", "‘{}’", "**{}**", "\n- {}"):
            with self.subTest(given):
                headline = given.format("Count the walruses")
                summary = self.accept(f"{answer()}\nHEADLINE: {headline}")
                self.assertEqual(summary.headline, "Count the walruses")

    def test_what_belongs_to_a_headline_is_kept(self) -> None:
        for headline in (
            '"Walrus" renamed to "otter"',
            "`list` shows walruses",
            "--full lists the walrus's food",
            ".gitignore for docs/**",
            "Counting walruses...",
        ):
            with self.subTest(headline):
                summary = self.accept(f"{answer()}\nHEADLINE: {headline}")
                self.assertEqual(summary.headline, headline)

    def test_only_one_line_is_taken(self) -> None:
        for given in ("Count  the walruses\n\nI hope this helps.", "\nCount the walruses"):
            with self.subTest(given):
                summary = self.accept(f"{answer()}\nHEADLINE: {given}")
                self.assertEqual(summary.headline, "Count the walruses")


class EstimateTest(unittest.TestCase):
    def test_long_texts_cost_more_a_token(self) -> None:
        short, long = (claude.estimate("claude-haiku-5-5", n) for n in (200_000, 400_000))
        self.assertGreater(long, short * 5)

    def test_models_named_have_prices(self) -> None:
        self.assertLessEqual({summarise.DEFAULT, summarise.BETTER}, claude.PRICES.keys())

    def test_every_price_is_a_model_id(self) -> None:
        for model in claude.PRICES:
            self.assertTrue(re.fullmatch(r"claude-[a-z]+-\d-\d", model))

    def test_fingerprint_takes_any_text(self) -> None:
        self.assertNotEqual(fingerprint("\ud800"), fingerprint(""))


if __name__ == "__main__":
    unittest.main()
