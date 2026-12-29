# Backlog

Ordered top to bottom. The top item is what gets picked up next.
Tag each item — type: feat/fix/debt/chore, value: H/M/L, effort: H/M/L — and a
one-line "why now". Optional ID (BL-NN) only if you want plans or commits to
reference items. Next may group its items under a heading for the release they are
meant for ("### <version>"), earliest first, with the rest under "### Unscheduled";
the release ritual lists any item still under a version's heading when that version
is cut. Later is never grouped by release. When an item ships, move its user-facing
outcome to CHANGELOG.md (Unreleased), then delete the line here. Now names the
active plan's file, and reads "(none — no active plan)" when no plan is live.

## Now (this plan)
- (none — no active plan)

## Next

### Unscheduled
- [ ] A better name than the session's title: have `summarise` also write a headline of a few words, and show it where the title is missing or says little — feat — value: H, effort: M — why now: 610 sessions have no summary, and one written before this would have to be paid for again to get a headline. The short format of `list` depends on it too, as about 3 in 10 sessions have no title and others share one or no longer match the work. Suggest the name only: renaming the session itself would write to Claude Code's transcripts
- [ ] Use a session's own closing note where it has one: have `summarise` prefer the name and the open items that Claude gave when the session was wrapped up, unless something later changes them — feat — value: M, effort: L — why now: it changes the same instructions as the headline, and what was left undone is the least reliable part of a summary. Minnel's `/wrap` is one source of such a note. It stays optional, as most sessions have none. Try it on a few sessions first, which needs approval of the cost
- [ ] Summarise the 610 sessions that have no summary, with Haiku 5.5 — chore — value: H, effort: L — why now: once the two items above are done. The estimate was $2.51 on 2026-12-29. It needs a new estimate and approval of the cost
- [ ] Package it as a `gleanings` command that runs from any folder — feat — value: H, effort: L — why now: `python3.15 -m gleanings` works only from the repository's folder
- [ ] `show <session>`: print a session's details, summary and conversation, and the command that resumes it — feat — value: H, effort: M — why now: `search` and `list` give an id, and no command opens it
- [ ] Accept the first few characters of a session's id wherever an id is taken, and refuse them if they fit more than one — feat — value: H, effort: L — why now: the short format of `list` needs ids that fit on its line
- [ ] Short format for `list`, one line for each session: date, project, a name, and whether it has a summary — feat — value: H, effort: L — why now: the listing is already too long to scan. Decide whether it includes sessions without a summary
- [ ] `status`, shown too when no command is given: when `harvest` last ran, what isn't archived yet, and how many sessions have a summary — feat — value: M, effort: M — why now: nothing says that a harvest is due before transcripts expire, and no command at all is an error
- [ ] The same dates everywhere: `--until` for `search` and `summarise`, and forms such as `--since 7d` — feat — value: M, effort: L — why now: only `list` has `--until`
- [ ] Highlight headings and matched words in a terminal, and print plain text when piped or when `NO_COLOR` is set — feat — value: M, effort: L — why now: long results are hard to scan
- [ ] `--json` output for `search` and `list` — feat — value: M, effort: L — why now: scripts could use it, and an API or GUI would build on it

## Later / maybe
- [ ] Delete old sessions from the archive, only on request: list what would go and its size, delete nothing until the user confirms, and let chosen sessions be kept for longer or for good. Never part of `harvest` — feat — value: L, effort: M — why now: not yet, as nothing deletes from the archive and it takes 1.6 GB
- [ ] Remove a chosen transcript from Claude Code's own folder once it is archived — feat — value: M, effort: M — why now: not yet, as it breaks the invariant "Never write to `~/.claude/projects`", which has to be changed on purpose first. It would need a good copy of every file of the session, checked at that moment, a refusal if the session is in use, and the user's confirmation. Find out first what the desktop app does with a session whose transcript has gone
- [ ] An API, or a GUI or web page, over the archive and database — feat — value: L, effort: H — why now: not yet, as the commands should settle first. A server or a dependency outside the standard library would need a decision of its own

## Parked (with reason)
- (none)
