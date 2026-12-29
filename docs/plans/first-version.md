# Plan: first version   (approved 2026-12-29)

**Status:** in progress — Stage 3 of 3, built, tried on ten sessions and reviewed, to merge
<!-- The active-plan pointer is the backlog's "Now (this plan)" item. -->

## Goal

Build `gleanings` as [the brief](../brief.md) describes it: an archive of compressed transcripts, a searchable database
built from the archive, and summaries on request. Each stage merges on its own and is useful without the next.

## Out of scope

- Everything the brief rules out.
- Deleting anything, including old copies in the archive.
- Packaging and installation. It runs as `python3.15 -m gleanings`.
- Scheduling. The user runs `harvest`.

## Design

**Modules.** `gleanings/` is a package with one module for each job. Each imports only from those above it in this list,
and `outcome.py`, which holds what a command did, is shared:

- `copies.py`: one compressed copy, made, read back and compared.
- `archive.py`: every copy, for `harvest` and `check`.
- `masking.py`: hiding credentials in text.
- `transcripts.py`: what to keep of a transcript, from its lines alone. It reads and writes nothing.
- `database.py`: the tables, and loading them from the archive.
- `search.py`: finding sessions in the database.
- `cli.py`: the commands, their guards and what they print.

Summaries get a module of their own before `cli.py`. `tests/` follows the same division.

**Where things go.** By default the output goes to `~/.local/share/gleanings/`: `archive/` for the copies and
`gleanings.db` for the database. `--source` and `--home` change where it reads and writes, which is how the tests run.

**One direction.** Transcripts are copied to the archive, and the database is built from the archive. Nothing but the
copying step reads `~/.claude/projects`, apart from `check`. A rebuild therefore uses the same code as a normal run.

**No list of what has been copied.** Each copy describes itself: its Zstandard header holds the original's size, and
its modification time is set to the original's. `harvest` uses those two to skip unchanged files. `check` doesn't trust
them: it decompresses each copy and compares it with the original, byte by byte.

**Size.** There is no limit on lines. A module that takes on a second job is split.

---

## Stage 1 — Archive and check   [done 2026-12-29]

**Model:** Opus 5.6. A mistake here is permanent once transcripts expire. A judgement, not a measured run.

- [x] Find the files: every regular file below a project folder except its `memory/` folder and `.DS_Store`. Symlinks
      aren't followed. Files that sit beside transcripts, such as saved tool output, are included.
- [x] Copy a file: read it as far as its size when opened, compress it to a temporary file in the destination folder,
      flush it to disk, decompress it and compare it with what was read, set its modification time, then rename it.
- [x] Handle a changed file. If the new contents begin with the old, the new copy replaces the old one. If not, the old
      copy is renamed with the date and kept.
- [x] Skip and report a file that disappears or can't be read, and carry on. Finish with a non-zero exit code.
- [x] Take a lock, so that two harvests can't run at once. Create folders and files readable only by their owner.
- [x] Write `check`: list each source file with no copy, a copy that differs or a copy that won't decompress. Exit 0
      only when there are none. A file that has grown since its harvest is listed apart, as needing another harvest.
- [x] Refuse to run when the output folder is inside the source folder.
- [x] Write tests on made-up files in temporary folders, a failure part-way through a copy among them.
- [x] Add a README that says what it is, how to run it and how to restore a transcript with `zstd`.
- [x] Add the changelog line.

Acceptance:

- After a harvest of the real transcripts, `check` lists only sessions in use.
- A snapshot of paths, sizes, modification times and hashes under the source folder is the same before and after a test
  run. On the real folder, the same holds apart from sessions in use.
- Tests show that a transcript cut short, one rewritten from the start and one deleted each leave the older contents in
  the archive.
- Killing a harvest part-way leaves no partial copy under a final name, and the next run completes.
- `zstd -d --long=27` restores the largest transcript, and `cmp` finds no difference.
- `claude --resume <path>` opens a transcript restored to a temporary folder. The user checks this one, since it starts
  a session.
- A full harvest takes under a minute, and one with nothing new under 5 seconds, both timed on the real transcripts.

**After this stage** the user can decide on an age limit. The setting is `desktopSessionCleanupPeriodDays`, in user
settings. A transcript is deleted once it is older than both that and `cleanupPeriodDays`, which is 30 by default. For
sessions that the Code tab still lists, it needs Claude Desktop v4.16336.0 or later (Claude Code documentation, read
2026-12-29). `check` should pass immediately before the setting is added.

