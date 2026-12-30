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

- **Asking the stream itself** (2026-12-29, range 22f95f6..5b6a400). `cli.own_style` calls
  `sys.stdout.isatty()`, but Python sets `sys.stdout` to None when a command starts with it closed
  (`>&-`). `print` puts up with that and the method call doesn't. Try new uses of a stream that way.
  In the `rm` review (2026-12-29, 6d405e8..1b5a01f) `input` in `cli.agreed` did the same with stdin or stdout
  closed: a RuntimeError, though nothing was deleted.
- **Marks put into text and taken out again** (same review). `search.as_parts` drops U+0002 and U+0003
  that were in a transcript, where `one_line` made them spaces, so "one, mark, two" joins up. Compare
  output with the code before the change, on text that holds the marks; the test there compares with
  text that has had them removed.

- **Two groups joined again** (2026-12-30, `--json`, range 7080679..c35fda5). `as_json.describe_listing`
  joins summarised, missing and empty sessions and sorts them, but dropping the empty ones or the sort
  failed no test, as the made-up sessions were in order already. Nor did losing the worktree's project in
  `describe_results`. Also check that a null for "unread" can be told from one for "none", and that
  "as they were" allows for masking.
  Fixed in 125d0de (re-run of 2026-12-30, c35fda5..deb1dfa): each of these now fails a test. `ls` reads
  summaries from their files and `search` from the database, so the two can differ until the next
  harvest: check any text that says what both give.

**Why:** the project's own test command is run by hand in a terminal, where these show up.

**How to apply:** run changed test modules under a pseudo-terminal (`pty.fork`, with TIOCSWINSZ set and
COLUMNS unset) as well as piped, and run new commands with `-W error::DeprecationWarning`. See also
[[silent-omissions-and-path-guards]].
