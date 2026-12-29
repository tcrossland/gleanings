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
- [ ] Package it as a `gleanings` command that runs from any folder — feat — value: H, effort: L — why now: `python3.15 -m gleanings` works only from the repository's folder
- [ ] Redo a summary that is up to date, for chosen sessions and with another model if one is given: an option of `summarise` that gives the cost first and warns that a refused request may still be charged, keeps the old summary if the new one fails, and never tries again by itself. Also have `summarise` suggest Sonnet for sessions of more than 500,000 characters, with Haiku still the default: of eight sessions of 280,000 to 500,000, Haiku's summary was about as good for five, and nothing shorter was compared. Decide whether to offer an older model too, as Sonnet 5.5 and 5.6 refused two sessions about security research that Haiku 5.5, Sonnet 5 and Opus 4.8 accepted, and the two that 5.5 refused cost $1.12 — feat — value: M, effort: L — why now: on 2026-12-29 Sonnet 5.6 did clearly better than Haiku on the seven longest sessions, and redoing them meant moving files aside by hand
- [ ] Find plurals of words that end in "us": `search status` doesn't find `statuses`, nor `walrus` `walruses`, though the README says it finds words in any form. The index's stemmer cuts the two to different stems — fix — value: M, effort: L — why now: it misses matches without saying so
- [ ] `show <session>`: print a session's details, summary and conversation, and the command that resumes it — feat — value: H, effort: M — why now: `search` and `list` give an id, and no command opens it
- [ ] Accept the first few characters of a session's id wherever an id is taken, and refuse them if they fit more than one — feat — value: H, effort: L — why now: the short format of `list` needs ids that fit on its line
- [ ] Short format for `list`, one line for each session: date, project, a name, and whether it has a summary — feat — value: H, effort: L — why now: the listing is already too long to scan. Decide whether it includes sessions without a summary
- [ ] `digest`: one short account of a week, or of any dates given, saying what was done in each project and what was left open — feat — value: M, effort: M — why now: nearly every session now has a summary, so it can be written from those, without sending any transcripts again. Without `--yes` it only gives the cost. It would also use the network, which only `summarise` may do, so that invariant has to be changed on purpose first, or the digest made part of `summarise`. It says how many sessions in the period have no summary, or one that is out of date. A summary covers a whole session, and many run past midnight, so a week suits it better than a day. Decide whether digests are saved, and whether to offer a day at all. See first how much of the need the short format of `list` meets
- [ ] `status`, shown too when no command is given: when `harvest` last ran, what isn't archived yet, and how many sessions have a summary — feat — value: M, effort: M — why now: nothing says that a harvest is due before transcripts expire, and no command at all is an error
- [ ] The same dates everywhere: `--until` for `search` and `summarise`, and forms such as `--since 7d` — feat — value: M, effort: L — why now: only `list` has `--until`
- [ ] Highlight headings and matched words in a terminal, and print plain text when piped or when `NO_COLOR` is set — feat — value: M, effort: L — why now: long results are hard to scan
- [ ] `--json` output for `search` and `list` — feat — value: M, effort: L — why now: scripts could use it, and an API or GUI would build on it

## Later / maybe
- [ ] Use a session's own closing note where it has one: have `summarise` prefer the name and the open items that Claude gave when the session was wrapped up, unless something later changes them — feat — value: M, effort: L — why now: not yet. On 2026-12-29, 143 of 667 sessions had a closing note, but only one from real work had the fixed `Name:`, `Landed:` and `Left open:` lines that Minnel's `/wrap` now ends with. Older notes seldom list what is open, and most were followed by more work. Look again once there are about 20 of the new kind. Try it on a few sessions first, which needs approval of the cost
- [ ] Delete old sessions from the archive, only on request: list what would go and its size, delete nothing until the user confirms, and let chosen sessions be kept for longer or for good. Never part of `harvest` — feat — value: L, effort: M — why now: not yet, as nothing deletes from the archive and it takes 1.6 GB
- [ ] Remove a chosen transcript from Claude Code's own folder once it is archived — feat — value: M, effort: M — why now: not yet, as it breaks the invariant "Never write to `~/.claude/projects`", which has to be changed on purpose first. It would need a good copy of every file of the session, checked at that moment, a refusal if the session is in use, and the user's confirmation. Find out first what the desktop app does with a session whose transcript has gone
- [ ] An API, or a GUI or web page, over the archive and database — feat — value: L, effort: H — why now: not yet, as the commands should settle first. A server or a dependency outside the standard library would need a decision of its own
- [ ] Choose a licence and add a `LICENSE` file — chore — value: M, effort: L — why now: not yet, as the repository isn't public. Without one, nobody else may use the code

## Parked (with reason)
- A `rename` command that makes a headline the session's own title in Claude Code: the desktop app ignores a title added to a transcript, as tried on 2026-12-29, and most sessions are the app's. Look again if the app starts to read it, or if most sessions are run in a terminal. [The plan](plans/archive/headline.md) has the design