## Stage 2 — Database and search   [done 2026-12-29]

**Model:** Sonnet 5.6. The design is settled, and a mistake can be repaired by rebuilding. Move up to Opus 5.6 if the
masking test below fails twice. A judgement, not a measured run.

- [x] Before writing search, collect ten questions about past work from the user, each with the session that answers it.
      Keep them out of the repository, since they describe real work.
- [x] Write the parser as a pure function from one line to a typed record, or to "unknown" with its type. List the
      types that are known and ignored.
- [x] Create the tables: `sessions`, `messages`, `calls`, `files` (what has been read from the archive, and how far)
      and a full-text index over messages, commands and summaries. Document them in the module's opening comment.
- [x] Load from the archive, older copies included, storing each `uuid` once. Reload a copy only when it has changed.
- [x] Take cost from the last `cost-state` record of each session id. Leave it empty when there is none.
- [x] Link subagent text to its parent session.
- [x] Mask known credential patterns in every text field before it is stored. Write the patterns from the providers'
      published formats, not from another tool's source.
- [x] Report unrecognised record types at the end of `harvest`, with counts and Claude Code versions. A line that isn't
      valid JSON is reported too, and doesn't stop the run.
- [x] Write `search` with `--project` and `--since`: one result per session, with the date, project, title and a
      matching extract. Treat the search text as plain words, so punctuation can't cause a syntax error.
- [x] Add the changelog line.

Acceptance:

- Building the database twice from the same archive gives the same rows.
- The database holds every `uuid` that a separate count finds in the archive's `user` and `assistant` records.
- For ten sessions, cost matches the last `cost-state` record. One of them is a session with copies in two project
  folders, and one has no record and shows as unknown.
- Nine of the ten questions are answered from the first page of results. The tenth has an explanation.
- `betterleaks`, run on an export of the database's text, finds nothing that isn't a false positive. Its report stays on
  the machine.
- A made-up credential of each masked kind is absent from the database file itself, not only from search results.
- A transcript with an invented record type is archived and loaded, and the type is reported.
- A harvest that includes the database still meets the times in stage 1. If it can't, the measured time is recorded and
  the user decides.

## Stage 3 — Summaries   [current]

**Model:** Opus 5.6 to write the prompt and compare the results. The summaries themselves start on Haiku 5.5, and the
trial decides whether that is good enough. A judgement, not a measured run.

- [x] First run `claude -p` by hand with `--tools ""`, `--safe-mode` and `--no-session-persistence` on made-up text.
      Confirm that the flags work together and that no transcript is added. If one is, stop and choose another way.
- [x] Select sessions by id, or by `--project` and `--since`. Skip those with an up-to-date summary.
- [x] Without `--yes`, print the number of sessions, the model and the estimated cost, and send nothing. The estimate
      uses prices written in the file with the date they were read.
- [x] Build the input from the masked text in the database, passed on standard input and never as an argument. Mark it
      as material to summarise.
- [x] Ask for four parts: goal, outcome, decisions and what was left undone. Allow "not clear from the transcript".
- [x] Store each summary in the archive as a small file with the model, date and a hash of the text it was made from.
      The database loads it from there, so a rebuild keeps it. Mark it out of date when the hash no longer matches.
- [x] Carry on after a failed session, report it, and don't store an empty or partial summary.
- [x] Add the changelog line.

Acceptance:

- Tests use a stand-in for `claude`, and show that nothing is started without `--yes`.
- No file is added under `~/.claude/projects` by a real run, sessions in use apart.
- Ten sessions, from short to the longest, are summarised with Haiku 5.5. Each summary is read against its session.
  None invents an outcome or a decision.
- If more than one fails, the same ten are run on Sonnet 5.6, and the user chooses the default from the results and
  costs.
- The estimate for those ten is within 50% of the cost that `claude` reports.
- Text in a made-up session that tells the model to do something else doesn't change the form of its summary.
- Deleting the database and running `harvest` brings the summaries back.

---

## Before each merge

Run the Definition of Done, then `/minnel:premerge`. Stages 1 and 2 handle data that can't be made again or that may be
private, so ask for a high-depth review of both. A standard one is enough for stage 3.

## Deviations

