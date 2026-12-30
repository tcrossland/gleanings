"""What reaches the database from transcripts."""

import contextlib
import json
import os
import shutil
import sqlite3
from unittest import mock

from gleanings import database
from tests.support import OWN, SESSION, Sandbox, call, record, result


class DatabaseTest(Sandbox):
    def rows(self, query: str) -> list[tuple]:
        with contextlib.closing(sqlite3.connect(self.home / "gleanings.db")) as connection:
            return connection.execute(query).fetchall()

    def everything(self) -> list[list[tuple]]:
        tables = "files", "sessions", "messages", "calls", "passages", "passages_index"
        return [self.rows(f"SELECT * FROM {table} ORDER BY 1") for table in tables]

    def test_what_is_kept(self) -> None:
        self.transcript(
            record("user", "a", "a prompt", origin={"kind": "human"}),
            record("assistant", "bb", [{"type": "thinking", "thinking": "hidden"}]),
            record("assistant", "ccc", [{"type": "text", "text": "a reply"}]),
            call("dddd", "Bash", command="make test"),
            result("eeeee", "dddd", True),
            call("ffffff", "Read", file_path="/made/up/file"),
            record("user", "ggggggg", "added by Claude Code", isMeta=True),
            record("user", "hhhhhhhh", "what went before", isCompactSummary=True),
            call("iiiiiiiii", "NotebookEdit", notebook_path="/made/up/book"),
            call("jjjjjjjjjj", "Grep", path="/made/up/folder"),
            {"type": "ai-title", "aiTitle": "Suggested", "sessionId": OWN},
            {"type": "custom-title", "customTitle": "Chosen", "sessionId": OWN},
            {"type": "ai-title", "aiTitle": "Suggested again", "sessionId": OWN},
            {"type": "cost-state", "totalCostUSD": 1, "sessionId": OWN},
            {"type": "cost-state", "totalCostUSD": 2.5, "sessionId": OWN},
        )
        self.assertIn("1 loaded into the database", self.harvest())
        self.assertEqual(
            self.rows("SELECT uuid, role, origin, text FROM messages ORDER BY uuid"),
            [
                ("a", "user", "human", "a prompt"),
                ("bb", "assistant", None, None),
                ("ccc", "assistant", None, "a reply"),
                ("dddd", "assistant", None, None),
                ("eeeee", "user", None, None),
                ("ffffff", "assistant", None, None),
                ("ggggggg", "user", "meta", "added by Claude Code"),
                ("hhhhhhhh", "user", "summary", "what went before"),
                ("iiiiiiiii", "assistant", None, None),
                ("jjjjjjjjjj", "assistant", None, None),
            ],
        )
        self.assertEqual(
            self.rows("SELECT tool, command, path, failed FROM calls ORDER BY time"),
            [
                ("Bash", "make test", None, 1),
                ("Read", None, "/made/up/file", None),
                ("NotebookEdit", None, "/made/up/book", None),
                ("Grep", None, "/made/up/folder", None),
            ],
        )
        times = "2026-01-01T00:00:01.000Z", "2026-01-01T00:00:10.000Z"
        self.assertEqual(
            self.rows("SELECT * FROM sessions"),
            [
                (
                    OWN,
                    "-made-up-project",
                    "/made/up",
                    "main",
                    "Chosen",
                    *times,
                    2.5,
                    0,
                    None,
                    times[1],
                )
            ],
        )

    def test_prompt_sent_while_claude_was_working_is_kept(self) -> None:
        queued = {"type": "queued_command", "prompt": "also this", "origin": {"kind": "human"}}
        self.transcript(record("attachment", "a", None, attachment=queued))
        self.harvest()
        self.assertEqual(
            self.rows("SELECT role, origin, text FROM messages"), [("user", "human", "also this")]
        )

    def test_index_finds_messages_and_commands(self) -> None:
        self.transcript(
            record("user", "a", "find the walrus"), call("bb", "Bash", command="ls otter")
        )
        self.harvest()
        found = """SELECT p.text FROM passages_index JOIN passages p ON p.id = passages_index.rowid
            WHERE passages_index MATCH """
        self.assertEqual(self.rows(f"{found} 'walrus'"), [("find the walrus",)])
        self.assertEqual(self.rows(f"{found} 'otter'"), [("ls otter",)])

    def test_growing_session_matches_a_rebuild(self) -> None:
        first = record("user", "a", "one"), call("bb", "Bash", command="make")
        self.transcript(*first)
        self.harvest()
        self.assertEqual(self.rows("SELECT failed FROM calls"), [(None,)])
        self.transcript(*first, result("ccc", "bb", False), record("user", "dddd", "two"))
        self.assertIn("1 loaded", self.harvest())
        self.assertEqual(self.rows("SELECT failed FROM calls"), [(0,)])
        self.assertNotIn("loaded", self.harvest())
        query = """SELECT m.uuid, m.text, s.ended FROM messages m JOIN sessions s
            ON s.id = m.session ORDER BY 1"""
        grown = self.rows(query)
        (self.home / "gleanings.db").unlink()
        self.harvest()
        self.assertEqual(self.rows(query), grown)
        rebuilt = self.everything()
        (self.home / "gleanings.db").unlink()
        self.harvest()
        self.assertEqual(self.everything(), rebuilt)

    def test_fork_leaves_what_it_shares_with_the_session_it_came_from(self) -> None:
        fork = "00000000-0000-0000-0000-000000000000"
        shared = [record("user", "a", "shared"), call("bb", "Bash", command="make")]
        self.transcript(*shared)
        self.harvest()
        self.transcript(
            {
                "type": "derived-from",
                "sessionId": fork,
                "sessions": [
                    {"type": "unknown", "via": "launch"},
                    {"type": "claude_code_session", "via": "fork", "id": OWN},
                    {"type": "claude_code_session", "via": "compact", "id": fork},
                ],
            },
            *(line | {"sessionId": fork} for line in shared),
            record("user", "ccc", "only in the fork", sessionId=fork),
            name=f"-made-up-project/{fork}.jsonl",
        )
        self.harvest()
        self.transcript(*shared, record("user", "dddd", "after the fork"))  # so it changed last
        self.harvest()
        query = "SELECT text, session FROM passages ORDER BY text"
        grown = self.rows(query)
        self.assertEqual(
            grown,
            [("after the fork", OWN), ("make", OWN), ("only in the fork", fork), ("shared", OWN)],
        )
        self.assertEqual(self.rows("SELECT * FROM ancestors"), [(fork, OWN)])
        (self.home / "gleanings.db").unlink()
        self.harvest()
        self.assertEqual(self.rows(query), grown)

    def test_incomplete_cost_is_marked_however_it_was_loaded(self) -> None:
        lines = [
            record("user", "a", "text"),
            {"type": "cost-state", "totalCostUSD": 2, "sessionId": OWN},
            {
                "type": "cost-state",
                "totalCostUSD": 3,
                "sessionId": OWN,
                "hasUnknownModelCost": True,
            },
        ]
        self.transcript(*lines[:2])
        self.harvest()
        query = "SELECT cost, cost_incomplete FROM sessions"
        self.assertEqual(self.rows(query), [(2, 0)])
        self.transcript(*lines)
        self.transcript(record("user", "bb", "no cost here"), name=f"-moved/{OWN}.jsonl")
        self.harvest()
        self.assertEqual(self.rows(query), [(3, 1)])
        (self.home / "gleanings.db").unlink()
        self.harvest()
        self.assertEqual(self.rows(query), [(3, 1)])

    def test_session_continued_elsewhere_is_described_by_its_last_part(self) -> None:
        self.transcript(record("user", "aaa", "later", cwd="/new"), name=f"-new/{OWN}.jsonl")
        self.transcript(  # it ended first, though its file changed last
            record("user", "a", "earlier", cwd="/old"),
            {"type": "custom-title", "customTitle": "Kept", "sessionId": OWN},
            name=f"-old/{OWN}.jsonl",
        )
        self.harvest()
        self.assertEqual(
            self.rows("SELECT project, directory, title FROM sessions"), [("-new", "/new", "Kept")]
        )

    def test_description_does_not_depend_on_which_part_was_loaded_last(self) -> None:
        self.transcript(record("user", "aaa", "later", cwd="/new"), name=f"-new/{OWN}.jsonl")
        self.harvest()
        self.transcript(
            record("user", "a", "earlier", cwd="/old"),
            {"type": "custom-title", "customTitle": "Kept", "sessionId": OWN},
            name=f"-old/{OWN}.jsonl",
        )
        self.transcript(  # it ends last of all, but isn't the session's own
            record("user", "bbbbb", "text", agentId="z", cwd="/else"),
            name=f"-new/{OWN}/subagents/agent-z.jsonl",
        )
        self.harvest()
        query = "SELECT project, directory, title FROM sessions"
        self.assertEqual(self.rows(query), [("-new", "/new", "Kept")])
        (self.home / "gleanings.db").unlink()
        self.harvest()
        self.assertEqual(self.rows(query), [("-new", "/new", "Kept")])

    def test_shared_record_of_unknown_origin_stays_where_it_was_found_first(self) -> None:
        other = "00000000-0000-0000-0000-000000000000"
        self.transcript(record("user", "a", "shared"))
        self.transcript(
            record("user", "a", "shared", sessionId=other), name=f"-made-up-project/{other}.jsonl"
        )
        self.harvest()
        self.assertEqual(self.rows("SELECT session FROM messages"), [(OWN,)])

    def test_session_known_from_subagents_alone_spans_them_all(self) -> None:
        for agent, uuid in (("x", "a"), ("y", "bbbb"), ("z", "cc")):
            self.transcript(
                record("user", uuid, "text", agentId=agent),
                name=f"-made-up-project/{OWN}/subagents/agent-{agent}.jsonl",
            )
        self.harvest()
        self.assertEqual(
            self.rows("SELECT started, ended, cost, cost_incomplete, described FROM sessions"),
            [("2026-01-01T00:00:01.000Z", "2026-01-01T00:00:04.000Z", None, None, None)],
        )

    def test_saved_tool_output_is_not_a_transcript(self) -> None:
        line = record("user", "a", "output that looks like a record")
        self.transcript(line, name=f"-made-up-project/{OWN}/tool-results/b.jsonl")
        self.harvest()
        self.assertEqual(self.rows("SELECT * FROM messages"), [])

    def test_history_outlives_its_transcript(self) -> None:
        self.transcript(record("user", "a", "the first history"))
        self.harvest()
        self.transcript(record("user", "bb", "rewritten"))
        self.harvest()
        (self.source / SESSION).unlink()
        self.write("-other/x.txt", b"x")
        for _ in range(2):
            self.harvest()
            self.assertEqual(
                self.rows("SELECT text FROM messages ORDER BY uuid"),
                [("the first history",), ("rewritten",)],
            )
            (self.home / "gleanings.db").unlink()

    def test_records_in_several_transcripts_are_kept_once(self) -> None:
        shared = record("user", "a", "shared")
        self.transcript(shared, {"type": "cost-state", "totalCostUSD": 3, "sessionId": OWN})
        fork = "22222222-2222-2222-2222-222222222222"
        self.transcript(
            shared | {"sessionId": fork},
            record("user", "bb", "only in the fork", sessionId=fork),
            name=f"-made-up-project/{fork}.jsonl",
        )
        # The same session, continued from another folder.
        self.transcript(
            shared,
            record("user", "ccc", "continued"),
            {"type": "cost-state", "totalCostUSD": 4, "sessionId": OWN},
            name=f"-moved/{OWN}.jsonl",
        )
        self.harvest()
        self.assertEqual(
            self.rows("SELECT session, text FROM messages ORDER BY uuid"),
            [(OWN, "shared"), (fork, "only in the fork"), (OWN, "continued")],
        )
        self.assertEqual(
            self.rows("SELECT id, project, cost FROM sessions ORDER BY id"),
            [(OWN, "-moved", 4), (fork, "-made-up-project", None)],
        )

    def test_subagent_text_belongs_to_its_parent(self) -> None:
        self.transcript(record("user", "a", "prompt"))
        self.transcript(
            record("assistant", "bb", [{"type": "text", "text": "x"}], agentId="z", cwd="/else"),
            name=f"-made-up-project/{OWN}/subagents/agent-z.jsonl",
        )
        self.harvest()
        self.assertEqual(
            self.rows("SELECT session, agent FROM messages ORDER BY uuid"),
            [(OWN, None), (OWN, "z")],
        )
        self.assertEqual(self.rows("SELECT directory FROM sessions"), [("/made/up",)])

    def test_record_that_a_subagent_repeats_is_the_sessions_own(self) -> None:
        shared = record("user", "a", "prompt")
        self.transcript(  # first to change, as a subagent ends before its session does
            shared | {"agentId": "z"}, name=f"-made-up-project/{OWN}/subagents/agent-z.jsonl"
        )
        self.transcript(shared)
        self.harvest()
        self.assertEqual(self.rows("SELECT agent FROM messages"), [(None,)])

    def test_unrecognised_lines_are_reported(self) -> None:
        self.transcript(
            record("user", "a", [{"type": "text", "text": "kept"}, {"type": "hologram"}]),
            {"type": "invented"},
            {"type": "invented"},
            {"type": "assistant", "message": "not as expected"},
            ["not a record"],
        )
        with (self.source / SESSION).open("ab") as file:
            file.write(b'{"type":"user","mess')
        code, _, err = self.run_command("harvest")
        self.assertEqual(code, 0)
        for what in (
            'block type "hologram", Claude Code 9.9.9: 1',
            'record type "invented", Claude Code 9.9.9: 2',
            'record of type "assistant" in an unfamiliar form, Claude Code 9.9.9: 1',
            "record of type <NoneType> in an unfamiliar form, Claude Code 9.9.9: 1",
            "line that isn't valid JSON, Claude Code 9.9.9: 1",
        ):
            self.assertIn(f"archived, but not in the database: {what}\n", err)
        self.assertEqual(self.rows("SELECT text FROM messages"), [("kept",)])
        self.assertEqual(self.run_command("check")[0], 0)

    def test_version_of_something_unfamiliar(self) -> None:
        strange = {"type": "invented"}
        old, new = (record("user", uuid, "x", version=v) for uuid, v in (("a", "1"), ("bb", "2")))
        for lines, expected in (
            ((strange, old, new), {"1": 1}),  # the first to be seen, if none came before
            ((strange, old, strange, new, strange), {"1": 2, "2": 1}),
            ((strange,), {"unknown": 1}),
        ):
            with self.subTest(expected):
                self.transcript(*lines)
                err = self.run_command("harvest")[2]
                for version, times in expected.items():
                    self.assertIn(f'record type "invented", Claude Code {version}: {times}\n', err)
                self.assertEqual(err.count("invented"), len(expected))
                shutil.rmtree(self.home)

    def test_settings_of_a_session_are_passed_over(self) -> None:
        self.transcript(
            {"type": "permission-mode", "permissionMode": "auto", "sessionId": OWN},
            record("user", "a", "kept"),
        )
        self.assertEqual(self.run_command("harvest")[2], "")
        self.assertEqual(self.rows("SELECT text FROM messages"), [("kept",)])

    def test_unusable_values_cost_one_line_only(self) -> None:
        cost = {"type": "cost-state", "sessionId": OWN}
        half = "half \ud83d"
        bad = {
            "number for a time": record("user", "bb", "x", timestamp=1_767_225_600_000),
            "list for a session": record("user", "bb", "x", sessionId=["s"]),
            "empty session": record("user", "bb", "x", sessionId=""),
            "no session": record("user", "bb", "x", sessionId=None),
            "number for a uuid": record("user", "bb", "x") | {"uuid": 7},
            "object for an agent": record("user", "bb", "x", agentId={"id": 1}),
            "list for a version": record("user", "bb", "x", version=["1"]),
            "object for an origin": record("user", "bb", "x", origin={"kind": {}}),
            "invalid Unicode in a tool": call("bb", half, command="x"),
            "number for a call": record(
                "assistant", "bb", [{"type": "tool_use", "id": 7, "name": "x", "input": {}}]
            ),
            "list for a result's call": record(
                "user", "bb", [{"type": "tool_result", "tool_use_id": ["x"]}]
            ),
            "title of no session": {"type": "ai-title", "aiTitle": "x", "sessionId": None},
            "enormous cost": cost | {"totalCostUSD": 10**400},
            "ancestor without a name": {"type": "derived-from", "sessionId": OWN, "sessions": [{}]},
        }
        for what, line in bad.items():
            with self.subTest(what):
                self.transcript(line, record("user", "a", "kept"))
                code, _, err = self.run_command("harvest")
                self.assertEqual((code, err.count("in an unfamiliar form")), (0, 1), err)
                self.assertEqual(self.rows("SELECT text FROM messages"), [("kept",)])
                shutil.rmtree(self.home)

    def test_deeply_nested_line_costs_itself_only(self) -> None:
        kept = json.dumps(record("user", "a", "kept")).encode()
        self.write(SESSION, b"[" * 1_000_000 + b"\n" + kept)
        self.assertEqual(self.run_command("harvest")[0], 0)
        self.assertEqual(self.rows("SELECT text FROM messages"), [("kept",)])

    def test_credentials_are_not_in_the_database_file(self) -> None:
        # Put together here, so that no scanner takes this file to hold real ones.
        body = "Q7" * 40
        secrets = [
            "sk-" + "ant-api03-" + body,
            "sk-" + "proj-" + body,
            "AKIA" + body[:16],
            "ghp" + "_" + body[:36],
            "github" + "_pat_" + body,
            "glpat" + "-" + body[:20],
            "xoxb" + "-" + body,
            "hooks.slack.com" + "/services/T0/B0/" + body[:24],
            "AIza" + body[:35],
            "ya29" + "." + body,
            "sk" + "_live_" + body[:24],
            "npm" + "_" + body[:36],
            "pypi" + "-" + body,
            "hf" + "_" + body[:34],
            "dop" + "_v1_" + "a7" * 32,
            "SG" + "." + body[:22] + "." + body[:43],
            "eyJ" + body + ".eyJ" + body + "." + body,
            "-----BEGIN " + "RSA PRIVATE KEY-----\n" + body + "\n-----END RSA PRIVATE KEY-----",
            "-----BEGIN "
            + f"PGP PRIVATE KEY BLOCK-----\n{body}\n-----END PGP PRIVATE KEY BLOCK-----",
        ]
        named = [
            ("cut short: ", "-----BEGIN " + "PRIVATE KEY-----\n" + body, ". And more"),
            ("postgres://someone:", "swordfish", "@host/db"),
            ("postgres://someone:", "sword&fish;1,'x", "@host/db"),
            ("postgres://someone:", ";swordfish", "@host/db"),
            ("postgres://someone:", "p@ssw0rdlong", "@host/db"),
            ("PASSWORD=", "Zx9" * 6 + "@tail&part", " next"),
            ('curl -d "{\\"client_secret\\": \\"', "Zx9" * 6, '\\"}"'),
            ("Authorization: Bearer ", "Zx9" * 10, ""),
            ("API_TOKEN=", "Zx9" * 6, ""),
            ('"client_secret": "', "Zx9" * 6, '"'),
            ('"privateKey": "', "Zx9/" * 21 + "Zx==", '"'),
        ]
        for n, (before, secret, after) in enumerate(
            [("use ", secret, " now") for secret in secrets] + named
        ):
            with self.subTest(before=before, n=n):
                text = before + secret + after
                self.transcript(
                    record("user", f"a{n}", text, cwd=text, gitBranch=text),
                    call(f"b{n}", "Bash", command=text, file_path=text),
                    {"type": "custom-title", "customTitle": text, "sessionId": OWN},
                )
                self.harvest()
                stored = (self.home / "gleanings.db").read_bytes().lower()
                part = secret.split("\n")[1 if "\n" in secret else 0]
                self.assertNotIn(part.lower().encode(), stored)
                self.assertNotIn(part[-12:].lower().encode(), stored)
                expected = before + "[masked]" + after
                (found,) = self.rows(f"SELECT text FROM messages WHERE uuid = 'a{n}'")
                self.assertEqual(found, (expected,))

    def test_text_that_is_not_valid_unicode_is_stored(self) -> None:
        self.write(SESSION, json.dumps(record("user", "a", "half \ud83d")).encode())
        self.harvest()
        self.assertEqual(self.rows("SELECT text FROM messages"), [("half ?",)])

    def test_damaged_copy_is_reported_and_the_rest_loaded(self) -> None:
        other = "-made-up-project/22222222-2222-2222-2222-222222222222.jsonl"
        self.transcript(record("user", "a", "x" * 1000))
        self.transcript(record("user", "bb", "whole"), name=other)
        self.harvest()
        (self.home / "gleanings.db").unlink()
        whole, modified = self.copy().read_bytes(), self.copy().stat().st_mtime_ns
        self.copy().write_bytes(whole[:-6] + bytes([whole[-6] ^ 1]) + whole[-5:])
        os.utime(self.copy(), ns=(modified, modified))
        code, _, err = self.run_command("harvest")
        self.assertEqual(code, 1)
        self.assertIn(f"not loaded into the database: {SESSION}.zst", err)
        self.assertEqual(self.rows("SELECT text FROM messages"), [("whole",)])

    def test_folder_of_the_project_is_kept(self) -> None:
        zoo, shop = "-made-zoo", "-made-shop"
        aside = f"{zoo}/{OWN}/subagents/agent-a.jsonl"
        for files, expected in (
            # Each has the directories that the session was in, in a transcript of a given day.
            ({f"{zoo}/{OWN}.jsonl": (1, "/made/zoo", "/elsewhere")}, "/made/zoo"),
            ({f"{zoo}/{OWN}.jsonl": (1, "/other", "/made/zoo/docs", "/elsewhere")}, "/made/zoo"),
            ({f"{zoo}/{OWN}.jsonl": (1, "/elsewhere")}, None),
            ({f"{zoo}/{OWN}.jsonl": (1, "/elsewhere"), aside: (2, "/made/zoo")}, "/made/zoo"),
            ({aside: (1, "/made/zoo")}, "/made/zoo"),
            # The one that ended last gives the project, and only its folder will do.
            (
                {f"{zoo}/{OWN}.jsonl": (1, "/made/zoo"), f"{shop}/{OWN}.jsonl": (2, "/made/shop")},
                "/made/shop",
            ),
            ({f"{zoo}/{OWN}.jsonl": (1, "/made/zoo"), f"{shop}/{OWN}.jsonl": (2, "/other")}, None),
            ({f"{zoo}/{OWN}.jsonl": (2, "/other"), f"{shop}/{OWN}.jsonl": (1, "/made/shop")}, None),
        ):
            for names in (list(files), list(files)[::-1]):
                with self.subTest(names=names, files=files):
                    shutil.rmtree(self.source)
                    shutil.rmtree(self.home, ignore_errors=True)
                    for name in names:
                        day, *folders = files[name]
                        agent = {"agentId": "a"} if name == aside else {}
                        records = (
                            record(
                                "user",
                                f"{name}{number}",
                                "text",
                                cwd=folder,
                                timestamp=f"2026-01-0{day}T00:00:0{number}Z",
                                **agent,
                            )
                            for number, folder in enumerate(folders)
                        )
                        self.transcript(*records, name=name)
                        self.harvest()  # after each, so that they are loaded in this order
                    self.assertEqual(self.rows("SELECT folder FROM sessions"), [(expected,)])
                    before = self.rows("SELECT id, project, folder FROM sessions")
                    (self.home / "gleanings.db").unlink()
                    self.harvest()
                    self.assertEqual(self.rows("SELECT id, project, folder FROM sessions"), before)

    def test_database_of_another_version_is_rebuilt(self) -> None:
        self.transcript(record("user", "a", "text"))
        self.harvest()
        before = self.everything()
        with mock.patch.object(database, "SCHEMA_VERSION", database.SCHEMA_VERSION + 1):
            self.assertIn("1 loaded", self.harvest())
        self.assertEqual(self.everything(), before)

    def test_rebuild_that_is_cut_off_leaves_the_old_database(self) -> None:
        self.transcript(record("user", "a", "text"))
        self.harvest()
        before = self.everything()
        for failure in (KeyboardInterrupt, sqlite3.OperationalError):
            with (
                self.subTest(failure),
                mock.patch.object(database, "SCHEMA_VERSION", database.SCHEMA_VERSION + 1),
                mock.patch.object(database, "add_sessions", side_effect=failure),
                contextlib.suppress(KeyboardInterrupt),
            ):
                self.run_command("harvest")
            self.assertEqual(self.everything(), before)
            self.assertEqual(
                sorted(path.name for path in self.home.iterdir()),
                [".lock", "archive", "gleanings.db", "last-harvest"],
            )

    def test_what_is_left_of_a_rebuild_is_replaced_or_reported(self) -> None:
        self.transcript(record("user", "a", "text"))
        self.home.mkdir()
        left = self.home / "gleanings.db.new"
        left.write_bytes(b"part of a database")
        self.harvest()
        self.assertFalse(left.exists())
        self.assertEqual(self.rows("SELECT text FROM messages"), [("text",)])
        (self.home / "gleanings.db").unlink()
        left.mkdir()
        code, out, err = self.run_command("harvest")
        self.assertEqual((code, out), (1, "1 unchanged\n"))
        self.assertIn("the database wasn't updated", err)

    def test_type_of_any_kind_is_named_safely(self) -> None:
        nested = b'{"type":' + b"[" * 100_000 + b"]" * 100_000 + b"}\n"
        odd = [{"type": "\x1b[31mred" + "x" * 1000}, {"type": 7}]
        self.write(SESSION, nested + b"".join(json.dumps(line).encode() + b"\n" for line in odd))
        code, _, err = self.run_command("harvest")
        self.assertEqual(code, 0)
        self.assertIn('record type " [31mredxxx', err)
        self.assertIn("record type <int>", err)
        self.assertNotIn("\x1b", err)
        self.assertLess(len(err), 1000)

    def test_unusable_database_does_not_stop_the_archive(self) -> None:
        self.home.mkdir()
        (self.home / "gleanings.db").write_bytes(b"not a database, " * 100)
        code, out, err = self.run_command("harvest")
        self.assertEqual(code, 1)
        self.assertIn("1 copied", out)
        self.assertIn("the database wasn't updated", err)

    def test_database_is_private(self) -> None:
        self.harvest()
        self.assertEqual((self.home / "gleanings.db").stat().st_mode & 0o077, 0)

    def test_unreadable_archive_folder_is_reported(self) -> None:
        self.transcript(record("user", "a", "text"))
        self.harvest()
        closed = self.archive / "-gone"
        closed.mkdir(mode=0)
        self.addCleanup(closed.chmod, 0o700)
        code, _, err = self.run_command("harvest")
        self.assertEqual(code, 1)
        self.assertIn("in the archive, unreadable (Permission denied)", err)
