---
name: choosing-by-project
description: How --project can choose or leave out the wrong sessions in silence, above all in rm - folders that share a name, a folder lent to a session, leftovers, symlinks - and how to probe it
metadata:
  type: project
---

- **Leftovers and what is unloaded** (2026-12-30, 4d14761..f60f9d7, fixed since). `rm` compared a matching folder with
  every id in the database, not with those that matched, so a session left out was silent. It told people to run
  `harvest` for leftovers that harvest never loads (only a `.desktop-released.json`, or only tool output). "Not in the
  database" never proves "empty": a copy that can't be read, a transcript whose records all bear another session's id,
  and records in an unfamiliar form are missing from `sessions` too.
- **Text that fits everything.** `as_name` turns "é" into "-", which fits every folder, so `is_too_little` has to test
  that form as well as `.` and `-`.
- **Whole paths** (2026-12-30, 85b5f10..d0eb529; check whether these two were fixed). Since 2bb88c3 `sessions.folder`
  holds the project's folder, and text that starts with "/" means that folder and those in it.
  - `removing.fitting` gives one answer for each name. With only `/src/foo-bar` known, `rm --project /src/foo/bar` said
    nothing of the sessions in `-src-foo-bar`, and exited with 0 if it chose any other. The code before named them.
    When a lookup by name replaces a guess, ask what it says of the other folder with that name.
  - `selection.FOLDER` lends a folder to a session that was never in its own. The README said to read the list, but
    the list puts such a session under the lent folder, unmarked. When a finding is answered with advice, follow the
    advice on the finding's own example.
- **Grown versus rebuilt.** `folder` in `database.ADD_SESSION` can still depend on the order with three parts, if a
  subagent's is loaded before the session's own transcript.

**Why:** `rm` has no undo, and people use it to get rid of secrets: both a session too many and one left out in silence
are the worst results.

**How to apply:** run the same probe on the code before the change, to see what it named. Try each of two folders with
one name, with one known, both or neither, and with a file that isn't in the database. For numbers from the real
archive, `database.load` into `:memory:` leaves no copy on the disk. See also [[deleting-sessions]].
