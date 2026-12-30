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
- [ ] Have `rm` say when another fork of the same session keeps text: two forks repeat what came before them, but `rm` links a session only to those it was made from and those made from it. So when the original and one fork go, nothing says at the fork's question that the other still has that text — fix — value: M, effort: M — why now: people use `rm` to be rid of secrets. On 2026-12-30, 215 of 614 sessions had such a fork beside them, and one had 27, so first decide how to say it without a long list of ids. The database can't tell which forks hold a message, as it keeps each one once, under one session
- [ ] Have `rm` keep the database when it holds nothing of the sessions deleted, instead of building it again — feat — value: M, effort: L — why now: on 2026-12-30, deleting two leftover markers took 41 s, nearly all of it to load 3,090 transcripts again. It has to be sure first: no copy that it deletes was loaded, and no message, call, summary or session has the id. In any other case the database still goes first, so that being cut off can't leave deleted text in it
- [ ] Have `rm --project` say when a session that the database lacks is only a marker from the desktop app (`.desktop-released.json`), and that its id deletes it: now it says to run `harvest`, which never changes that, and to look at the files — fix — value: M, effort: L — why now: on 2026-12-30, 49 of the 333 such sessions were only that. Any other file keeps the advice as it is, as it may be all that is left of a session
- [ ] Refine `summarise --digest`: keep each digest, so that it can be read again without paying, and let the next one build on it, with what is new, what is still open and what the user has marked as settled — feat — value: M, effort: M — why now: each run pays again and starts from nothing. On 2026-12-30 one took 2 min 30 s and $0.52, and of its 25 open items three were finished, two partly out of date and one given twice. First decide which of these are worth having. A kept digest also holds text from its sessions, so `rm` would have to delete it with any of them
- [ ] Find sessions by file: `search --file <path>` lists those that read or changed it, latest first — feat — value: H, effort: L — why now: the database already has the paths, but `search` doesn't look at them. On 2026-12-30 it held 26,968 calls with a path, and 554 files had been changed in more than one session. A change made by a shell command records no path, so look for the name in commands too, and say which kind of match each one is
- [ ] Let `search` take an exact phrase in quotes, and `--all` to require every word — feat — value: H, effort: L — why now: it finds sessions with any of the words, so adding a word widens the search. Best done with the item above, as both change `search`
- [ ] List the sessions that hold credentials, by where `harvest` masked something, to say what to replace and what to give to `rm` — feat — value: H, effort: M — why now: the archive keeps transcripts as they were, so a leaked key stays there. On 2026-12-30, 18 of 613 sessions had something masked. Never print the credential itself. Some will be made-up keys from tests, and unknown kinds are missed, so the list can't say that a session is clean

## Later / maybe
- [ ] Say when `search` has found more than the ten sessions it prints, and add `--limit` — feat — value: M, effort: L — why now: not yet. It stops at ten without saying so, with `--json` too
- [ ] Use a session's own closing note where it has one: have `summarise` prefer the name and the open items that Claude gave when the session was wrapped up, unless something later changes them — feat — value: M, effort: L — why now: not yet. On 2026-12-29, only two sessions from real work had a closing note with the fixed `Name:`, `Landed:` and `Left open:` lines that Minnel's `/wrap` now ends with. Older notes seldom list what is open, and most were followed by more work. Look again once there are about 20 of the new kind. Try it on a few sessions first, which needs approval of the cost
- [ ] Remove a chosen transcript from Claude Code's own folder and keep the archive's copy — feat — value: M, effort: M — why now: not yet. `rm` already finds a session's files and refuses one that is in use. What is left is a mode that keeps the archive, once it has checked a good copy of every file at that moment, and an invariant in `CLAUDE.md` that allows it. The desktop app can't open a session whose transcript has gone, as tried on 2026-12-29
- [ ] Tell projects apart when the last part of their folders is the same, in `ls`, as `rm` now does — feat — value: M, effort: L — why now: not yet. On 2026-12-30, four names were shared by several projects
- [ ] Add `--version`, and leave the usage line out of errors that aren't about usage, such as "no such session" — feat — value: L, effort: L — why now: not yet, as neither gets in the way
- [ ] Add up costs by project and by week — feat — value: M, effort: L — why now: not yet. `show` gives the cost of one session, and nothing adds them up. On 2026-12-30, 544 of 613 sessions had a cost recorded by Claude Code. By model would need the parser to keep more. First check whether a fork's cost repeats that of the session it came from
- [ ] Help `harvest` run by itself: describe a daily job in the README, for `launchd` and for Linux, and have `status` warn when the last harvest is old — feat — value: M, effort: L — why now: not yet. Claude Code deletes a terminal session's transcript after 30 days by default, so a forgotten harvest loses it for good. Sessions from the desktop app are kept. Look again if most sessions are run in a terminal

## Parked (with reason)
- An API, or a GUI or web page, over the archive and database: high effort for little value, and nothing has called for it. A server or a dependency outside the standard library would need a decision of its own. Look again if there is a use that the commands and `--json` can't serve
- A `rename` command that makes a headline the session's own title in Claude Code: the desktop app ignores a title added to a transcript, as tried on 2026-12-29, and most sessions are the app's. Look again if the app starts to read it, or if most sessions are run in a terminal. [The plan](plans/archive/headline.md) has the design
