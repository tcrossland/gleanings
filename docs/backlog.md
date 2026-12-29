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
- [ ] 0.2.0, command-line usability: `ls`, the same dates everywhere, highlighting and `status`: [the plan](plans/command-line-usability.md)

## Next

### Unscheduled
- [ ] `digest`: one short account of a week, or of any dates given, saying what was done in each project and what was left open — feat — value: M, effort: M — why now: nearly every session now has a summary, so it can be written from those, without sending any transcripts again. Without `--yes` it only gives the cost. It would also use the network, which only `summarise` may do, so that invariant has to be changed on purpose first, or the digest made part of `summarise`. It says how many sessions in the period have no summary, or one that is out of date. A summary covers a whole session, and many run past midnight, so a week suits it better than a day. Decide whether digests are saved, and whether to offer a day at all. See first how much of the need `ls` meets
- [ ] `--json` output for `search` and `ls` — feat — value: L, effort: L — why now: scripts could use it, and an API or GUI would build on it

## Later / maybe
- [ ] Use a session's own closing note where it has one: have `summarise` prefer the name and the open items that Claude gave when the session was wrapped up, unless something later changes them — feat — value: M, effort: L — why now: not yet. On 2026-12-29, 143 of 667 sessions had a closing note, but only two from real work had the fixed `Name:`, `Landed:` and `Left open:` lines that Minnel's `/wrap` now ends with. Older notes seldom list what is open, and most were followed by more work. Look again once there are about 20 of the new kind. Try it on a few sessions first, which needs approval of the cost
- [ ] `rm`: delete sessions from the archive, only on request. `gleanings rm 11111111` would take a session's id, or the start of one that fits a single session, as `show` does. It lists the files that would go, with their size, and deletes nothing until the user confirms. Never part of `harvest`. To settle first: what to do while the transcript is still in Claude Code's folder, as the next `harvest` would copy it straight back, so `rm` has to refuse or remember the id; and what becomes of messages that a fork shares with the session, as the database keeps each once. Later, perhaps, choose by age, and keep some sessions for good — feat — value: L, effort: M — why now: not yet, as the archive takes little room next to the transcripts
- [ ] Remove a chosen transcript from Claude Code's own folder once it is archived — feat — value: M, effort: M — why now: not yet, as it breaks the invariant "Never write to `~/.claude/projects`", which has to be changed on purpose first. It would need a good copy of every file of the session, checked at that moment, a refusal if the session is in use, and the user's confirmation. Find out first what the desktop app does with a session whose transcript has gone
- [ ] An API, or a GUI or web page, over the archive and database — feat — value: L, effort: H — why now: not yet, as the commands should settle first. A server or a dependency outside the standard library would need a decision of its own

## Parked (with reason)
- A `rename` command that makes a headline the session's own title in Claude Code: the desktop app ignores a title added to a transcript, as tried on 2026-12-29, and most sessions are the app's. Look again if the app starts to read it, or if most sessions are run in a terminal. [The plan](plans/archive/headline.md) has the design
