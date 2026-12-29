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

**Why:** the project's own test command is run by hand in a terminal, where these show up.

**How to apply:** run changed test modules under a pseudo-terminal (`pty.fork`, with TIOCSWINSZ set and
COLUMNS unset) as well as piped, and run new commands with `-W error::DeprecationWarning`. See also
[[silent-omissions-and-path-guards]].
