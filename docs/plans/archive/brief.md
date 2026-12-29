# Brief: gleanings

2026-12-29. Status: done, and no longer updated. The [README](../../../README.md) describes `gleanings` as it is now. The
plan that built it is [first-version.md](first-version.md).

## What it is

`gleanings` keeps Claude Code sessions after their transcripts expire. It does three things:

- copies each transcript, compressed, into an archive;
- puts the useful text in a SQLite database for searching;
- summarises a session with a Claude model, when asked.

It says when a transcript is safe to let expire. It never changes one: Claude Code's own retention setting does the
deleting. It should be easy to read and to trust, because it reads everything: small modules with one job each, and nothing
outside Python's standard library.

## Why

- **Desktop sessions never expire.** Claude Code deletes a transcript after 30 days by default, but keeps those from
  the desktop app's Code tab at any age. On the machine measured, that is 659 of 662 sessions.
- **An age limit alone loses the history.** What was asked, decided and run is worth keeping.
- **Keeping all of it is cheap.** The transcripts take 8.6 GB, and 1.6 GB compressed.

## Commands

| Command | What it does |
| --- | --- |
| `harvest` | Copies new and changed transcripts to the archive and updates the database |
| `search <text>` | Full-text search over the text and summaries, with `--project`, `--since` and `--until` filters |
| `check` | Lists transcripts with no good copy: missing, changed since, or damaged |
| `status` | Says when the last harvest was, what isn't archived, and how many sessions have a summary. Also runs when no command is given |
| `summarise <session>` | Writes a summary of one session, or of those matching `--project`, `--since` and `--until` |
| `ls` | Prints one line for each session, with `--project`, `--since` and `--until` filters; `-l` prints the summaries instead, by project, and `-ll` adds decisions and what was left undone |

In a terminal, names, headings and the words searched for are highlighted. Elsewhere the output is plain.

Anything else is a query: the database opens in plain `sqlite3`, and its tables are documented in
`gleanings/database.py`.

## The archive

Each transcript is copied byte for byte into a Zstandard file (`.jsonl.zst`), under the same project and session names
as the original. Subagent transcripts and saved tool output beside it are copied too. Claude's memory files are not,
since they don't expire.

- **Every project is copied.** At this size there is nothing to gain from choosing. A whole pass took 6 seconds on
  2026-12-29.
- **A copy can be used without this tool.** `zstd -d --long=27` restores the original file.
- **A copy is proved before it counts.** It is written under a temporary name, decompressed, compared with what was
  read, and only then renamed.
- **History is never overwritten.** Most transcripts only grow, so a longer one replaces its copy. If the new file
  doesn't begin with the old one's contents, both are kept.

The copies are the lasting record, and the database can be rebuilt from them. A parsing mistake, or a change in Claude
Code's format, can therefore be put right later.

## The database

| Kept | Left out, but in the archive |
| --- | --- |
| Prompts and replies: 62 MB | Tool output: 285 MB |
| Shell commands, in full: 57 MB | Input to other tools, except the file path: 51 MB |
| Each tool call's name, and whether it failed | Images, thinking, request records |
| Per session: project, directory, branch, title, dates, cost, summary and its headline | |

Measured on 2026-12-29, subagents included, with repeated records counted once. Records are matched by `uuid`, because
the same one can appear in several transcripts.

Cost comes from the last `cost-state` record for each session id, since that record is a running total. Of 652 sessions
with a reply, 78 have none. Their cost is shown as unknown, not estimated.

## Summaries

A summary is a few lines: the goal, the outcome, decisions made, anything left undone, and a headline that names the
session wherever it is listed. It is stored with the model and date, as a small file in the archive, so that a rebuilt
database still has it. It is marked out of date if the session grows.

- **Only on request.** `harvest` never starts one. `summarise` first shows how many sessions it would send and the
  estimated cost, and goes ahead only with `--yes`.
- **It reads the masked text in the database**, not the archive: prompts and replies from the main session.
- **It runs `claude -p`**, so it needs no API key of its own. The session is run with no tools and no customisations
  (`--tools ""`, `--safe-mode`), and isn't saved (`--no-session-persistence`), so summaries don't add transcripts.
- **Transcript text is treated as material to summarise.** With no tools, an instruction buried in it can at worst
  spoil that summary.

Claude Haiku 5.5 is the starting choice. All 662 sessions hold 71 million characters, about 28 million tokens. At list
prices on 2026-12-29 that is between $3 and $15 to read, depending on how many sessions pass 100,000 tokens. The
longest, at about 820,000 tokens, still fits the model's context of 1 million.

## Rules

- **Read-only.** `gleanings` never writes to `~/.claude/projects`, and a test shows that a full run changes nothing
  there.
- **Local, except for summaries.** `summarise` sends text to Anthropic. Nothing else uses the network. There is no
  background process, no hooks, and no dependency outside Python 3.15 or later, whose standard library includes
  Zstandard.
- **Private.** The archive and database live outside the repository, readable only by their owner. Test data is made up.
- **Credentials.** Known patterns are masked in the database, so they aren't shown in a search or sent for a summary.
  Patterns miss some. The archive is an exact copy, so it holds every credential the transcripts did, and for longer.
- **Nothing dropped in silence.** Anthropic calls the transcript format internal and changes it between releases.
  `harvest` counts and reports any record type it doesn't recognise.
- **Nothing expires here.** Neither the archive nor the database loses a session because its transcript has gone.

## Out of scope

Deleting or rewriting transcripts, changing settings, reports, a web interface, and other agents' logs.

## Stages

The model suggestions are judgements, not measured runs.

| Stage | Delivers | Model |
| --- | --- | --- |
| 1. Archive | Copying in `harvest`, and `check`, with tests | Opus 5.6: a mistake here is permanent once transcripts expire |
| 2. Database and search | The parser, tables, masking and `search` | Sonnet 5.6: the archive makes mistakes repairable. Up a model if masking proves hard |
| 3. Summaries | `summarise`, tried on ten sessions of different lengths | Opus 5.6 to write the prompt and judge the results |

Stage 1 is useful alone: once `check` passes, an age limit can be set.

## Done when

- `check` passes every transcript that isn't in use, or gives the reason it can't.
- A session is restored from the archive byte for byte, and `claude --resume` opens it.
- Deleting the database and rebuilding it from the archive gives the same contents, summaries included.
- Ten questions about past work, written before search is built, are answered from the database alone.
- Ten summaries have been read against their sessions, with no invented outcome.
- A full harvest takes under a minute, and one with nothing new under 5 seconds.
- Each module has one job, and imports run in one direction, with no cycles.

## Open question

**What age limit?** 60 days is a starting point. The setting is `desktopSessionCleanupPeriodDays`, in user settings. For
sessions that the Code tab still lists, it needs Claude Desktop v4.16336.0 or later.
