---
name: deleting-sessions
description: Ways gleanings' rm can report success while text survives or a live session is hit - other sessions' files, links, missing disks, running summarise, config folders - and how to probe it safely
metadata:
  type: project
---

Found in the review of `rm` (2026-12-29, 6d405e8..1b5a01f). The first six were fixed in 6e68589, which was
reviewed on 2026-12-30. What to look for if that code changes, and what was still open then:

- **Success is claimed, not checked.** A resumed or forked transcript can hold records under the old
  session's id. `removing.still_held` now counts messages and calls in the rebuilt database. Since bb915ad
  (2026-12-30) it also reports one with only a row in `sessions`, which `ls` lists with its title.
- **"Not there" taken for "never made".** `cli.refuse_if_away` catches dangling links and a database
  without an archive. An archive folder that exists but is empty, as an unmounted mount point is, passes.
- **Advice in a refusal.** Follow it in a probe. That of `refuse_if_away` said to delete the database,
  the last text left once the archive has gone, and then `rm` still refused because of the symlink.
- **Links to the database.** `database.discard` and `rebuild` have to act on the target.
- **A writer without the lock.** `summarise --yes` shares `.summarising`; `rm` takes it alone.
  `summarise --digest --yes` once returned before that lock (fixed in 69859a2). Check each early return and new mode
  in `cli.run_summarise`, with two real processes: a stand-in `claude` that sleeps, and prints `[]` for `agents`.
- **Which Claude Code is asked.** `claude.own_folder` has to be the folder deleted from.
- **Lists of what stays.** Compare them with Claude Code's documentation, under "Application data".

- **Choosing by project** (2026-12-30, 4d14761..66a2c35, fixed in the commit after). `removing.unloaded` compared a
  matching folder with every id in the database, not with those that matched, so a session left out was silent. The
  common case isn't a moved session: a whole path such as `$PWD` matches only `directory`, never the dashed
  `project`, so a session last in another directory is missed. The same function told people to run `harvest` for
  leftovers that harvest never puts in the database (only a `.desktop-released.json`, or only tool output). Count
  each kind on the real database, read-only and numbers only. `fits_all` let `.` and `-` through.
  The re-run (66a2c35..f60f9d7) found the new advice, "still named after that hold no messages", false: a copy that
  can't be read, a transcript whose records all bear another session's id, and records in an unfamiliar form are
  missing from `sessions` too. "Not in the database" never proves
  "empty". Also, `as_name` turns "é" into "-", which fits every folder, so `is_too_little` has to test that form.

- **An answer for many hides what a question shows** (2026-12-30, 31e1df3..3cf06af). `a` in `rm -i` skips questions
  that name the sessions keeping shared text. Fixed in aed43af for sessions outside the project: `some` in
  `removing.questions` names them in the heading. Since bb915ad `kept` in
  `questions` names those kept earlier in the project, at each later question. Still unsaid (probed 2026-12-30): two
  forks of one session aren't `RELATED`, so with the original and one fork going, the other isn't named as keeping text.
  Compare what `-i` with `a`, `--yes` and the bare list each say of the same sessions.

- **Choosing by day** (2026-12-30, a41d751..ea8ba57, fixed in the commit after). `removing.unharvested` settled the days
  once, before the lock, so a session that was resumed and closed while `-i` waited still went. `refuse_if_later` in
  `cli.py` now asks again under the lock. A session whose stale day is before `--since` was left out in silence, and
  is now named. The order matters twice: transcripts then copies in `unharvested`, and late sessions, `by_then` and
  `listed` in `pick_matching`. To test an order, stop a harvest between its copying and loading (`database.update`
  raising KeyboardInterrupt): a whole harvest hides nothing. The second check can hide a mistake in the first, so
  look at which of the two spoke.
  The re-run (ea8ba57..d678e49) broke each check and each order in turn, and a test failed every time. Still silent: with
  `--project` and `--since`, a late session in a fitting folder that `ls` puts elsewhere, with a day before `--since`.

**Why:** people use `rm` to get rid of secrets, and there is no undo. A false "deleted" is the worst result.

**How to apply:** probe with `RemovingTest` in `tests/test_removing.py` as a base class in a scratch copy.
After each run look for the id and the text in every file, not only through `search`. Never run the real
`claude` with `CLAUDE_CONFIG_DIR` set to a folder that matters: even `claude agents --json` writes a
`.claude.json` there, and did so in the real `~/.claude` during this review. See also
[[silent-omissions-and-path-guards]] and [[summarise-files-and-spending]].
