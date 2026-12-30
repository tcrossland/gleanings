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
- [ ] Make `rm -i` usable for many sessions: print each session's details just before its question, not in a list far above it, and group the questions by project. Take `a` for the rest of a project and `q` to stop asking. End with how many were kept and deleted. Leave out what says nothing, such as `file-history: 0 files`, and don't repeat the same related sessions under each. End without a traceback on Ctrl-C, and when stdin or stdout is closed — feat — value: H, effort: M — why now: on 2026-12-30, 124 of 627 sessions, in 47 of 89 projects, were in temporary folders, and one question for each is too many. The question now gives the day, project and name, but not the size, the folders or the related sessions
- [ ] Close the other gaps that the reviews of `rm` left: say so when a session is left with only its row in the database, and test the branches that can be broken unnoticed — fix — value: L, effort: L — why now: it is the same code as the item above. None of them deletes the wrong thing. [The plan](plans/archive/0.3.0.md) lists them under its reviews
- [ ] `rm --since` and `--until`, as `ls` has them, with `--project` or alone — feat — value: M, effort: L — why now: `rm --project` already chooses with the same filter, so little is left to do. Until then, `ls --until` can be piped to `rm`. A way to keep some sessions for good can wait until it is needed
- [ ] Make a whole path given to `--project` find all of that project's sessions, in `ls`, `search`, `summarise` and `rm`: it is compared with the directory that a session was last in, and with Claude Code's name for the project, which has `-` for `/`, so it misses sessions that ended in another directory — fix — value: M, effort: M — why now: `rm --project "$PWD"` is the natural thing to type. It comes after the other work on `rm`, as the last part of the path finds them, and `rm` names those it leaves out. On 2026-12-30 it missed 22 of 627 sessions, in 5 projects. It changes what four commands choose, one of which deletes, so it needs a review of its own

## Later / maybe
- [ ] Say when `search` has found more than the ten sessions it prints, and add `--limit` — feat — value: M, effort: L — why now: not yet. It stops at ten without saying so, with `--json` too
- [ ] Use a session's own closing note where it has one: have `summarise` prefer the name and the open items that Claude gave when the session was wrapped up, unless something later changes them — feat — value: M, effort: L — why now: not yet. On 2026-12-29, only two sessions from real work had a closing note with the fixed `Name:`, `Landed:` and `Left open:` lines that Minnel's `/wrap` now ends with. Older notes seldom list what is open, and most were followed by more work. Look again once there are about 20 of the new kind. Try it on a few sessions first, which needs approval of the cost
- [ ] Remove a chosen transcript from Claude Code's own folder and keep the archive's copy — feat — value: M, effort: M — why now: not yet. `rm` already finds a session's files and refuses one that is in use. What is left is a mode that keeps the archive, once it has checked a good copy of every file at that moment, and an invariant in `CLAUDE.md` that allows it. The desktop app can't open a session whose transcript has gone, as tried on 2026-12-29
- [ ] Tell projects apart when the last part of their folders is the same, in `ls` and in the question of `rm -i` — feat — value: M, effort: L — why now: not yet. On 2026-12-30, four names were shared by several projects
- [ ] Add `--version`, and leave the usage line out of errors that aren't about usage, such as "no such session" — feat — value: L, effort: L — why now: not yet, as neither gets in the way

## Parked (with reason)
- An API, or a GUI or web page, over the archive and database: high effort for little value, and nothing has called for it. A server or a dependency outside the standard library would need a decision of its own. Look again if there is a use that the commands and `--json` can't serve
- A `rename` command that makes a headline the session's own title in Claude Code: the desktop app ignores a title added to a transcript, as tried on 2026-12-29, and most sessions are the app's. Look again if the app starts to read it, or if most sessions are run in a terminal. [The plan](plans/archive/headline.md) has the design
