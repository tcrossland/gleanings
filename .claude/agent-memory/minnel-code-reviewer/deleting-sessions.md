---
name: deleting-sessions
description: Ways gleanings' rm can report success while text survives or a live session is hit - other sessions' files, links, missing disks, running summarise, config folders - and how to probe it safely
metadata:
  type: project
---

Found in the review of `rm` (2026-12-29, 6d405e8..1b5a01f). The first six were fixed in 6e68589, which was
reviewed on 2026-12-30. What to look for if that code changes, and what was still open then:

- **Success is claimed, not checked.** A resumed or forked transcript can hold records under the old
  session's id. `removing.still_held` now counts messages and calls in the rebuilt database. It misses a
  session that has only a row in `sessions`, its messages having gone to another: `ls` still lists it.
  None of 622 sessions in the real database was like that.
- **"Not there" taken for "never made".** `cli.refuse_if_away` catches dangling links and a database
  without an archive. An archive folder that exists but is empty, as an unmounted mount point is, passes.
- **Advice in a refusal.** Follow it in a probe. That of `refuse_if_away` said to delete the database,
  the last text left once the archive has gone, and then `rm` still refused because of the symlink.
- **Links to the database.** `database.discard` and `rebuild` have to act on the target.
- **A writer without the lock.** `summarise --yes` shares `.summarising`; `rm` takes it alone.
  In the digest review (2026-12-30, 8984f21..7299454) `summarise --digest --yes` returned before that lock, so `rm`
  went ahead while a summary was being sent. Check each early return and new mode in `cli.run_summarise`.
  Fixed in 69859a2, and tried with two real processes: a stand-in `claude` that sleeps, and prints `[]` for `agents`.
- **Which Claude Code is asked.** `claude.own_folder` has to be the folder deleted from.
- **Lists of what stays.** Compare them with Claude Code's documentation, under "Application data".
- **Untested** on 2026-12-30: both calls of `refuse_if_away` one at a time, `own_folder` in `cli.beside`,
  calls in `HELD`, the umask in `run_summarise`. From the first review: `onerror` in `sizes`, the second
  `nothing_unread` in `run_rm`, `visible` in `cli.recall`, "and N more" of `describe_related`.

- **Choosing by project** (2026-12-30, 4d14761..66a2c35, fixed in the commit after). `removing.unloaded` compared a
  matching folder with every id in the database, not with those that matched, so a session left out was silent. The
  common case isn't a moved session: a whole path such as `$PWD` matches only `directory`, never the dashed
  `project`, so a session last in another directory is missed. The same function told people to run `harvest` for
  leftovers that harvest never puts in the database (only a `.desktop-released.json`, or only tool output). Count
  each kind on the real database, read-only and numbers only. `fits_all` let `.` and `-` through.
  The re-run (66a2c35..f60f9d7) found the new advice, "still named after that hold no messages", false: a copy that
  can't be read, a transcript whose records all bear another session's id, and records in an unfamiliar form are
  missing from `sessions` too. Two real transcripts were of the second kind. "Not in the database" never proves
  "empty". Also, `as_name` turns "é" into "-", which fits every folder, so `is_too_little` has to test that form.

- **An answer for many hides what a question shows** (2026-12-30, 31e1df3..6261c13). `rm -i` names the sessions that
  keep shared text in `removing.questions`, beside each question. Answering `a` skips the rest of a project's
  questions, and its list gave only day, id and name, so a fork elsewhere that kept the text was never named, though
  `--yes` names it. Compare what `-i` with `a`, `--yes` and the bare list each say of the same sessions. Also from
  there: sessions of `my.zoo` and `my-zoo` are one project to `by_project`; none were so in the real database.
  Untested then: `enough(known)` in both places, and `beside` left empty when the heading names the sessions.

**Why:** people use `rm` to get rid of secrets, and there is no undo. A false "deleted" is the worst result.

**How to apply:** probe with `RemovingTest` in `tests/test_removing.py` as a base class in a scratch copy.
After each run look for the id and the text in every file, not only through `search`. Never run the real
`claude` with `CLAUDE_CONFIG_DIR` set to a folder that matters: even `claude agents --json` writes a
`.claude.json` there, and did so in the real `~/.claude` during this review. See also
[[silent-omissions-and-path-guards]] and [[summarise-files-and-spending]].
