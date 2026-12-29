"""What the show command prints of a session, and whether its command to resume it works."""

import os
import shutil
import subprocess
from pathlib import Path
from unittest import mock

from gleanings.summaries import Summary, fingerprint, store
from tests.support import OWN, SESSION, Sandbox, call, record, snapshot

OTHER, THIRD, FOURTH = ("-".join(n * size for size in (8, 4, 4, 4, 12)) for n in "234")
SAID = "USER: Which walrus?\n\nCLAUDE: Looking.\n\nCLAUDE: def feed():\n\treturn 1\n\nUSER: Thanks"


class ShowTest(Sandbox):
    def setUp(self) -> None:
        super().setUp()
        self.user = self.root / "a user's home"
        self.folder = self.user / "my zoo"
        self.folder.mkdir(parents=True)
        change = mock.patch.dict(os.environ, HOME=str(self.user), COLUMNS="100")
        change.start()
        self.addCleanup(change.stop)
        self.add()

    def add(self, *others: object) -> None:
        def reply(uuid: str, text: str) -> dict[str, object]:
            return record("assistant", uuid, [{"type": "text", "text": text}])

        records = (
            record("user", "a", "Which walrus?"),
            reply("bb", "Looking."),
            call("ccc", "Bash", command="ls secrets"),
            reply("dddd", "def feed():\n\treturn 1"),
            record("user", "eeeee", "added by Claude Code", isMeta=True),
            record("user", "ffffff", "Thanks"),
        )
        here = {"cwd": str(self.folder)}
        self.transcript(*(one | here for one in records), *others)
        self.harvest()

    def other(self, project: str = "-elsewhere", **others: object) -> None:
        """Add a second session."""
        said = record("user", "other", "Which otter?", sessionId=OTHER) | others
        self.transcript(said, name=f"{project}/{OTHER}.jsonl")
        self.harvest()

    def summary(self, **others: object) -> Path:
        path = self.copy().parent / f"{OWN}.summary.json"
        fields = {
            "session": OWN,
            "created": "2026-03-01T00:00:00Z",
            "model": "made-up",
            "source": fingerprint(SAID),
            "goal": "Choose a walrus.",
            "outcome": "Chosen.",
            "decisions": ("Feed it",),
            "undone": (),
            "headline": "Choose a walrus to feed",
        }
        store(path, Summary(**fields | others))
        return path

    def show(self, session: str = OWN) -> str:
        code, out, err = self.run_command("show", session, "--source", str(self.source))
        self.assertEqual((code, err), (0, ""))
        return out

    def test_whole_session(self) -> None:
        self.summary()
        title = {"type": "custom-title", "customTitle": "Zoo", "sessionId": OWN}
        cost = {"type": "cost-state", "totalCostUSD": 1.5, "sessionId": OWN}
        self.add(title, cost)
        self.pad(self.source / SESSION, 5000)
        self.harvest()
        transcript = f"projects/-made-up-project/{OWN}.jsonl"
        self.assertEqual(
            self.show(),
            f"""\
2026-01-01  Choose a walrus to feed
    Title: Zoo
    {OWN}
    Directory: ~/my zoo
    Branch: main
    From 2026-01-01 00:00 to 2026-01-01 00:00 UTC
    Size: 5.0 kB
    Cost: $1.50

    Goal: Choose a walrus.
    Outcome: Chosen.
    Decisions:
    - Feed it
    Left undone: none

2026-01-01 00:00  USER

Which walrus?

2026-01-01 00:00  CLAUDE

Looking.

def feed():
\treturn 1

2026-01-01 00:00  USER

Thanks

To resume it in the folder it was last in, as its project's wasn't found:
cd ~/'my zoo' && claude --resume {self.root}/{transcript}
""",
        )

    def test_without_a_summary_or_a_cost(self) -> None:
        out = self.show()
        self.assertTrue(out.startswith(f"2026-01-01  (no title)\n    {OWN}\n"))
        self.assertIn("\n    No summary.\n", out)
        self.assertIn("\n    Cost: unknown\n", out)

    def test_cost_that_is_too_low_says_so(self) -> None:
        cost = {"totalCostUSD": 1.5, "hasUnknownModelCost": True}
        self.add({"type": "cost-state", "sessionId": OWN} | cost)
        self.assertIn("\n    Cost: at least $1.50\n", self.show())

    def test_out_of_date_summary_says_so(self) -> None:
        stale = "Out of date: the session has gone on since."
        self.summary()
        self.assertNotIn(stale, self.show())
        self.summary(source="another")
        self.assertIn(stale, self.show())

    def test_damaged_summary_is_reported(self) -> None:
        self.summary().write_text("{")
        code, out, err = self.run_command("show", OWN, "--source", str(self.source))
        self.assertEqual(code, 1)
        self.assertIn("summary not loaded", err)
        self.assertIn("Which walrus?", out)

    def test_damaged_summary_does_not_matter_beside_a_good_one(self) -> None:
        good = self.summary()
        (self.archive / "-elsewhere").mkdir()
        (self.archive / "-elsewhere" / good.name).write_text("{")
        self.assertIn("Goal: Choose a walrus.", self.show())

    def test_session_made_from_another_names_it(self) -> None:
        source = {"type": "claude_code_session", "id": OTHER}
        self.add({"type": "derived-from", "sessionId": OWN, "sessions": [source]})
        self.assertIn(f"\n    Made from: {OTHER}, which is not in the database\n", self.show())
        self.other()
        self.assertIn(f"\n    Made from: {OTHER}, which may have what came before\n", self.show())

    def test_session_where_nothing_was_said(self) -> None:
        self.transcript(
            record("user", "m", "added", sessionId=OTHER, isMeta=True),
            name=f"-made-up-project/{OTHER}.jsonl",
        )
        self.harvest()
        self.assertIn("\nNothing was said in it.\n", self.show(OTHER))

    def test_control_characters_are_not_printed(self) -> None:
        self.add(record("user", "ggggggg", "red \x1b[31m\x07"))
        out = self.show()
        self.assertIn("red  [31m \n", out)
        self.assertNotIn("\x1b", out)
        self.assertNotIn("\x07", out)

    def test_unknown_session_is_refused(self) -> None:
        with self.assertRaises(SystemExit) as stopped:
            self.run_command("show", OTHER)
        self.assertEqual(stopped.exception.code, 2)

    def test_nothing_is_changed(self) -> None:
        before = snapshot(self.root)
        self.show()
        self.assertEqual(snapshot(self.root), before)

    def resumed(self, folder: Path, session: str = OWN) -> tuple[Path, Path, bytes]:
        """Run the command printed, in a folder, with stand-ins for the programs it uses.

        Returns the folder that claude was run in, the file it was given, and what that held.
        """
        tools = self.root / "tools"
        tools.mkdir(exist_ok=True)
        for name, script in (
            ("claude", 'printf "%s\\0%s\\0" "$PWD" "$2"; cat "$2"'),
            ("zstd", '[ "$1 $2 $4" = "-d --long=27 -o" ] && echo "from $3" > "$5"'),
        ):
            (tools / name).write_text(f"#!/bin/sh\n{script}\n")
            (tools / name).chmod(0o755)
        done = subprocess.run(
            ["/bin/bash", "-c", self.show(session).splitlines()[-1]],
            cwd=folder,
            env=os.environ | {"PATH": f"{tools}:/usr/bin:/bin"},
            capture_output=True,
            check=True,
        )
        where, given, held = done.stdout.split(b"\0", 2)
        return Path(os.fsdecode(where)).resolve(), Path(os.fsdecode(given)), held

    def test_command_resumes_it_in_its_folder(self) -> None:
        transcript = self.source / SESSION
        self.assertEqual(
            self.resumed(self.root), (self.folder, transcript, transcript.read_bytes())
        )

    def test_command_goes_to_the_project_not_where_the_session_last_was(self) -> None:
        project = "".join(c if c.isalnum() else "-" for c in str(self.folder))
        inside = self.folder / "aviary"
        self.other(project, cwd=str(inside))  # which has gone
        self.assertEqual(self.resumed(self.root, OTHER)[0], self.folder)
        inside.mkdir()
        self.assertEqual(self.resumed(self.root, OTHER)[0], self.folder)

    def test_command_when_the_session_ended_outside_its_project(self) -> None:
        project = "".join(c if c.isalnum() else "-" for c in str(self.folder))
        outside = self.user / "elsewhere"
        outside.mkdir()
        self.other(project, cwd=str(outside))
        last = "To resume it in the folder it was last in, as its project's wasn't found:\n"
        self.assertIn(last, self.show(OTHER))
        self.assertEqual(self.resumed(self.root, OTHER)[0], outside)
        inside = record("user", "third", "Hello", sessionId=THIRD, cwd=str(self.folder / "aviary"))
        self.transcript(inside, name=f"{project}/{THIRD}.jsonl")
        self.harvest()
        self.assertIn("To resume it:\n", self.show(OTHER))
        self.assertEqual(self.resumed(self.root, OTHER)[0], self.folder)

    def test_folders_that_share_a_name_are_not_guessed_between(self) -> None:
        for id_, name in ((OTHER, "my-zoo"), (THIRD, "my.zoo"), (FOURTH, "last")):
            (self.root / name).mkdir()
            said = record("user", f"in-{name}", "Hello", sessionId=id_, cwd=str(self.root / name))
            project = "".join(c if c.isalnum() else "-" for c in str(self.root / "my-zoo"))
            self.transcript(said, name=f"{project}/{id_}.jsonl")
        self.harvest()
        for id_, name in ((OTHER, "my-zoo"), (THIRD, "my.zoo"), (FOURTH, "last")):
            self.assertEqual(self.resumed(self.root, id_)[0], self.root / name)
            self.assertEqual("it was last in" in self.show(id_), id_ == FOURTH)

    def test_command_copes_with_any_name(self) -> None:
        for name in (
            "tab\there",
            "no\u202fbreak",
            "it's \\n $HOME",
            "red\x1b[31m\x07",
            "new\nline",
        ):
            for parent in (self.user, self.root):
                folder = parent / name
                folder.mkdir()
                (parent / name.replace("\u202f", " ")).mkdir(exist_ok=True)
                with self.subTest(folder):
                    self.other(cwd=str(folder))
                    self.assertEqual(self.resumed(self.root, OTHER)[0], folder)
                    self.assertNotIn("\x1b", self.show(OTHER))

    def test_command_when_the_folder_is_unknown(self) -> None:
        self.other(cwd=None)
        out = self.show(OTHER)
        self.assertIn("\n    Directory: unknown\n", out)
        self.assertTrue(out.splitlines()[-1].startswith("claude --resume "))

    def test_unreadable_folder_is_not_taken_for_an_expired_transcript(self) -> None:
        folder = (self.source / SESSION).parent
        folder.chmod(0)
        self.addCleanup(folder.chmod, 0o700)
        self.assertRegex(self.show(), "It isn't clear how to resume it: .*: Permission denied")

    def test_unreadable_folder_is_named_without_control_characters(self) -> None:
        self.source = self.root / "red\x1b[31m"
        folder = (self.source / SESSION).parent
        folder.mkdir(parents=True)
        folder.chmod(0)
        self.addCleanup(folder.chmod, 0o700)
        self.assertRegex(self.show(), r"resume it: .*red \[31m.*: Permission denied")

    def test_command_when_the_folder_has_gone(self) -> None:
        self.folder.rmdir()
        self.assertIn("as its own can't be opened:\n", self.show())
        self.assertEqual(self.resumed(self.root)[:2], (self.root, self.source / SESSION))

    def test_command_when_the_transcript_has_gone(self) -> None:
        shutil.rmtree(self.source)
        self.assertIn("Its transcript has gone.", self.show())
        restored = self.user / f"{OWN}.jsonl"
        held = f"from {self.copy()}\n".encode()
        self.assertEqual(self.resumed(self.root), (self.folder, restored, held))

    def test_session_known_only_from_another_transcript_cannot_be_resumed(self) -> None:
        self.add(record("user", "h", "from elsewhere", sessionId=OTHER))
        self.assertIn("It can't be resumed", self.show(OTHER))