- 2026-12-29, Stage 1 — `check` also reads back copies whose original has gone, because damage to those matters most.
- 2026-12-29, Stage 1 — the tool is 272 lines, against a guess of 180. Stages 2 and 3 have about 230 left of the 500.
- 2026-12-29, Stage 1 — `ruff.toml` was added, so that ruff knows the Python version.
- 2026-12-29, Stage 1 acceptance, on 8,415 real files with a throwaway archive:
  - A harvest took 7.5 seconds after one was killed at 1.5 seconds, which had left 1,280 good copies and five temporary
    files. None was left afterwards. `check` took 5.1 seconds, and a harvest with one changed file 0.8 seconds.
  - `check` listed one file, the transcript of the session running it. A snapshot of the source folder before and after
    differed in that file only.
  - The largest transcript, 508 MB, was restored with `zstd` and was identical.
  - The user harvested to the default folder, restored a transcript from it and opened it with `claude --resume`. The old
    conversation was there.
- 2026-12-29, Stage 1 — checks run on e8ecf44: `python3.15 -m unittest`, 21 tests passed;
  `uvx ruff@0.17.8 check . && uvx ruff@0.17.8 format --check .`, no violations.
- 2026-12-29 — review: thorough, b641b21..9c66bde, 156 s, 67,628 tokens, 1 Critical, 6 Warnings, 3 Suggestions. The
  `/code-review high` before it ran in the main session, so its time and tokens weren't measured.
  - Critical · gleanings.py · a short read could replace a complete older copy
  - Warning · gleanings.py · files that can't be examined were left out in silence
  - Warning · gleanings.py · a `--home` spelt in another case got past the source-folder guard
  - Warning · gleanings.py · a damaged copy set aside failed `check` with the wrong reason
  - Warning · gleanings.py · symlinks were skipped in silence
  - Warning · gleanings.py · archive folders that can't be read were skipped in silence
  - Warning · README.md · implied that nothing expires until a limit is set
  - Suggestion · README.md · advice for `differs` moved good history out of the archive
  - Suggestion · gleanings.py · the short-read error had no test
  - Suggestion · CLAUDE.md · the template's opening comment is left over
- 2026-12-29, Stage 1 — symlinks are now reported and make both commands exit with 1, and files directly under the source
  folder are copied too. The tool is 294 lines, which leaves about 200 for stages 2 and 3.
- 2026-12-29, Stage 1 — after the fixes, on 8,420 real files: a full harvest took 9.4 seconds, `check` 5.6 seconds with
  every copy good, and a harvest with nothing new 0.8 seconds. The source folder was unchanged.
- 2026-12-29, Stage 1 — checks run on b65f347: `python3.15 -m unittest`, 27 tests passed;
  `uvx ruff@0.17.8 check . && uvx ruff@0.17.8 format --check .`, no violations.
- 2026-12-29 — review: thorough, 9c66bde..2ef0421, 150 s, 76,114 tokens, 0 Critical, 2 Warnings, 5 Suggestions. The
  reviewer did the bug hunt itself, without `/code-review`. All seven were then fixed and checked by the author.
  - Warning · README.md · no longer said that `check` must pass before a limit is set
  - Warning · test_gleanings.py · copying files directly under the source folder had no test
  - Suggestion · README.md · advice on damaged copies ignored a rewritten transcript
  - Suggestion · README.md · organisation settings can make desktop sessions expire
  - Suggestion · gleanings.py · named pipes and similar were left out in silence
  - Suggestion · gleanings.py · a symlink inside the archive could lead into the source
  - Suggestion · gleanings.py · an unwritable `--home` ended in a traceback
- 2026-12-29, Stage 1 — checks run on adba6d3: `python3.15 -m unittest`, 31 tests passed;
  `uvx ruff@0.17.8 check . && uvx ruff@0.17.8 format --check .`, no violations.
- 2026-12-29, Stage 2 — the database half is built, on `feat/database`. Search waits for the ten questions, and the
  review for the finished stage. The user asked to stop here.
- 2026-12-29, Stage 2 — prompts sent while Claude is working are stored only as `queued_command` attachments, about 650
  of them typed by the user. The plan didn't know this. They are loaded as user messages.
- 2026-12-29, Stage 2 — a session with copies in two folders takes its highest cost, since the total never falls. A
  forked session repeats records of the one it came from, and they stay with the one loaded first.
- 2026-12-29, Stage 2 — built by Opus 5.6, not Sonnet 5.6, as it carried on in the session that built stage 1.
- 2026-12-29, Stage 2 — at 604 lines the single file did four jobs, so it became the package described under Design. The
  user dropped the 500-line limit in favour of a sound structure. Databases built from the real archive before and after
  the split hold the same rows. One behaviour was added: `harvest` reports archive folders that it can't read.
