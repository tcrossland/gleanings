# Brief: gleanings

2026-12-29. Status: proposed.

## What it is

`gleanings` keeps a searchable record of Claude Code sessions after their transcripts are gone. It is one Python file
that copies the useful text out of `~/.claude/projects` into a SQLite database, and says when the transcripts are safe
to let expire. It never changes a transcript: Claude Code's own retention setting does the deleting.

It should be small enough to read in one sitting, because it reads everything and the copy it makes can't be made
again.

## Why

- **Desktop sessions never expire.** Claude Code deletes a transcript after 30 days by default, but keeps those from
  the desktop app's Code tab at any age. On the machine measured, that is 659 of 662 sessions and about 8 GB.
- **An age limit alone loses the history.** What was asked, decided and run is worth keeping. It is also a small part
  of the whole: about 119 MB of text.

## Commands

| Command | What it does |
| --- | --- |
| `harvest` | Reads new and changed transcripts into the database, and reports any record type it doesn't recognise |
| `search <text>` | Full-text search, with `--project` and `--since` filters |
| `check` | Lists transcripts that are missing from the database or have changed since they were harvested |

Anything else is a query: the database opens in plain `sqlite3`, and its tables are documented in the file.

## What it keeps

| Kept | Left out |
| --- | --- |
| Prompts and replies: 62 MB | Tool output: 285 MB |
| Shell commands, in full: 57 MB | Input to other tools, except the file path: 51 MB |
| Each tool call's name, and whether it failed | Images, thinking, request records |
| Per session: project, directory, branch, title, dates, cost | |

Measured on 2026-12-29 over 8.2 GB of transcripts, subagents included, with repeated records counted once.

Leaving out tool output is the main trade. It is the largest part of the text and the likeliest to hold credentials.
Without it, the record says that a command failed but not what it printed.

## Rules

- **Read-only.** Nothing in the code writes under `~/.claude`, and a test shows that a full run changes nothing there.
- **Local.** No network access, background process, hooks or dependencies outside Python's standard library.
- **Private.** The database lives outside the repository and only its owner can read it. Known credential patterns are
  masked before text is stored. Patterns miss some, so the database is still treated as private. Test data is made up.
- **Nothing dropped in silence.** Anthropic calls the transcript format internal and changes it between releases. An
  unrecognised record type is counted and reported, and `check` doesn't pass a transcript that holds one until the
  type has been added to the file as kept or ignored.
- **Repeats are stored once.** The same record can appear in several transcripts, as when a session is copied to another
  project folder. Records are matched by `uuid`.
- **Harvested means unchanged since.** `check` passes a transcript only if its size and modification time match the
  harvest.
- **The database keeps what it has.** Harvesting never removes a session because its transcript has gone.

Cost comes from the last `cost-state` record for each session id, since that record is a running total. Of 652 sessions
with a reply, 78 have none. Their cost is shown as unknown, not estimated.

## Out of scope

Deleting or rewriting transcripts, changing settings, summaries, reports, a web interface, other agents' logs, and
Claude's memory files, which don't expire.

## Stages

The model suggestions are judgements, not measured runs.

| Stage | Delivers | Model |
| --- | --- | --- |
| 1. Harvest and check | The parser, tables, masking and both commands, with tests | Opus 5.6: a mistake here is permanent once transcripts expire |
| 2. Search | The search command | Sonnet 5.6: a settled design that is easy to check |

## Done when

- `check` passes every transcript that isn't in use, or gives the reason it can't.
- Ten questions about past work, written before search is built, are answered from the database alone.
- A session is still found after a copy of its transcript is harvested and then deleted.
- A full harvest takes under a minute, and one with nothing new under 5 seconds. Both are targets: a parallel scan of
  the same files took 6 seconds without writing anything.
- The file is under about 500 lines. If it can't be, something is cut before the limit is raised.

## Open questions

1. **Can the tool output go?** Once a transcript expires, its output and images are gone and the session can't be
   resumed. If that is too much to lose for some projects, compressed copies of their transcripts are the simplest
   answer.
2. **What age limit?** 60 days is a starting point. The setting is `desktopSessionCleanupPeriodDays`; which Claude Code
   version it needs is still to be checked.
