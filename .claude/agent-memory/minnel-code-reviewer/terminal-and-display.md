---
name: terminal-and-display
description: Ways gleanings' printed output and its tests go wrong - tests that depend on the terminal they run in, ids printed raw, warnings hidden by captured stderr
metadata:
  type: project
---

Found in the review of short ids and `list --short` (2026-12-29, range 901d9ea..89eb383). Check that
each still applies before citing it.

- **Tests that depend on the terminal.** `run_command` captures `sys.stdout`, but
  `shutil.get_terminal_size` asks `sys.__stdout__`. With `COLUMNS="0"` the listing test about cutting
  lines passed when piped and failed in a real terminal of 60 or 200 columns. An agent's recorded
  pass is always piped.
- **Ids printed raw.** Ids come from transcripts, and only have to be non-empty text. `list` and
  `show` pass them through `visible`; `describe_briefly` and `search`'s `describe` didn't.
- **Hidden warnings.** `run_command` also captures stderr, so a DeprecationWarning from Python 3.15
  (`os.path.commonprefix` in `ids.enough`) went unseen.
- **Those are fixed in 86a66cb** (re-run of 2026-12-29, 89eb383..86a66cb), except that ids are still
  printed raw by `cli.describe` (search), and in `Refused` messages such as "no such session among
  those chosen", which `whole_id` now fills with ids from the database. Taking `visible` out of
  `whole_id`'s message failed no test in test_ids or test_listing. The commit that added this note
  fixed those too, with a test. When one print of a value is fixed,
  try every other command that prints it, with an id such as "zzzz" followed by an escape code.

**Why:** the project's own test command is run by hand in a terminal, where these show up.

**How to apply:** run changed test modules under a pseudo-terminal (`pty.fork`, with TIOCSWINSZ set and
COLUMNS unset) as well as piped, and run new commands with `-W error::DeprecationWarning`. See also
[[silent-omissions-and-path-guards]].
