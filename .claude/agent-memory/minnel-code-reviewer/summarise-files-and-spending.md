---
name: summarise-files-and-spending
description: Ways the summarise half of gleanings goes wrong - summary files that stop every harvest, guards harvest has and summarise lacks, spending that goes unreported, tests that pass for another reason
metadata:
  type: project
---

Found in the stage 3 review (2026-12-29, range 8a510e0..00de6ef). Check that each still applies
before citing it. The four below were fixed in 8e27a79 (re-run of 2026-12-29, 00de6ef..207a000).

- **One bad summary file stops everything.** `summaries.read` checks that fields are there, not
  their types. A wrong type, or half a surrogate pair in a model's answer, raises an uncaught error
  in `read_all` or `add_summaries`, so `harvest` fails on every run until the file is deleted.
- **A guard on one command only.** `harvest` and `check` call `check_apart`; `summarise` writes to
  the archive without it, so an archive symlinked into the source is written through.
- **Spending not reported.** A timeout counts as a cost of 0. `plan` drops the lines about
  unreadable files, and offers to pay for those sessions again.
- **Tests that pass for another reason.** `harvest` sets the umask in the test's own process, so the
  test that a summary is private passes without `send` setting it. Run such checks in a new process.
- **A fix for the cost that loses the answer.** In the re-run, `claude.understand` read the cost
  strictly, inside the same `try` as the answer. With the cost missing or null, a good answer that
  was paid for was thrown away, and claude's own error message was hidden. Probe each field of the
  reply missing, null and of the wrong type, and check that the others are still used.
- **An optional last part that is nearly right.** In the headline review (2026-12-29, 5b5d635..f124fe2)
  `accept` kept an answer with no `HEADLINE:` line, but one written as `Headline:` or in bold ran into
  `UNDONE`: after "none" the whole paid answer was refused, else the label joined the last item. Probe
  each label in another case, in bold and indented, after both an empty and a full list.
- **Out of date in one command only.** On the same date `list` marked an out-of-date summary, but
  `search` led with its headline and didn't. Check what each command shows from the summary.
- **Advice that the next command undoes.** In the `--again` review (2026-12-29, b117f12..2c91c8c)
  `proposal` said to run long sessions with Sonnet "first". With `--again`, the original command run
  next pays for them again and puts Haiku's summary over Sonnet's. Follow printed advice to its end in
  a scratch copy, once with each flag, and patch `VERY_LONG` to make a short session count as long.
  Both that and `model` reaching `print` without `visible` were fixed in f4d7611 (re-run of 2026-12-29).
- **The digest** (2026-12-30, 8984f21..7299454): ids found only at the very end of an item, an exit code
  that ignored problems it named, no `covers` after an answer in the wrong form, untested masking of the
  answer. Fixed in 82fede3 (re-run of 2026-12-30, 7299454..e4befff). That fix made `digest.without_ids`
  call itself once for each bracket, so an answer that repeats an id about 1,000 times raises RecursionError, which
  `run_digest` doesn't catch, and the paid answer is lost. It is a loop since then. Probe parsers of answers with a
  runaway answer too.
- **The lock came before `check_apart`** (same review, older code), so a refused `summarise --yes` had already
  written among the transcripts. Fixed in 69859a2. Look at what is written before each guard.

**Why:** summaries cost money, and `harvest` must keep working before transcripts expire.

**How to apply:** use the stand-in `claude` in `tests/test_summarise.py` in a scratch copy. Ctrl-C
was tried with 12 slow sessions and stopped cleanly, keeping finished files. See also
[[database-loading-and-masking]] and [[silent-omissions-and-path-guards]].
