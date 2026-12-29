# Plan: compare Haiku with Sonnet for summaries   (approved 2026-12-29)

**Status:** done (2026-12-29)

## Goal

Decide which model `summarise` uses by default, before the 610 sessions that have no summary are paid for. Doing them all
is estimated at $2.51 with Haiku 5.5 and $29.50 with Sonnet 5.6.

## Out of scope

- Opus 5.6, at an estimated $59 for the same sessions.
- Changing the instructions. All the summaries compared are written with the current ones.
- Summarising the 610 sessions, which needs its own approval.

## What is compared

The ten sessions of the first trial, from 1,756 to 1.2 million characters. Each gets two new summaries, one from Haiku and
one from Sonnet, and keeps the one it has. That one is from Haiku too, so the two Haiku summaries show how much one
model varies between runs. A difference between the models counts only if it is larger than that.

The longest session's present summary was written before the answer was asked for in plain text. The new Haiku one
replaces it in the comparison, and tries that form at full length for the first time.

## Cost

Estimates by `summarise` itself without `--yes`, at list prices read on 2026-12-29:

| Sessions | Haiku 5.5 | Sonnet 5.6 | Both |
| --- | --- | --- | --- |
| Nine, up to 285,000 characters | $0.07 | $0.56 | $0.63 |
| The longest, 1.2 million characters | $0.23 | $0.91 | $1.14 |
| All ten | $0.30 | $1.47 | $1.77 |

The first trial cost 27% more than its estimate, so allow $2.25. Reading the summaries against their sessions also
takes about 640,000 tokens of text in Claude Code, which isn't in these figures.

---

## Stage 1 — Write the summaries   [done]

Model: whichever runs the session, as the commands are fixed. A judgement, not a measured run.

- [x] Make two trial homes outside the repository, one for each model, each with a copy of the database and an empty
      archive. `summarise --home` then writes there, and the real summaries aren't touched
- [x] Send the nine shorter sessions to both models
- [x] Stop and ask if those cost more than $0.80. Otherwise send the longest
- Acceptance: twenty new summaries, or a recorded reason for each one missing; the real archive's summaries and database
  are unchanged; no file is added under `~/.claude/projects`; the cost that claude reports is recorded.

## Stage 2 — Read them blind   [done]

Model: Opus 5.6, as this turns on judgement over long texts.

- [x] Have a script label each session's three summaries A, B and C in random order, and keep the key in a separate file
      that no reader is given
- [x] Read each session, then score its three summaries. Subagents take the five longest
- [x] Give the user two or three sessions that they remember well, to rank blind. The readers are Claude models judging
      Claude models, and this checks them
- [x] Open the key only once every score is written down
- Acceptance: for every summary, a count of each of these, with the evidence for it:
  - an outcome or decision that is wrong or invented
  - a large piece of work that is missing
  - an item under "left undone" that wasn't open

## Stage 3 — Decide   [done]

Model: Sonnet 5.6 is enough, as the rule is set here and a change of default is small.

A summary has a serious fault if its outcome or a decision is wrong or invented, or a large piece of work is missing.

| Result | Default |
| --- | --- |
| Sonnet has serious faults in at least three fewer sessions than each Haiku run | Sonnet 5.6 |
| Not that, but both sessions over 100,000 tokens have serious faults in each Haiku run and in neither Sonnet one | Haiku 5.5, and Sonnet 5.6 for sessions that long. That is an estimated $6.37 for the 610, as 14 of them are |
| Anything else | Haiku 5.5, as now |

"Left undone" doesn't decide it, but the README's warning about that list is updated if either model does better or worse
than it says.

- [x] Record the scores, the cost and the decision here, without naming a session or project
- [x] Change the default, tests, README and changelog if the rule says so. It doesn't; only the README's warning changed
- [x] Ask the user whether to delete the trial homes, which hold private text
- Acceptance: the backlog item is closed, and the decision follows from the table.

### Results

"Saved" is the Haiku summary that each session already had. Sessions are numbered from shortest to longest.

