# Plan: command-line usability, for 0.2.0   (approved 2026-12-29)

**Status:** done (2026-12-29)

## Goal

Make the everyday commands short to type, their default output easy to scan, and the same options work the same way in
each. 0.2.0 is ready to cut when all four stages have merged.

## Out of scope

- `digest` and `--json`, which stay in the backlog without a release.
- Reading Claude Code's settings to say when a transcript will be deleted. `status` gives the age of what isn't archived.
- Configuration of any kind: no settings file, no choice of colours.
- A pager. `| less` still works, and gets plain text.
- Keeping `--short` and `--full` as other names. 0.1.0 came out on the day this was written.

## Design

**`ls` and `list` are one command.** How much it prints depends on how often `-l` is given:

| Command | Prints |
| --- | --- |
| `gleanings ls` | one line for each session, with a summary or without, by date (`--short` in 0.1.0) |
| `gleanings ls -l`, `--long` | goal, outcome and counts, grouped by project (the default in 0.1.0) |
| `gleanings ls -ll` | decisions and what was left undone too (`--full` in 0.1.0) |

More than two count as two. The longer formats still leave out sessions without a summary, and say how many there are,
so the README and the help say that `-l` does more than add detail.

**Dates.** `--since` and `--until` work in `search`, `summarise` and `list`, with one parser for all of them:

- It takes `YYYY-MM-DD`, `today`, `yesterday`, and a number of days or weeks ago, such as `7d` or `2w`. There is no form
  for months, as `1m` could be minutes.
- Each stands for a whole day in UTC, as the dates printed are. `--since 7d` includes the day seven days ago.
- `--since` later than `--until` is refused, as `--since 1d --until 7d` is an easy slip and would only find nothing.
- `--until` alone is enough to choose sessions for `summarise`, which still sends nothing without `--yes`.

**The date printed is the day a session ended,** in every command. `search`, `summarise` and `show` now print the day it
started, although `--since` and `--until` go by the end, so `--since 2026-01-10` can list a session under 2026-01-09.
That can happen to 146 of 668 sessions, which end on a later day than they start. `show` still gives both times.

**Highlighting.** Bold for the line that names a session and for each speaker's line in `show`, and bold with an
underline for a project's heading in `ls -l`. Red for the matched words in the extracts that `search` prints. `ls` alone
has none, as every line of it names a session.

- Only when the output is a terminal, `NO_COLOR` is unset or empty, and `TERM` isn't `dumb`. Otherwise the output is the
  same, byte for byte, as without this feature.
- Escape codes are added last, after `visible` has cleaned the text and after lines are wrapped or cut. A transcript can
  then never add its own, and widths are still counted right.
- SQLite marks the matches itself, through `snippet`, so stemmed and plural forms are marked as they were found. The
  marks are split off before the text is cleaned. Each is two characters that hardly ever meet in a transcript; a whole
  one that was there already is dropped, and can move the highlighting.

**`status`** says how things stand, and is what `gleanings` prints when no command is given:

```text
Last harvest: 2026-01-14 09:30 UTC, 3 days ago
Not archived: 12 new files and 2 changed files, the oldest from 2026-01-12. Run `gleanings harvest`.
Summaries: 40 of 42 sessions have one, and 1 is out of date.
```

- **It only reads.** It creates nothing, not even the output folder, and doesn't use the network.
- **It never says that anything is safe to delete.** It compares sizes and times, as `harvest` does, not contents. When
  nothing is waiting, it says so and names `check`, which compares every byte.
- **The time of the last harvest needs a record.** Nothing keeps one now: `summarise` also changes the lock's and the
  database's times. `harvest` writes the time to a small file, `last-harvest`, beside the archive when it has gone
  through every file. Without that file, `status` says that the time isn't known.
- **The exit code** is 0 unless something couldn't be read. Waiting files don't change it, since a session in use nearly
  always leaves some.

---

## Stage 1 — `ls`   [done 2026-12-29]

Model: Sonnet 5.6. The design is settled, and the three formats can be compared with today's output. A judgement, not a
measured run.

- [x] Add the alias and the counted `-l`, and remove `--short` and `--full` — files: `cli.py`, `tests/test_listing.py`
- [x] Update the README, the brief and the help, with an entry under Changed in the changelog
- Acceptance: on the real database, `ls`, `ls -l` and `ls -ll` print exactly what 0.1.0's `list --short`, `list` and
  `list --full` do; `list` prints what `ls` does; `--short` and `--full` are refused.

