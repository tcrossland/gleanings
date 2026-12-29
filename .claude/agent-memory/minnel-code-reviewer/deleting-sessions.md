---
name: deleting-sessions
description: Ways gleanings' rm can report success while text survives or a live session is hit - other sessions' files, links, missing disks, running summarise, config folders - and how to probe it safely
metadata:
  type: project
---

Found in the review of `rm` (2026-12-29, range 6d405e8..1b5a01f). None was fixed when this was written,
so check that each still applies before citing it.

- **Success is claimed, not checked.** `removing.remove` never asks the rebuilt database whether the
  sessions are gone. A resumed or forked transcript can hold records under the old session's id, so
  the old session is still found under its own id, and `rm` then says it has no files. Archived
  transcripts here held such messages for 21 of 672 sessions, 3 of them not linked in `ancestors`.
- **"Not there" taken for "never made".** `look_in` uses `lexists` on a path already resolved, so an
  archive linked to a disk that is away counts as no archive. The database is deleted and not rebuilt.
- **Links to the database.** `database.discard` and `rebuild` act on the link, not on its target.
- **A writer without the lock.** `summarise` stores its files outside `sole_use`. A summary stored after
  `rm` stays in the archive and database. `search` doesn't show it, as it joins `sessions`; `ls` counts it.
- **Which Claude Code is asked.** `claude.running` asks about the config folder of the environment, not
  the one that `--source` is in.
- **Lists of what stays.** Compare them with Claude Code's documentation, under "Application data".
  Plans were missing, as were `tasks`, `debug`, `uploads`, `paste-cache` and others.
- **Untested** on the same date: `onerror` in `sizes`, the second `nothing_unread` in `run_rm`, `visible`
  in `cli.recall`, and the "and N more" of `describe_related`.

**Why:** people use `rm` to get rid of secrets, and there is no undo. A false "deleted" is the worst result.

**How to apply:** probe with `RemovingTest` in `tests/test_removing.py` as a base class in a scratch copy.
After each run look for the id and the text in every file, not only through `search`. Never run the real
`claude` with `CLAUDE_CONFIG_DIR` set to a folder that matters: even `claude agents --json` writes a
`.claude.json` there, and did so in the real `~/.claude` during this review. See also
[[silent-omissions-and-path-guards]] and [[summarise-files-and-spending]].
