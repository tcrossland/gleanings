# ADR 0001 — `rm` deletes Claude Code's copy as well as the archive's

**Status:** accepted   **Date:** 2026-12-29

## Context

`gleanings` was built never to write to `~/.claude/projects`, and never to delete from its own archive. But some sessions
should go for good, such as one that holds a password. Nothing else does that for a single session: Claude Code's `purge`
deletes a whole project, and the desktop app's delete can leave the transcript behind.

Nearly every archived session still has its transcript in Claude Code's folder. Deleting only the archive's copy would
achieve nothing, as the next `harvest` would bring it back.

## Decision

`gleanings rm <id>... --yes` deletes everything named after the sessions it is given: in `~/.claude/projects`, in
`~/.claude/file-history`, and in the archive. It then builds the database again. `-f` is short for `--yes`, and `-i` asks
about each session instead. Without any of these it only lists what would go.

- It is the only command that deletes from the archive or from Claude Code's folders. No other may call the code that
  does.
- It deletes nothing if any of the sessions has a running process, or if it can't tell. `-f` doesn't override that. The
  `claude` command speaks only for its own config folder, so that has to be the one deleted from.
- It doesn't run while `summarise` does, which could store a summary of a session just deleted, or send one for a digest.
  A second lock sees to that, as `summarise` can run for longer than `harvest` should have to wait.
- It accepts only ids that are UUIDs, and follows no symlinks.
- The database goes first and the archive's copies last. If `rm` is cut off, running it again finishes the job.

Amended 2026-12-30: `--project` can choose the sessions instead of ids. They are those that `ls --project` lists, so
that `ls` shows what would go. It refuses text without a letter or digit, such as an empty shell variable or `.`, but
other text can still fit more than one project. It names any session that it leaves out though it has files in a folder
that fits. Everything above holds for these sessions too.

Amended 2026-12-30: an answer of `a` to `-i` deletes the session asked about and the rest of its project, which are
listed above the project's first question. Nothing is deleted until the questions end, so Ctrl-C at one deletes nothing.

Amended 2026-12-30: `--since` and `--until` can choose the sessions too, alone or with `--project`, by the day they
ended. They are those that `ls` lists for the same options, and `rm` prints the days. It can't tell the day of a session
that the database lacks. With a project it names those in a folder that fits. Without one it only counts them, as they
can be many, and nothing says that they were meant. It also names and leaves out a session
that may have ended after `--until`, or late enough for `--since`, as the archive or the database doesn't have the latest
of its transcripts, a subagent's included. With `--until`, it checks this again just before it deletes, as a session can
go on while `-i` asks.

Amended 2026-12-30: a `--project` that starts with `/` means that folder and those in it, in every command, so it can't
take in a sibling whose name starts the same way. The database now keeps each project's folder, as Claude Code's name for
it can stand for several. So a session that ended elsewhere is found too, and `rm` goes by the name only for a session
whose own transcript doesn't give its project's folder. It marks one that it takes for a session of the only folder known
with that name.

## Consequences

- One command removes a session's transcript, its copies and its file history. Other traces stay, such as plans, prompts
  in Claude Code's history, and text repeated in a forked or resumed session. `rm` says so, but doesn't delete them.
- There is no undo. The list, the consent and the refusals are all that prevent a mistake.
- Two invariants in `CLAUDE.md` now name `rm` as their exception.
- `rm` depends on how Claude Code names its files. If that changes, `rm` may leave some behind.
- Each run rebuilds the whole database, which takes longer as the archive grows.

## Alternatives considered

- Delete only the archive's copy, and keep a list of ids that `harvest`, `status` and `check` skip — rejected because the
  text would still be in Claude Code's folder, and three commands would need to know about the list.
- Move the files to a bin — rejected because the text would still be there.
- Delete the session's rows from the database — rejected because messages shared with a fork would go too, and SQLite
  can leave deleted text in the file.