## Stage 2 — The same dates everywhere   [done 2026-12-29]

Model: Sonnet 5.6. One parser and one existing condition, both easy to test. A judgement, not a measured run.

- [x] Write the parser as a pure function of the text and today's date. It refuses what it can't read, a number of days
      too large for a date included — files: `selection.py`, `cli.py`
- [x] Give `search` and `summarise` `--until`, and refuse dates in the wrong order — files: `search.py`, `summarise.py`,
      `cli.py`
- [x] Print the day a session ended in `search`, `summarise` and `show` — files: `search.py`, `summarise.py`,
      `showing.py`
- [x] Tests: each form, each refusal, both ends of a range, a session that runs past midnight in all four commands
- [x] Update the README, the brief and the changelog
- Acceptance: for the same `--project`, `--since` and `--until`, `search`, `summarise` and `list` choose from the same
  sessions, and every date printed falls inside the range asked for.

## Stage 3 — Highlighting   [done 2026-12-29]

Model: Opus 5.6. The look is a visual judgement, and there are many places where an escape code could go wrong. A
judgement, not a measured run.

- [x] Decide in one place whether to style, from the stream and the environment, and pass that in, so that the functions
      that build the text stay pure — files: `outcome.py`, `cli.py`
- [x] Style names, headings and speakers — files: `listing.py`, `showing.py`, `cli.py`
- [x] Have `search` keep which words matched — files: `search.py`, `cli.py`
- [x] Tests: plain when piped, with `NO_COLOR` and with `TERM=dumb`; styled in a pseudo-terminal; a transcript that holds
      escape codes and the marks themselves; lines cut and wrapped at the same places with and without styles
- [x] Choose the colour by looking at it on a light and a dark background
- [x] Update the README and the changelog
- [x] Show the user the look, and have it accepted
- Acceptance: on the real database, output that is piped is the same as before the stage; styled output with its codes
  removed is the same as plain; the user accepts the look.

## Stage 4 — `status`   [done 2026-12-29]

Model: Opus 5.6. The code is small, but a wrong "nothing is waiting" could lose a transcript. A judgement, not a measured
run.

- [x] Have `harvest` record when it finished, unless it found no files — files: `cli.py`
- [x] Find what is waiting with the same test that `harvest` uses to skip a file, and count anything that can't be read
      as a problem, not as archived — files: `archive.py`
- [x] Write `status`, and run it when no command is given — files: a new `status.py`, `cli.py`
- [x] Tests: before any harvest; nothing waiting; new, changed and unreadable files; no record of the time; a damaged
      database; that it writes nothing; that `gleanings` alone prints the same
- [x] Update the README, the brief and the changelog, and name `status` in the brief's list of commands
- Acceptance: after a harvest of made-up files nothing is waiting, and changing one lists it; on the real folders,
  `status` lists the same number of files as the next `harvest` copies or updates, sessions in use apart, and takes under
  two seconds. A walk that compared 8,595 files took 0.5 seconds, and `list` 0.3.

## Before each merge

Each stage has a branch of its own. Run the Definition of Done, then `/minnel:premerge` at standard depth.

---

## Deviations
- 2026-12-29 — Stage 1's checks, on `0b48472`: `python3.15 -m unittest`, run a module at a time, 195 tests passed;
  `uvx ruff@0.17.8 check . && uvx ruff@0.17.8 format --check .`, clean. On the real database, `ls`, `ls -l` and `ls -ll`
  printed the same bytes as 0.1.0's `list --short`, `list` and `list --full`, and `ls` did so in a terminal too.
- 2026-12-29 — review: standard, a7f98f0..94f3dfa, 68 s, 56,270 tokens, 1 Warning, 2 Suggestions
  - Warning · tests/test_listing.py · the exit codes of plain `ls` had no test when something is unread or stray
  - Suggestion · README.md · the title line in `ls -l` was no longer explained
  - Suggestion · docs/backlog.md · two items still called the listing `list`
- 2026-12-29 — all three fixed in `fe37a59`, and checked against the findings without another review, as no code changed
  outside the tests. Each of six faults put into `cli.py` made a test fail. On `fe37a59`: `python3.15 -m unittest`, run a
  module at a time, 195 tests passed; Ruff's check and format, clean.
