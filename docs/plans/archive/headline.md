# Plan: a headline for each summary, and an offer to rename the session   (approved 2026-12-29)

**Status:** done (2026-12-29). Stage 3 was dropped after its first step

## Goal

Give each summarised session a headline of a few words that says what it was about, and show it wherever a session is
listed. Then offer to make it the session's own title in Claude Code. The headline has to come before the 610 sessions
without a summary are paid for, as adding it later means paying again.

Of the 655 sessions where something was said, 55 share a title with another and 195 have none. Of those 195, 161 ran in
temporary folders and look like test runs. Many titles are a single word, and most of those were chosen by the user.

## Out of scope

- The short format of `list`, which will use the headline and is its own backlog item.
- Using a session's own closing note, the next backlog item. It changes the same instructions, but trying both at once
  would hide which of them made a difference.
- Summarising the 610 sessions, or writing the 45 existing summaries again. Each needs its own approval.

## Design

- **It is part of the summary.** The same request asks for it, so it adds only a few words to the answer.
- **It is asked for last**, after what was left undone. The model has then written the summary that it condenses, and the
  parts before it are asked for as they are now.
- **An answer without one is still kept**, with an empty headline. It has been paid for, and the rest is whole.
- **Summaries without one stay valid.** The 45 existing files are read as they are, and aren't sent again by themselves.
- **The headline comes first wherever a session is named**, in `list`, `search` and `summarise`. The title goes on a line
  below when there is one and it differs, since it is how the session is found in Claude Code. With no headline, the title
  stays where it is now. No rule can tell that a title says little, so none is attempted.
- **Renaming is a separate command, for sessions that the user names.** `harvest`, `summarise` and `list` never rename.
  Without `--yes`, it shows each old title beside the new one and writes nothing.

In `list`, with a headline and a title that differs:

```text
2026-01-14  Count the walruses and record the number
    Title: walrus-census
    11111111-1111-1111-1111-111111111111
    Goal: ...
```

---

## Stage 1 — Write it, and try the wording   [done]

Model: Opus 5.6, as the wording is a judgement and the trial has to be read. A judgement, not a measured run.

- [x] Add the headline to the instructions, the form of the answer and the summary's file — files: `summarise.py`,
      `summaries.py`
- [x] Ask for four to ten words that would tell the session apart in a list of hundreds: the main thing worked on, by
      the name the transcript uses, and nothing that isn't in the summary
- [x] Tests: an answer with a headline; one without, which is kept; an old file, which is still read and not sent again;
      a list of what was left undone that doesn't swallow the headline
- [x] Estimate, then ask for approval to send the trial: 20 sessions without a summary, in a trial home outside the
      repository. Four have no title, four share one, four have a single word, and eight have a fuller title. None ran
      in a temporary folder
- [x] Check each headline against its session, then show the user the 20 beside their titles
- Acceptance: all 20 answers are in the right form; at least 18 headlines are true to their session and name its main
  work; the user accepts them. If not, change the wording and send the 20 once more. If that fails too, stop and ask.

The estimate for a sample of this size is $0.09, to be made again for the one chosen. The first trial cost 27% more than
its estimate, so allow $0.12 for one round and $0.25 for two.

## Stage 2 — Show it   [done]

Model: Sonnet 5.6. The design is settled and the output is easy to check. Move up if the layout needs rethinking.

- [x] `list` and `summarise` show it as above — files: `listing.py`, `cli.py`
- [x] Keep it in the database, so that `search` can show it and find its words — files: `database.py`, `search.py`. The
      tables change, so the next `harvest` rebuilds the database, which took 22 seconds when last measured
- [x] Tests for each command, with a headline, without one, and with a title that is the same
- [x] Update the README, the brief and the changelog
- [x] Run the Definition of Done, then `/minnel:premerge` at standard depth
- Acceptance: a session with a headline shows it first in all three commands; one without looks as it does now; a rebuilt
  database holds the same headlines.

## Stage 3 — Offer to rename   [dropped 2026-12-29]

Model: Opus 5.6, as it is the only code that writes to Claude Code's own files. Nothing would move it down.

Claude Code's Agent SDK renames a past session by adding a `custom-title` record to the end of its transcript, and the
latest one counts. That is documented, and one added line needs no dependency. The desktop app also keeps each title in a
file of its own, and nothing documents whether it reads one changed in the transcript.

- [x] Find that out first, with the user's approval: add a title to the transcript of one made-up session in the app, and
      see whether the app shows it, before and after a restart. If it doesn't, stop and ask. The command would then help
      only in the terminal, and the app has its own way to rename a session, which Claude can use when asked