- 2026-12-29, Stage 2 — acceptance, on 8,422 real files, 3,073 of them transcripts:
  - Two builds gave the same rows. All 486,903 `uuid`s found by a separate count were there.
  - Cost matched the last `cost-state` record for all 655 sessions, 12 with records in more than one file. 78 have none.
  - `betterleaks` 2.0.3 made 27 findings in the exported text. All were names, identifiers or placeholders.
  - A full harvest took 25 seconds and one with nothing new 1 second. The source folder was unchanged.
  - The database takes 378 MB.
- 2026-12-29, Stage 2 — checks run on df9af11: `python3.15 -m unittest`, 46 tests passed;
  `uvx ruff@0.17.8 check . && uvx ruff@0.17.8 format --check .`, no violations.
- 2026-12-29, Stage 2 — checks run on 98786eb: `python3.15 -m unittest`, 47 tests passed;
  `uvx ruff@0.17.8 check . && uvx ruff@0.17.8 format --check .`, no violations.
- 2026-12-29, Stage 2 — the test of search was fixed before it was built: each of the ten questions typed as written,
  a page of ten sessions. Nine pass. The tenth describes a product by its purpose, and its session only gives the
  product's name. One pass rests on a corrected answer: its list of sessions had been cut short, and twelve hold the
  answer.
- 2026-12-29, Stage 2 — ranking was chosen on a second set as well, 150 session titles as queries, since ten questions
  are few. Ranking a session by its one best passage, with word stemming, put the right session on the first page for
  94%. A combined score that did as well on the ten questions managed 88%. Dropping common words made no difference.
- 2026-12-29, Stage 2 — a search takes about 0.3 seconds. Stemming changed the index, so the next `harvest` rebuilds the
  database, in about 19 seconds.
- 2026-12-29, Stage 2 — checks run on a36cb3d: `python3.15 -m unittest`, 55 tests passed;
  `uvx ruff@0.17.8 check . && uvx ruff@0.17.8 format --check .`, no violations.
- 2026-12-29 — review: thorough, 66d1836..49f8c1c, 229 s, 100,406 tokens, 0 Critical, 8 Warnings, 8 Suggestions. The tip
  was then amended to 2c803cc, to reword this file. The `/code-review high` before it ran in the main session, so its
  time and tokens weren't measured. The Warnings and the findings below are fixed. Not every Suggestion was taken up.
  - Warning · docs/plans/first-version.md · quoted words from one of the ten questions
  - Warning · gleanings/transcripts.py · one value of the wrong type stopped the whole load
  - Warning · gleanings/masking.py · the end of a secret could be stored in clear
  - Warning · gleanings/masking.py · a named secret in escaped JSON wasn't masked
  - Warning · gleanings/database.py · cost differed between a grown and a rebuilt database
  - Warning · gleanings/database.py · a rebuild could give a fork the records it shares
  - Warning · tests · seven stated behaviours had no test
  - Warning · docs/plans/first-version.md · the stage and the modules weren't up to date
  - Suggestion · gleanings/masking.py · long repetitive text took quadratic time
  - Suggestion · gleanings/masking.py · PGP private keys weren't masked
  - Suggestion · gleanings/masking.py · a key cut short was masked too little, a mention of one too much
  - Suggestion · README.md · "both commands" was unclear with three commands
  - Suggestion · README.md · didn't say that dates are in UTC
  - `/code-review` · gleanings/database.py · a rebuild that was cut off left an empty database
  - `/code-review` · gleanings/database.py · a session known only from subagents had the wrong end date
  - `/code-review` · gleanings/search.py · `--project` with a trailing slash found nothing
- 2026-12-29, Stage 2 — a fork's shared records now go to the session it came from, by the
  `derived-from` record that recent versions of Claude Code write. Of 26 pairs of sessions that share records, 9 have
  none. There the transcript changed first keeps them, which can be the fork.
- 2026-12-29, Stage 2 — acceptance again after the fixes, on the same 3,073 transcripts:
  - No message or call was lost, and no cost changed. 393 messages moved from a fork to the session it came from.
  - `betterleaks` 2.0.3 made 26 findings, one fewer. Masking changed 11 texts: more was hidden after a token, and the
    bare first line of a key, quoted in prose, now stays.
  - Loading everything took 20 seconds. Nine of the ten questions pass, and 94% of the titles.
  - Of 28 behaviours removed one at a time, the tests noticed 26. One of the other two now has a test, and the last is
    also covered by a second check in the code.