| | Saved Haiku | New Haiku | Sonnet |
| --- | --- | --- | --- |
| Sessions with a clear serious fault | 1 (session 10) | 3 (8, 9, 10) | 0 |
| Sessions with a borderline one | 2 (1, 9) | 0 | 0 |
| "Left undone" items that weren't open | 7 of 33 | 10 of 38 | 0 of 16 |
| Sessions where nothing was listed although something was open | 0 | 0 | 3 (2, 3, 5) |
| Cost of the ten, as claude reports it | not measured here | $0.30 | $1.43 |

The clear faults are mostly large pieces of work left out. The borderline ones are a harmless slip in the order of two
steps (session 1), and work credited to the session that was done elsewhere (session 9). They were marked borderline
before the key was opened, but not settled, and the result depends on them:

| Borderline faults counted | Default under the rule |
| --- | --- |
| Neither, or only session 1's | Haiku 5.5 |
| Only session 9's | Haiku 5.5, and Sonnet 5.6 for sessions over 100,000 tokens |
| Both | Sonnet 5.6 |

Blind rankings, best first:

| Session | User | Readers |
| --- | --- | --- |
| 8 | Sonnet, saved, new | Sonnet, saved, new |
| 9 | saved, new, Sonnet | Sonnet, saved, new |
| 10 | saved, Sonnet, new | Sonnet, saved, new |

The user and the readers agree on session 8. On the two longest, the user put a Haiku summary first and the readers put
Sonnet's first.

---

## Deviations

- 2026-12-29 — before approval, the method was tried on made-up data with a stand-in for `claude`. `--home` keeps each
  model's summaries apart, and the main home's summary is unchanged, so no new code is needed.
- 2026-12-29 — Stage 1: all twenty summaries came back, for $1.73 in all. The nine shorter sessions cost $0.57, under the
  $0.80 limit. The real summaries and database have the same checksums as before, and no file was added under
  `~/.claude/projects`.
- 2026-12-29 — Stage 2: four subagents read all ten sessions, not only the five longest, because the main session had
  already seen parts of some saved summaries. They used about 824,000 tokens. Every serious fault they reported was
  checked against the session before the key was opened.
- 2026-12-29 — Stage 2: the scoring instructions didn't say whether a step that Claude raised, but the user never asked
  for, is open. Before the key was opened, it was ruled open for every summary.
- 2026-12-29 — checks on 83ca7f6: `python3.15 -m unittest` ran 124 tests, OK; `uvx ruff@0.17.8 check .` and
  `uvx ruff@0.17.8 format --check .` found nothing.
- 2026-12-29 — review: light, b20d5b1..83ca7f6, 26 s, 35,244 tokens, 1 Warning, 2 Suggestions
  - Warning · README.md · the cost ratio for 610 sessions read as the trial's own result
  - Suggestion · docs/plans/archive/compare-models.md · the answer about deleting the trial homes wasn't recorded
  - Suggestion · docs/plans/archive/compare-models.md · the check results weren't recorded before the review
- 2026-12-29 — review: light, 83ca7f6..f642ea5, 21 s, 35,719 tokens, 1 Suggestion
  - Suggestion · README.md · "a session over 100,000 tokens" could mean the original session's tokens

## Decisions

- 2026-12-29 — use the same ten sessions as the first trial — because their lengths are spread out, and their present
  summaries have already been read against them. Ten can show a large difference, not a small one, and only a large one
  would justify about twelve times the cost.
- 2026-12-29 — keep Haiku 5.5 as the default. The user decided, as the rule turned on two borderline faults that should
  have been settled before the key was opened — because neither of those faults would seriously mislead a reader, and the
  user put a Haiku summary first for both sessions over 100,000 tokens. Against it: all of Haiku's clear faults are in
  the three longest sessions, and Sonnet had none.
- 2026-12-29 — delete the trial homes and the copies of the sessions made for the readers — because they held private text
  and the results are recorded here. The user agreed, and they were deleted the same day.

## Corrections
