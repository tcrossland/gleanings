---
name: silent-omissions-and-path-guards
description: Recurring ways gleanings can break its own promises - swallowed errors in pathlib, guards that compare path text, proofs made against the live file
metadata:
  type: project
---

Patterns found in the stage 1 review (2026-12-29, range b641b21..9c66bde). Check that each still
applies before citing it. All three were fixed in b65f347, and reverting each fix made a test fail
(re-run of 2026-12-29, range 9c66bde..2ef0421).

- **pathlib hides errors.** `Path.is_file()`, `Path.exists()` and `Path.rglob()` turn permission
  errors into "not there". Seen in `find_files` (source side) and in `check`'s `archive.rglob`
  (archive side). `check` must never exit 0 because something couldn't be looked at.
- **Path guards that compare text.** `is_relative_to` after `resolve()` misses a path typed in
  different case, because macOS volumes ignore case by default and `resolve()` keeps the case as
  typed. Seen in `main`'s check that the archive and source are apart. `samefile` on the
  ancestors catches it.
- **Proof against a moving target.** Transcripts change while they are read. Decisions about
  replacing a copy must compare archive files with each other, not with the live transcript. Seen
  in `copy_file` with `begins_with_copy`.
- **Fixes that leave the README's advice behind.** Follow each row of "If `check` reports a problem"
  on made-up files and run `check` again. On 2026-12-29 the symlink row left `check` failing for
  good, and the "set aside" row ignored a transcript that had been rewritten as well as damaged.
- **Behaviour recorded in the plan but not tested.** Compare the plan's Deviations with the tests.
  On 2026-12-29, copying files directly under the source folder had none.
- **The same again in `list`.** In the review of 2026-12-29 (b180145..f5d3a92), `summaries.read_all`
  used `Path.glob`, which skips a folder that can't be read, so `list` said that its session had no
  summary and exited with 0. A summary whose session isn't in the database was left out unmentioned.
- **Home prefix as text.** On the same date `outcome.shorten` compared text, so `/made/tomcat` became
  `~cat` for a home of `/made/tom`.
- **Those two are fixed in 27451eb and 3359d76**, and reverting parts of each made a test fail (re-run
  of 2026-12-29, f5d3a92..27451eb). What was left, and fixed after that run: `listing.totals` with only
  strays said "0 summaries. Every matching session has one.", and `list` didn't mention a damaged file
  whose session isn't in the database. After a new count is added to a total, try it with every other count at zero.
- **Printed commands.** In the `show` review (2026-12-29, ec37bff..e23fcc4) `describe_session` passed the
  command to resume through `visible`, after quoting, so a folder with a no-break space in its name came
  out as another folder. It also went to the directory a session was last in, which is often below the
  project's folder. Run printed commands on made-up folders with odd names, and with `cwd` in a subfolder.
- **`is_file` again.** On the same date `showing.resume` said that an unreadable transcript "has gone".
- **Those are fixed in 1001588** (re-run of 2026-12-29), except where a session last ran outside its
  project's folder: `resume` then falls back to that last directory without saying so. When a fix looks something
  up, count in the database (read-only, numbers only) how often the lookup fails, and check what happens then.

- **The archive's side blamed on the transcript.** In the `status` review (2026-12-29, 55b2208..e009940)
  `find_waiting` named the transcript as unreadable when its copy was. With the output folder at mode 0,
  `status` also printed "none yet" for the last harvest. Try mode 0 on each side of a comparison separately.

**Why:** the user will let transcripts expire on the strength of `check`, so a silent omission or a
wrong replacement is permanent loss.

**How to apply:** for each new walk, predicate or guard, probe it with a made-up folder: mode 0600,
mode 0, a symlink, a named pipe, a path in different case, a file changed between two steps. Revert
each fix in a scratch copy to see whether a test notices.