- 2026-12-29, Stage 2 — checks run on 941b665: `python3.15 -m unittest`, 67 tests passed;
  `uvx ruff@0.17.8 check . && uvx ruff@0.17.8 format --check .`, no violations.
- 2026-12-29 — review: thorough, 2c803cc..f5c8eaa, 385 s, 109,796 tokens, 1 Critical, 2 Warnings, 5 Suggestions. The
  reviewer did the bug hunt itself. All were then fixed, or stated in the code where they are limits.
  - Critical · gleanings/masking.py · a short text could make `harvest` hang, and keep its lock
  - Warning · gleanings/masking.py · a URL password with "@" in it kept its end in clear
  - Warning · gleanings/database.py · a session's description depended on which part was loaded last
  - Suggestion · gleanings/database.py · a fork of a fork can depend on load order
  - Suggestion · gleanings/transcripts.py · an unfamiliar type was printed raw and whole
  - Suggestion · tests · four behaviours had no test
  - Suggestion · gleanings/masking.py · two patterns still took quadratic time
  - Suggestion · gleanings/transcripts.py, masking.py · two silent gaps weren't stated
- 2026-12-29, Stage 2 — after those fixes, 68,976 texts made by repeating pieces of the patterns were each masked in
  under 0.05 seconds. A rebuild of 3,075 real transcripts lost nothing and described every session as before. Nine of
  the ten questions pass, and 94% of the titles. The tests noticed all 16 behaviours removed one at a time.
- 2026-12-29, Stage 2 — of 568 links from a session to an ancestor's ancestor, 58 aren't in its own `derived-from`
  record. None of those share records: in both groups of three sessions that do, the later forks list all before them.
- 2026-12-29, Stage 2 — checks run on d47130a: `python3.15 -m unittest`, 71 tests passed;
  `uvx ruff@0.17.8 check . && uvx ruff@0.17.8 format --check .`, no violations.
- 2026-12-29 — review: thorough, f5c8eaa..dcb4b57, 544 s, 80,180 tokens, 0 Critical, 1 Warning, 3 Suggestions. The
  reviewer did the bug hunt itself. All were then fixed or stated in the code, and checked by the author.
  - Warning · gleanings/masking.py · a cut-short key on one line was no longer masked
  - Suggestion · gleanings/masking.py · keys nested in header lines took quadratic time
  - Suggestion · gleanings/masking.py · a URL password hid what followed the URL in JSON
  - Suggestion · gleanings/database.py · a description can still depend on load order in rare cases
- 2026-12-29, Stage 2 — after those fixes, the 68,976 texts were again each masked in under 0.05 seconds. A rebuild of
  3,075 real transcripts took 22 seconds and lost nothing. Nine of the ten questions pass, and 94% of the titles.
- 2026-12-29, Stage 2 — checks run on dfcd9b0: `python3.15 -m unittest`, 72 tests passed;
  `uvx ruff@0.17.8 check . && uvx ruff@0.17.8 format --check .`, no violations.
- 2026-12-29, Stage 3 — tried `claude -p` 2.1.358 on made-up text. The flags work together, and no transcript is added.
  It caches the prompt for an hour, which doubles the price of text sent once, so caching is turned off. `--json-schema`
  works without tools, adds about 500 tokens and sends the text once. A planted instruction didn't change the form of the
  summary on Haiku 5.5 or Sonnet 5.6. A refusal still costs what was sent.
- 2026-12-29, Stage 3 — the text sent is 28 million characters over 654 sessions, not the 71 million in the brief, because
  text that Claude Code adds is left out. Estimates for all of them: $3 on Haiku 5.5, $33 on Sonnet 5.6, $66 on Opus 5.6.
- 2026-12-29, Stage 3 — the trial: ten sessions from 1,700 to 1.2 million characters on Haiku 5.5, in 42 seconds. They
  cost $0.38 by claude's own figure, against an estimate of $0.30, and no file was added under `~/.claude/projects`. Each
  summary was read against its session, the five longest by subagents.
  - No decision was invented. One outcome, for the longest session, says that two accounts were changed when only one was.
    That is one failure, so by the acceptance above Sonnet 5.6 isn't tried.
  - "Left undone" is the weak part: several lists are padded with things that nobody had left open, and a few items were
    out of date by the end of their sessions.
  - The two longest sessions' summaries miss large pieces of work, and the longest one's goal describes only its last
    third.
  - A database rebuilt from the archive held the same ten summaries, none out of date.
