"""What the ls command shows, and how."""

import json
import os
import subprocess
import sys
from pathlib import Path
from unittest import mock

from gleanings.listing import columns, home_project
from gleanings.outcome import in_units
from gleanings.summaries import Summary, fingerprint, store
from tests.support import SESSION, Sandbox, record, snapshot

FIRST, SECOND, THIRD, FOURTH, FIFTH = (
    f"{n}0000000-0000-0000-0000-000000000000" for n in (3, 2, 1, 4, 5)
)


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
        path = self.transcript(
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
        self.pad(path, 2300)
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
        code, out, err = self.run_command("ls", *arguments)
        self.assertEqual(code, 0)
        if any(one.startswith("-l") for one in arguments) or "--long" in arguments:
            self.assertEqual(err, "")
        else:
            self.assertRegex(err, r"\A\n\d+ summar(y|ies)\. [^\n]+\n\Z")
        return out

    def test_listing(self) -> None:
        self.both(FIRST, "2026-01-01")
        self.both(SECOND, "2026-01-02")
        self.harvest()
        before = snapshot(self.home)
        entry = (
            "2026-01-0{}  Title {}\n    {}\n    Size: 2.3 kB\n    Goal: Count walruses.\n    Outcome: Forty.\n"
            "    Decisions: 2, left undone: 1\n\n"
        )
        self.assertEqual(
            self.listed("-l"),
            "/made/zoo: 2 summaries, 2026-01-01 to 2026-01-02\n\n"
            + entry.format(1, 3, FIRST)
            + entry.format(2, 2, SECOND)
            + "2 summaries. Every matching session has one.\n",
        )
        self.assertEqual(snapshot(self.home), before)

    def test_headline_comes_first_with_a_title_that_differs_below(self) -> None:
        project = self.session(FIRST, "2026-01-01")
        for headline, expected in (
            ("Count the \x1b walruses", "Count the walruses\n    Title: Title 3\n"),
            ("Title 3", "Title 3\n"),
            ("", "Title 3\n"),
        ):
            self.summary(FIRST, project, headline=headline)
            self.harvest()
            for arguments in (("-l",), ("-ll",)):
                with self.subTest(headline, arguments=arguments):
                    out = self.listed(*arguments)
                    self.assertIn(
                        f"2026-01-01  {expected}    {FIRST}\n    Size: 2.3 kB\n    Goal:", out
                    )

    def test_headline_of_a_session_without_a_title(self) -> None:
        self.transcript(
            record("user", "m", "hello", sessionId=FIRST), name=f"-made-zoo/{FIRST}.jsonl"
        )
        for headline, expected in (("Count them", "Count them"), ("", "(no title)")):
            self.summary(FIRST, "-made-zoo", said="hello", headline=headline)
            self.harvest()
            with self.subTest(headline):
                self.assertIn(f"  {expected}\n    {FIRST}\n", self.listed("-l"))

    def test_full_gives_the_lists(self) -> None:
        self.both(FIRST, "2026-01-01")
        self.harvest()
        out = self.listed("-ll")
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
                out = self.listed("-l", *arguments)
                self.assertEqual({id_ for id_ in (FIRST, SECOND, THIRD) if id_ in out}, expected)

    def test_project_used_last_comes_last(self) -> None:
        self.both(FIRST, "2026-01-01", "/made/zoo")
        self.both(SECOND, "2026-01-02", "/made/shop")
        self.both(THIRD, "2026-01-03", "/made/zoo")
        self.harvest()
        headings = [line for line in self.listed("-l").splitlines() if line.startswith("/")]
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
        self.assertIn("/made/zoo: 2 summaries", self.listed("-l"))

    def test_folder_comes_from_another_session_if_this_one_ended_elsewhere(self) -> None:
        self.both(FIRST, "2026-01-01", "/somewhere/else", project="-made-zoo")
        self.harvest()
        self.assertIn("-made-zoo: 1 summary", self.listed("-l"))
        self.session(SECOND, "2026-01-02", "/made/zoo/docs", project="-made-zoo")
        self.harvest()
        self.assertIn("/made/zoo: 1 summary", self.listed("-l"))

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
        self.assertTrue(self.listed("-l").endswith("\n1 summary. 1 matching session has none.\n"))
        self.transcript(
            record("user", "meta", "added", isMeta=True, sessionId=THIRD),
            name=f"-made-zoo/{THIRD}.jsonl",
        )
        self.harvest()
        self.assertIn("1 matching session had nothing to summarise.", self.listed("-l"))

    def test_short_has_a_line_for_each_session_in_order_of_time(self) -> None:
        self.summary(FIRST, self.session(FIRST, "2026-01-01"), headline="Count them all")
        long = "/made/up/a-very-long-name-of-a-folder"
        project = self.both(SECOND, "2026-01-02", long).parent.name
        self.pad(self.source / project / f"{SECOND}.jsonl", 12_000_000)
        self.summary(THIRD, self.session(THIRD, "2026-01-03"), source="another")
        self.session(FOURTH, "2026-01-04")
        time = "2026-01-05T00:00:00Z"
        silent = self.transcript(  # where nothing was said
            record("user", "meta", "x", sessionId=FIFTH, isMeta=True, timestamp=time),
            name=f"-made-up/{FIFTH}.jsonl",
        )
        self.pad(silent, 500)
        self.harvest()
        self.assertEqual(
            self.listed(),
            """\
2026-01-01  30000000  2.3 kB  zoo                       Count them all
2026-01-02  20000000   12 MB  …y-long-name-of-a-folder  Title 2
2026-01-03  10000000  2.3 kB  zoo                       (out of date) Title 1
2026-01-04  40000000  2.3 kB  zoo                       (no summary) Title 4
2026-01-05  50000000   500 B  up                        (no summary) (no title)
""",
        )
        self.assertEqual(
            self.run_command("ls")[2],
            "\n3 summaries. 1 matching session has none. "
            "1 matching session had nothing to summarise.\n",
        )
        one = self.listed("--project", "zoo", "--until", "2026-01-01")
        self.assertEqual(one.splitlines()[0], "2026-01-01  30000000  2.3 kB  zoo  Count them all")
        self.assertEqual(self.listed("--since", "2026-01-05").count("\n"), 1)

    def test_short_prints_only_sessions_for_other_commands_to_read(self) -> None:
        self.both(FIRST, "2026-01-01")
        self.session(SECOND, "2026-01-02", "/made/shop")
        self.harvest()
        ids = [line.split()[1] for line in self.listed().split("\n")[:-1]]
        self.assertEqual(ids, [FIRST[:8], SECOND[:8]])
        self.assertEqual(
            self.run_command("ls", "--project", "aquarium"), (1, "", "nothing found\n")
        )

    def test_short_cuts_lines_to_a_terminal_and_not_otherwise(self) -> None:
        self.summary(FIRST, self.session(FIRST, "2026-01-01"), headline="Count " * 40)
        self.harvest()
        with mock.patch.dict(os.environ, COLUMNS="58"):
            line, *_ = self.listed().splitlines()
            self.assertEqual(line, "2026-01-01  30000000  2.3 kB  zoo  Count Count Count Coun…")
        elsewhere = mock.patch("os.get_terminal_size", side_effect=OSError)
        with elsewhere, mock.patch.dict(os.environ, COLUMNS="0"):
            line, *_ = self.listed().splitlines()
            self.assertTrue(line.endswith("Count " * 39 + "Count"))

    def test_short_allows_for_characters_that_take_two_columns(self) -> None:
        self.summary(FIRST, self.session(FIRST, "2026-01-01"), headline="海" * 40)
        other = self.session(SECOND, "2026-01-02", "/made/動物園", project="-made----")
        self.summary(SECOND, other, headline="Count")
        self.harvest()
        with mock.patch.dict(os.environ, COLUMNS="58"):
            wide, other, *_ = self.listed().splitlines()
        # 38 columns before the name, 9 characters of two columns each, and one for the "…"
        self.assertEqual(wide, f"2026-01-01  30000000  2.3 kB  zoo     {'海' * 9}…")
        self.assertEqual(other, "2026-01-02  20000000  2.3 kB  動物園  Count")

    def test_accents_added_to_a_character_take_no_columns(self) -> None:
        self.assertEqual([columns(text) for text in ("e\u0301", "é", "海", "")], [1, 1, 2, 0])

    def test_short_prints_no_control_characters(self) -> None:
        self.session("\x1b[31m-made-up", "2026-01-01")
        self.harvest()
        self.assertNotIn("\x1b", self.listed())

    def test_short_shows_enough_of_each_id_to_tell_it_from_all_others(self) -> None:
        close = f"{FIRST[:-1]}1"
        self.both(FIRST, "2026-01-01")
        self.both(close, "2026-01-02")
        self.both(SECOND, "2026-01-03")
        self.harvest()
        only, *_ = self.listed("--until", "2026-01-01").splitlines()
        self.assertEqual(only.split()[1], FIRST)
        for line in self.listed().splitlines()[:3]:
            code, out, _ = self.run_command("show", line.split()[1])
            self.assertEqual((code, out[:10]), (0, line[:10]))

    def test_size_is_the_originals_and_outlives_it(self) -> None:
        path = self.source / self.session(FIRST, "2026-01-01") / f"{FIRST}.jsonl"
        self.pad(path, 40_000)
        self.write(f"{path.parent.name}/{FIRST}/tool-results/big.txt", b"x" * 90_000)
        self.harvest()
        self.assertLess(self.copy(f"{path.parent.name}/{FIRST}.jsonl").stat().st_size, 4000)
        path.unlink()
        self.assertIn(f"  {FIRST[:8]}  40 kB  zoo  ", self.listed())

    def test_size_that_cannot_be_read_is_a_question_mark(self) -> None:
        damaged = self.copy(f"{self.session(FIRST, '2026-01-01')}/{FIRST}.jsonl")
        self.transcript(  # a session known only from a subagent
            record("user", "m", "x", sessionId=SECOND, cwd="/made/zoo"),
            name=f"-made-zoo/{SECOND}/subagents/agent-a.jsonl",
        )
        self.session(THIRD, "2026-01-03")
        self.transcript(  # an id that no file could have
            record("user", "n", "x", sessionId="40000000\0", cwd="/made/zoo"),
            name="-made-zoo/other.jsonl",
        )
        self.harvest()
        damaged.write_bytes(b"not a copy")
        sizes = {line[12:16]: line[22:28] for line in self.listed().splitlines()}
        unknown = "     ?"
        self.assertEqual(
            sizes, {"3000": unknown, "2000": unknown, "1000": "2.3 kB", "4000": unknown}
        )

    def test_size_that_cannot_be_read_is_unknown_in_the_long_formats_and_show(self) -> None:
        damaged = self.copy(f"{self.both(FIRST, '2026-01-01').parent.name}/{FIRST}.jsonl")
        self.harvest()
        damaged.write_bytes(b"not a copy")
        for arguments in (("ls", "-l"), ("ls", "-ll"), ("show", FIRST)):
            with self.subTest(arguments):
                code, out, err = self.run_command(*arguments)
                self.assertEqual((code, err), (0, ""))
                self.assertIn("\n    Size: unknown\n", out)

    def test_sizes_are_given_in_units(self) -> None:
        for size, expected in (
            (0, "0 B"),
            (999, "999 B"),
            (1000, "1.0 kB"),
            (9_949, "9.9 kB"),
            (9_950, "10 kB"),
            (999_499, "999 kB"),
            (999_500, "1.0 MB"),
            (764_000_000, "764 MB"),
            (2_345_000_000, "2.3 GB"),
            (1_234_000_000_000, "1234 GB"),
        ):
            with self.subTest(size):
                self.assertEqual(in_units(size), expected)

    def test_ways_to_ask_for_each_format(self) -> None:
        self.both(FIRST, "2026-01-01")
        self.session(SECOND, "2026-01-02")
        self.harvest()
        formats = [self.listed(), self.listed("-l"), self.listed("-ll")]
        self.assertEqual(len(set(formats)), 3)
        for arguments, expected in (
            (("list",), 0),
            (("list", "-l"), 1),
            (("ls", "--long"), 1),
            (("list", "-ll"), 2),
            (("ls", "-l", "-l"), 2),
            (("ls", "--long", "--long"), 2),
            (("ls", "-lll"), 2),
        ):
            with self.subTest(arguments):
                self.assertEqual(self.run_command(*arguments)[:2], (0, formats[expected]))

    def test_options_of_0_1_0_are_refused(self) -> None:
        for option in ("--short", "--full"):
            with self.subTest(option), self.assertRaises(SystemExit) as stopped:
                self.run_command("ls", option)
            self.assertEqual(stopped.exception.code, 2)

    def test_short_lists_sessions_when_none_has_a_summary(self) -> None:
        self.session(FIRST, "2026-01-01")
        self.harvest()
        self.assertEqual(
            self.run_command("ls"),
            (
                0,
                "2026-01-01  30000000  2.3 kB  zoo  (no summary) Title 3\n",
                "\n0 summaries. 1 matching session has none.\n",
            ),
        )

    def test_nothing_to_list(self) -> None:
        self.session(FIRST, "2026-01-01")
        self.harvest()
        self.assertEqual(
            self.run_command("ls", "-l")[:2], (1, "0 summaries. 1 matching session has none.\n")
        )
        self.assertEqual(
            self.run_command("ls", "-l", "--project", "aquarium")[:2], (1, "nothing found\n")
        )

    def test_out_of_date_summary_says_so(self) -> None:
        self.both(FIRST, "2026-01-01")
        self.harvest()
        self.assertNotIn("Out of date", self.listed("-l"))
        self.session(FIRST, "2026-01-01", said="something more")
        self.summary(FIRST, "-made-zoo", said="what was said before")
        self.harvest()
        self.assertIn("    Out of date: the session has gone on since.\n", self.listed("-l"))

    def test_damaged_summary_is_reported_if_its_session_matches(self) -> None:
        self.both(FIRST, "2026-01-01")
        damaged = self.both(SECOND, "2026-01-02", "/made/shop")
        self.harvest()
        damaged.write_text(json.dumps({"goal": "only"}))
        for arguments in ((), ("-l",)):
            with self.subTest(arguments):
                code, out, err = self.run_command("ls", *arguments)
                self.assertEqual(code, 1)
                self.assertIn(SECOND, err)
                self.assertIn("Title 3", out)
                self.assertIn("1 matching session has none", out if arguments else err)
                self.listed(*arguments, "--project", "zoo")  # which reports nothing

    def test_long_text_is_wrapped_and_names_stay_whole(self) -> None:
        project = self.session(FIRST, "2026-01-01")
        name = "a-very-long/" * 12
        self.summary(FIRST, project, goal=f"{'word ' * 40}{name}\x1b[31m")
        self.harvest()
        out = self.listed("-l")
        self.assertIn(f"      {name}", out)
        self.assertNotIn("\x1b", out)
        self.assertTrue(all(len(line) <= 100 for line in out.splitlines() if name not in line))
        with mock.patch.dict(os.environ, COLUMNS="60"):
            self.assertTrue(
                all(len(line) <= 60 for line in self.listed("-l").splitlines() if name not in line)
            )

    def test_very_narrow_terminal_still_gets_whole_words(self) -> None:
        project = self.session(FIRST, "2026-01-01")
        self.summary(FIRST, project, goal="Count every walrus in the zoo.")
        self.harvest()
        with mock.patch.dict(os.environ, COLUMNS="3"):
            self.assertIn("    Goal: Count every walrus in the zoo.\n", self.listed("-l"))

    def test_title_is_printed_without_control_characters(self) -> None:
        project = self.both(FIRST, "2026-01-01").parent.name
        self.transcript(
            record("user", "m", "hello", sessionId=FIRST, cwd="/made/zoo"),
            {"type": "custom-title", "customTitle": "Red \x1b[31m\nzoo", "sessionId": FIRST},
            name=f"{project}/{FIRST}.jsonl",
        )
        self.harvest()
        self.assertIn("  Red [31m zoo\n", self.listed("-l"))

    def test_home_folder_is_shortened(self) -> None:
        self.both(FIRST, "2026-01-01", "/made/tom/zoo")
        self.both(SECOND, "2026-01-02", "/made/tomcat/zoo")
        self.harvest()
        with mock.patch.object(Path, "home", return_value=Path("/made/tom")):
            out = self.listed("-l")
        self.assertIn("~/zoo: 1 summary", out)
        self.assertIn("/made/tomcat/zoo: 1 summary", out)

    def test_folders_that_share_a_name_are_listed_by_it(self) -> None:
        self.both(FIRST, "2026-01-01", "/made/my.zoo")
        self.both(SECOND, "2026-01-02", "/made/my-zoo")
        self.harvest()
        self.assertTrue(self.listed("-l").startswith("-made-my-zoo: 2 summaries"))

    def test_unreadable_folder_is_reported(self) -> None:
        self.both(FIRST, "2026-01-01")
        closed = self.both(SECOND, "2026-01-02", "/made/shop").parent
        self.harvest()
        closed.chmod(0)
        self.addCleanup(closed.chmod, 0o700)
        for arguments in ((), ("-l",)):
            with self.subTest(arguments):
                code, out, err = self.run_command("ls", *arguments)
                self.assertEqual(code, 1)
                unread = "summaries not loaded: archive/-made-shop: Permission denied\n"
                totals = "1 summary. 1 matching session has none.\n"
                self.assertEqual(err, unread if arguments else f"{unread}\n{totals}")
                self.assertEqual(out.endswith(totals), bool(arguments))
                # which reports nothing, as none is missing there
                self.listed(*arguments, "--project", "zoo")
        self.assertIn("summaries not loaded", self.run_command("summarise", SECOND)[2])

    def test_unreadable_archive_is_reported(self) -> None:
        self.both(FIRST, "2026-01-01")
        self.harvest()
        self.archive.chmod(0)
        self.addCleanup(self.archive.chmod, 0o700)
        for arguments in ((), ("-l",)):
            with self.subTest(arguments):
                code, _, err = self.run_command("ls", *arguments)
                unread = "summaries not loaded: archive: Permission denied\n"
                totals = "" if arguments else "\n0 summaries. 1 matching session has none.\n"
                self.assertEqual((code, err), (1, f"{unread}{totals}"))

    def test_summary_of_a_session_not_in_the_database_is_counted(self) -> None:
        project = self.both(FIRST, "2026-01-01").parent.name
        self.summary(SECOND, project)
        self.harvest()
        stray = "1 more is for sessions not in the database."
        self.assertIn(stray, self.listed("-l"))
        self.assertNotIn(stray, self.listed("-l", "--project", "zoo"))

    def test_only_summaries_of_sessions_not_in_the_database(self) -> None:
        (self.source / SESSION).unlink()
        self.summary(FIRST, "-made-zoo")
        self.run_command("harvest")
        said = "0 summaries. 1 more is for sessions not in the database.\n"
        self.assertEqual(self.run_command("ls"), (1, "", said))
        self.assertEqual(self.run_command("ls", "-l"), (1, said, ""))

    def test_anything_unread_is_reported_when_all_is_asked_for(self) -> None:
        project = self.both(FIRST, "2026-01-01").parent.name
        damaged = self.summary(SECOND, project)
        self.harvest()
        damaged.write_text("{")
        code, out, err = self.run_command("ls", "-l")
        self.assertEqual(code, 1)
        self.assertIn(f"summary not loaded: {project}/{SECOND}", err)
        self.assertIn("1 summary. Every matching session has one.", out)
        self.listed("-l", "--project", "zoo")  # which reports nothing

    def test_reader_that_stops_early_is_not_an_error(self) -> None:
        project = self.session(FIRST, "2026-01-01")
        command = [sys.executable, "-m", "gleanings", "ls", "-l", "--home", str(self.home)]
        for words in (1, 100_000):  # less than Python holds back before it writes, and more
            self.summary(FIRST, project, goal="word " * words)
            self.harvest()
            unread, output = os.pipe()
            os.close(unread)
            with self.subTest(words), open(output, "wb") as closed:
                ran = subprocess.run(command, stdout=closed, stderr=subprocess.PIPE, check=False)
                self.assertEqual((ran.returncode, ran.stderr), (0, b""))
