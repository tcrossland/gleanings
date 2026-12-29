# Brief: gleanings

2026-12-29. Status: proposed. `gleanings` is a working name.

## What it is

`gleanings` is a local command-line tool that reads Claude Code's session transcripts, keeps the small part worth
keeping in a searchable SQLite database, and reports which transcripts can then be let go. It never edits a
transcript. Claude Code's own retention setting does the deleting.

## Why

- **Nothing expires.** Claude Code deletes a transcript after 30 days by default, but keeps sessions started or last
  continued in the desktop app's Code tab at any age. On this machine that is 659 of 662 sessions and nearly all the
  bytes: about 8 GB, and all but three were last written to on or after 2026-11-20.
- **What's worth having is hard to reach.** What was decided, what failed, what a session cost and where a piece of
  work happened are spread over some 3,000 JSONL files, among images and request records.
- **Deleting blind loses it.** An age limit is one setting, but turning it on before a harvest discards the record.

Disk space alone doesn't justify this: 193 GB is free. The searchable history is the reason, and the space comes back
as a side effect.

## What is there

All 8,236 MB of JSONL under `~/.claude/projects`, scanned on 2026-12-29. No line failed to parse.

| Record type | MB | Of which base64 |
| --- | ---: | ---: |
| `user` (prompts and tool results) | 3,486 | 2,413 |
| `api-request-blob` | 1,383 | 861 |
| `assistant` | 1,242 | 264 |
| `attachment` | 1,103 | 2 |
| `api-request-shape` | 460 | 0 |
| `api-request` | 268 | 0 |
| Everything else | about 290 | 0 |

- **Images are 38% of the total**, about 3,120 MB. Many are stored twice in one record, once in the message and once
  in `toolUseResult`: repeats within a record come to 1,067 MB.
- **Not all base64 is an image.** About 420 MB is signatures on thinking blocks, so a rule that strips any long
  base64 string would damage the conversation.
- **Records recur across files.** 168,597 records (1,321 MB) carry a `uuid` already seen, and five session ids appear
  in more than one project folder. Counting tokens or cost without removing repeats would overstate both.
- **Subagents hold 1,328 MB**, in files of their own below the parent session.
- **Auto memory lives in the same tree**: 59 `memory/` folders. They aren't transcripts and don't expire.

## How it works

1. **Harvest.** Read each transcript once and write to the database:
   - a row per session: project, working directory, branch, title, start and end, models, tokens, cost, lines
     changed, parent session, source path;
   - the text of prompts and replies, indexed with FTS5;
   - a row per tool call: name, a short form of its input, whether it failed, whether permission was refused.

   Images, signatures, request records and full tool output are left out. A later run reads only what changed.
2. **Search and report.** Full-text search with filters for project, branch, date and model. Reports on cost by
   project and model, commands that fail most, permissions refused most, and files read most.
3. **Summarise, on request.** A model writes a short abstract of chosen sessions from the harvested text: goal,
   outcome, decisions, what was left. It gives an estimated cost first and never runs over everything by default.
4. **Release.** List the sessions older than a given age that are fully harvested, and any that aren't. When none is
   outstanding, print the `desktopSessionCleanupPeriodDays` setting to add. The user adds it.

## Requirements

**Safe.**

- `~/.claude` is opened for reading only. There is no `--apply`, and no code path that writes there.
- A session counts as harvested only if its file's size and modification time still match the harvest.
- A session still being written is harvested as far as its last complete line and marked open.

**Private.** Transcripts hold whatever passed through a tool, credentials included.

- The database lives outside the repository, readable only by its owner.
- Text is checked for secrets before it is stored, and matches are replaced by a marker. This matters more here than
  in the transcripts, because the database outlives them.
- Nothing leaves the machine except the text sent for a summary, and the tool says what that is first.
- Test fixtures are synthetic. No real transcript text, project name or path is committed.

**Tolerant of change.** Anthropic documents the entry format as internal and liable to change in any release.

- Parsing sits in one module that turns a line into a typed record or into "unknown".
- Unknown record types and fields are counted and reported by Claude Code version, never dropped in silence.
- Transcript text is data. The summariser gets no tools and treats instructions in the text as content.

**Small.** Python, on the newest release in bugfix support, with the standard library only unless a stage shows a
need. Pure functions from lines to records, with file and database access at the edges.

## Out of scope

- Rewriting or compacting transcripts. It risks breaking resume, depends on an undocumented format, and gains little
  over harvesting and letting them expire.
- Editing auto memory, which `/minnel:vacuum` and `/minnel:retro` cover.
- Deleting files, or changing Claude Code's settings.
- Live monitoring, a web interface, other machines, other agents' logs.

## Stages

Model suggestions are judgements, not measured runs.

| Stage | Delivers | Model |
| --- | --- | --- |
| 1. Prior art and format | Existing tools checked, with licences; a record of the types and fields used; a decision to build or adopt | Opus 5.6: the build-or-adopt choice decides the rest |
| 2. Harvest | Parser, schema, incremental run, removal of repeats, secret check | Opus 5.6: a mistake here is permanent once transcripts expire |
| 3. Search and reports | The query commands | Sonnet 5.6: settled design, easy to check. Up a model if ranking proves poor |
| 4. Release report | The outstanding list and the setting | Opus 5.6: small, but a wrong "safe to delete" loses data |
| 5. Summaries | Prompt, cost estimate, trial on ten sessions | Opus 5.6 to design the prompt; the trial picks the model that runs it |

Stages 1 to 4 are useful without 5.

## Done when

- Every transcript is harvested or listed with the reason it wasn't.
- Session costs agree with the `cost-state` records, with repeats across files counted once.
- Ten questions about past work, written before the search is built, are answered from the database alone.
- A run with nothing new finishes in under 10 seconds, and a full harvest in under 5 minutes. A plain scan of the
  same files took 116 seconds.
- A test shows that a full run leaves `~/.claude` unchanged.
- The user has set an age limit for Code tab transcripts, or decided not to.

## Open questions

1. **Is the text enough?** Once a transcript expires, its tool output and images go, and the session can't be resumed.
   The alternative is to keep compressed originals for chosen projects.
2. **What age limit?** 60 days is a starting point. The setting has a version requirement, still to be read.
3. **How big is the database?** Not estimated. Stage 2 measures it on a sample before the schema is fixed.
4. **Public or private repository?** The requirements assume it could become public.
5. **Should repeated lessons become memory or rules?** A report could propose them. Leave this until search has been
   in use for a while.