- 2026-12-29, Stage 3 — the same ten again, with instructions that ask for the whole session and for less padding. This
  corrects the note above about `--json-schema`: when the model gets the form wrong, claude sends the text again. One
  session of 20,000 characters was sent several times and still had no summary. The summary is now asked for in plain
  text and sent once. The eight shorter sessions were then summarised a third time that way, for $0.013 against an
  estimate of $0.017. The two longest keep their summaries from the second run, $0.30 against $0.29. The second and
  third runs cost $0.34 together.
  - Read against their sessions, the five longest by subagents again: one decision is invented, a passing remark given as
    settled. That is one failure in ten, so Sonnet 5.6 still isn't tried.
  - The wrong outcome of the first trial is gone, and the two longest cover more, though the longest still misses the
    largest change to real data. Two others are better, and one is worse.
  - "Left undone" is still the weak part: 7 of 34 items weren't open. The README says so.
- 2026-12-29, Stage 3 — checks run on the commit that asks for plain text: `python3.15 -m unittest`, 91 tests passed;
  `uvx ruff@0.17.8 check . && uvx ruff@0.17.8 format --check .`, no violations.
- 2026-12-29 — review: standard, 8a510e0..00de6ef, 145 s, 84,902 tokens, 0 Critical, 3 Warnings, 3 Suggestions. All but
  the third Warning are fixed in 8e27a79.
  - Warning · gleanings/summaries.py · a summary file with a wrong type or broken text stops every harvest
  - Warning · gleanings/cli.py · summarise doesn't refuse an archive that leads into the transcripts
  - Warning · docs/plans/first-version.md · the plain-text form is untried on the two longest sessions
  - Suggestion · gleanings/claude.py · a request that times out is reported as costing nothing
  - Suggestion · gleanings/summarise.py · an unreadable summary is paid for again without saying why
  - Suggestion · tests/test_summarise.py · six behaviours can be removed without a test failing
- 2026-12-29, Stage 3 — checks run on 8e27a79: `python3.15 -m unittest`, 100 tests passed;
  `uvx ruff@0.17.8 check . && uvx ruff@0.17.8 format --check .`, no violations. Each fix and each of the six behaviours
  was broken in turn in a copy, and a test failed each time.
- 2026-12-29 — review: standard, 00de6ef..207a000, 56 s, 64,596 tokens, 0 Critical, 1 Warning, 1 Suggestion. Both are
  fixed, the Warning in 16a1851. No further run is due, so that fix was checked against the finding: its tests fail on
  207a000 and pass on 16a1851.
  - Warning · gleanings/claude.py · a good answer is thrown away when claude leaves out its cost
  - Suggestion · docs/plans/first-version.md · the status line is out of date
- 2026-12-29, Stage 3 — checks run on 16a1851: `python3.15 -m unittest`, 102 tests passed;
  `uvx ruff@0.17.8 check . && uvx ruff@0.17.8 format --check .`, no violations.
- 2026-12-29, Stage 3 — the shorter of the two longest sessions, 285,000 characters, summarised again in the plain-text
  form. It was sent once, took 7 seconds and cost $0.06, as estimated. The longest, 1.2 million characters, hasn't been
  tried in that form.
  - The invented decision is gone, so none of the ten summaries now held invents an outcome or a decision.
  - 8 of the 33 items under "left undone" weren't open.

## Decisions

- 2026-12-29 — build the database from the archive, not from the transcripts — because a rebuild then uses the same path
  as a normal run, and works after the transcripts have gone.
- 2026-12-29 — `check` compares contents instead of trusting sizes and dates — because deletion depends on its answer.
  Reading and compressing everything took 6 seconds, so the cost is small.
- 2026-12-29 — keep summaries as files in the archive — because they are the only part that costs money to make again.
  This answers the brief's second open question.
- 2026-12-29 — write tests with `unittest` — because it needs no dependency.
- 2026-12-29 — a package of small modules instead of one file with a line limit — because the user cares about structure,
  not length, and the parts can then be read and tested apart.
- 2026-12-29 — search matches any of the words, not all — because people type questions, and half-remember the words.
- 2026-12-29 — the summaries' files, not the database, say which sessions have one — because a run that is cut off leaves
  files that were paid for but not loaded.

## Corrections

- (none)