- [ ] Change the first invariant, on approval of these words: "Never write to `~/.claude/projects`, except that
      `rename --yes` adds one title record to the end of a transcript that the user has named." The README and the brief
      make the same promise, and change with it
- [ ] `rename <session>…` offers the headline, and `--title` gives another. It shows the old and new titles, and writes
      only with `--yes`
- [ ] Refuse if the archive's copy isn't good and up to date at that moment, if the session is in use or was active in the
      last hour, if the transcript has gone or is a symlink, or if it doesn't end with a complete line
- [ ] Add the one line, in a single write. Then check that the file is its old contents followed by that line, and put
      its modification time back, so that Claude Code deletes it when it would have
- [ ] Tests for each refusal; that nothing is written without `--yes`; that the old contents are unchanged; that the next
      `harvest` updates the copy; that the summary isn't marked out of date; and that no other command writes there
- [ ] Try it on one real session that the user picks, and resume that session
- [ ] Run the Definition of Done, then `/minnel:premerge` at thorough depth, as this changes an invariant
- Acceptance: the renamed session shows its new title wherever the first step found that it would, and still resumes; a
  full run of every other command leaves `~/.claude/projects` unchanged.

## Afterwards

Once this and the closing note are done, summarise the 610 for an estimated $2.51. Writing the 45 again, to give them
headlines too, is an estimated $0.53.

---

## Deviations

- 2026-12-29 — trial, on `9026860`: 20 sessions sent to Haiku 5.5 for $0.04, against an estimate of $0.05. All 20 answers
  were in the right form, with headlines of six to ten words. 18 were true and named the main work. One was too general,
  and one gave a wrong link between two true facts. The ten shorter sessions were read in full; for the ten longer ones,
  the prompts, the ending and the passages behind the headline. The user accepted the headlines, which closed the stage.
- 2026-12-29 — Stage 1's checks, on `b270978`: `python3.15 -m unittest`, 129 tests passed; Ruff's check and format, clean.
- 2026-12-29 — Stage 2's checks, on `4a87303`: `python3.15 -m unittest`, 133 tests passed;
  `uvx ruff@0.17.8 check . && uvx ruff@0.17.8 format --check .`, clean. Each of 15 faults put into the new code made a
  test fail. A database rebuilt from the real archive in 20 seconds had the same number of rows in each table as the old
  one, and `list` and `search` printed the same as before in eight comparisons, as no summary there has a headline.
- 2026-12-29 — review: standard, 5b5d635..f124fe2, 54 s, 66,417 tokens, 3 Suggestions
  - Suggestion · gleanings/summarise.py · a headline label in another form can lose the whole answer
  - Suggestion · gleanings/search.py · search leads with an out-of-date headline without saying so
  - Suggestion · gleanings/summarise.py · quotes, a dash or a full stop around a headline are kept
- 2026-12-29 — all three fixed, each with tests, and checked against its finding without another review. On
  `b217480`: `python3.15 -m unittest`, 138 tests passed; Ruff's check and format, clean. Each of 17 faults put
  into the fixes made a test fail, and the tidying changed none of the 20 trial headlines.
- 2026-12-29 — Stage 3's first step: a title line was added to the transcript of one made-up session in the app
  (Claude Code 2.1.358), and everything before it was unchanged. The app, which keeps the title in a file of its own,
  still showed the old title before a restart, and after one. Claude Code itself writes the title again at every turn, so
  a changed one might not last once the session is resumed; that wasn't tested. Work on the stage has stopped, as
  planned, for the user to decide whether to keep the command.
- 2026-12-29 — also on this branch, two fixes outside the plan: `harvest` passes over `permission-mode` records, and names
  the right version of Claude Code for anything unfamiliar that comes before the first version in a transcript. Each of
  four faults put into them made a test fail. Checks on `c6d3d30`: `python3.15 -m unittest`, 140 tests passed;
  `uvx ruff@0.17.8 check . && uvx ruff@0.17.8 format --check .`, clean.
- 2026-12-29 — review: light, 8cb19a7..236bc5d, 24 s, 44,232 tokens, 1 Suggestion
  - Suggestion · docs/plans/archive/headline.md · the latest entries under Deviations came before earlier ones

## Decisions

- 2026-12-29 — no `rename` command, so `gleanings` still never writes to `~/.claude/projects`. The desktop app ignores a
  title added to a transcript, and 667 of the 671 transcripts looked at came from the app. The app has its own way to
  rename a session, which Claude can use when asked.

## Corrections
