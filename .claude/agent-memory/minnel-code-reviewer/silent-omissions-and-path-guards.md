---
name: silent-omissions-and-path-guards
description: Recurring ways gleanings can break its own promises - swallowed errors in pathlib, guards that compare path text, proofs made against the live file
metadata:
  type: project
---

Patterns found in the stage 1 review (2026-12-29, range b641b21..9c66bde). Check that each still
applies before citing it.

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

**Why:** the user will let transcripts expire on the strength of `check`, so a silent omission or a
wrong replacement is permanent loss.

**How to apply:** for each new walk, predicate or guard, probe it with a made-up folder: mode 0600,
mode 0, a symlink, a path in different case, a file changed between two steps.