- 2026-12-29 — Stage 2's checks, on `e756bfd`: `python3.15 -m unittest`, run a module at a time, 202 tests passed;
  `uvx ruff@0.17.8 check . && uvx ruff@0.17.8 format --check .`, clean. Each of 14 faults put into the code made a test
  fail. On the real database, `search`, `summarise` and `ls` chose the same sessions for each of 12 ranges of dates. Six
  searches gave the same 60 results as before the stage, and the 40 dates that changed went from start to end day.
- 2026-12-29 — review: standard, 04098df..b11b88d, 61 s, 59,815 tokens, 3 Suggestions
  - Suggestion · README.md · `--since 7d` covers eight days, but the text said the last week
  - Suggestion · gleanings/summarise.py · the new order of sessions had no test
  - Suggestion · gleanings/cli.py · dates in the wrong order were checked only once the database was open
- 2026-12-29 — all three fixed in `b4090e1`, and checked against the findings without another review, as there was no Warning.
  Three faults put into the fixes each made a test fail. On `b4090e1`: `python3.15 -m unittest`, run a module at a time, 204
  tests passed; Ruff's check and format, clean.
- 2026-12-29 — Stage 3's checks, on `90e19c9`: `python3.15 -m unittest`, run a module at a time, 213 tests passed;
  `uvx ruff@0.17.8 check . && uvx ruff@0.17.8 format --check .`, clean. Each of 16 faults put into the code made a test
  fail, two of them only after a test was added. On the real database, 46 commands (`search`, `ls`, `show`, `summarise`
  without `--yes`) printed the same bytes as before the stage when piped, and in a terminal with `NO_COLOR=1`. In a
  terminal without it, they printed the same once the codes were removed.
- 2026-12-29 — review: standard, 22f95f6..5b6a400, 82 s, 64,092 tokens, 3 Suggestions
  - Suggestion · gleanings/cli.py · a command started with its output closed crashed
  - Suggestion · gleanings/search.py · a mark already in a transcript was dropped, which joined two words
  - Suggestion · gleanings/cli.py · a default style that no caller used could hide a forgotten one
- 2026-12-29 — all three fixed in `8f176f8`, and checked against the findings without another review, as there was no Warning.
  Each of four faults put into the fixes made a test fail. On `8f176f8`: `python3.15 -m unittest`, run a module at a time,
  214 tests passed; Ruff's check and format, clean; the 46 commands on the real database gave the same result again.
- 2026-12-29 — Stage 4's checks, on `6d1a002`: `python3.15 -m unittest`, run a module at a time, 233 tests passed;
  `uvx ruff@0.17.8 check . && uvx ruff@0.17.8 format --check .`, clean. Each of 23 faults put into the code made a test
  fail, two of them only after a test was tightened. On the real transcripts and a clone of the real archive, `status`
  listed 77 new files and 2 changed, `harvest` then copied 77 and updated 2, and `status` found nothing waiting. It took
  0.9 to 1.0 seconds, and 2.0 the first time, before the files' details were in memory.
- 2026-12-29 — review: standard, 55b2208..e009940, 88 s, 76,656 tokens, 5 Suggestions
  - Suggestion · gleanings/archive.py · an unreadable copy was reported as an unreadable transcript
  - Suggestion · gleanings/cli.py · an unreadable output folder read as "none yet"
  - Suggestion · gleanings/cli.py · a missing database came with no advice
  - Suggestion · gleanings/status.py · a failed record left its temporary file behind
  - Suggestion · gleanings/cli.py · a harvest where every copy failed counted as the last one
- 2026-12-29 — all five fixed in `4bf3b5e`, and checked against the findings without another review, as there was no Warning.
  Each of nine faults put into the code made a test fail, one of them only after a test was tightened. On `4bf3b5e`:
  `python3.15 -m unittest`, run a module at a time, 237 tests passed; Ruff's check and format, clean.

## Decisions
- 2026-12-29 — `ls` first, then dates, highlighting and `status` — because highlighting works on the output that the
  first two change, and `status` depends on none of them.
- 2026-12-29 — `status` always exits with 0 when it could read everything — because `check` is the command for scripts.
- 2026-12-29 — red for matches — because, of five colours in macOS Terminal's own palette, only red and magenta could be
  read on white, and red had the better contrast there: 5.5 to 1, and 5.7 to 1 on black in its bright form.
- 2026-12-29 — an underline for a project's heading — because in bold alone it looked like the names of the sessions
  below it.

## Corrections
