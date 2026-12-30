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

## Later / maybe
- [ ] Use a session's own closing note where it has one: have `summarise` prefer the name and the open items that Claude gave when the session was wrapped up, unless something later changes them — feat — value: M, effort: L — why now: not yet. On 2026-12-29, only two sessions from real work had a closing note with the fixed `Name:`, `Landed:` and `Left open:` lines that Minnel's `/wrap` now ends with. Older notes seldom list what is open, and most were followed by more work. Look again once there are about 20 of the new kind. Try it on a few sessions first, which needs approval of the cost
- [ ] Make a whole path given to `--project` find all of that project's sessions, in `ls`, `search`, `summarise` and `rm`: it is compared with the directory that a session was last in, and with Claude Code's name for the project, which has `-` for `/`, so it misses sessions that ended in another directory — fix — value: M, effort: M — why now: not yet, as the last part of the path finds them, and `rm` names those it leaves out. On 2026-12-30 it missed 22 of 627 sessions, in 5 projects. It changes what four commands choose, one of which deletes
- [ ] Make `rm -i` usable without scrolling back: it lists every session first and then asks about them one by one, so the details of a session are far above its question. Print each session's details just before its question instead, with the total and what stays at the start — feat — value: M, effort: L — why now: not yet. Up to 0.3.0 the question gave only the id. It now has the day, project and name too, but not the size, the folders or the sessions that share its text
- [ ] `rm` by age: choose the sessions to delete by how old they are, and keep some for good — feat — value: L, effort: M — why now: not yet. `ls --until` piped to `rm` already chooses by date, so what is left is a way to keep some for good
- [ ] Remove a chosen transcript from Claude Code's own folder and keep the archive's copy — feat — value: M, effort: M — why now: not yet. `rm` already finds a session's files and refuses one that is in use. What is left is a mode that keeps the archive, once it has checked a good copy of every file at that moment, and an invariant in `CLAUDE.md` that allows it. The desktop app can't open a session whose transcript has gone, as tried on 2026-12-29
- [ ] Close the gaps that the reviews of `rm` left: say so when a session is left with only its row in the database, end `-i` without a traceback when stdin or stdout is closed, and test the branches that can be broken unnoticed — fix — value: L, effort: L — why now: not yet, as none of them deletes the wrong thing. [The plan](plans/archive/0.3.0.md) lists them under its reviews
- [ ] An API, or a GUI or web page, over the archive and database — feat — value: L, effort: H — why now: not yet, as the commands should settle first. A server or a dependency outside the standard library would need a decision of its own

## Parked (with reason)
- A `rename` command that makes a headline the session's own title in Claude Code: the desktop app ignores a title added to a transcript, as tried on 2026-12-29, and most sessions are the app's. Look again if the app starts to read it, or if most sessions are run in a terminal. [The plan](plans/archive/headline.md) has the design
