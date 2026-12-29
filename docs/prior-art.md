# Prior art

2026-12-29. Existing tools compared with [the brief](brief.md).

**Recommendation: don't build the harvester yet. Try agentsview first.** It already covers most of stages 2, 3 and 5.
The one requirement it plainly fails is removing secrets before they are stored. Build only what a trial shows is
missing.

## How this was checked

GitHub was searched with eight queries, and the web with two. Eight candidates were cloned at their latest commit, and
their licence files, documentation and parts of their source were read. Nothing was installed or run, so every
capability below is what a project says or what its code appears to do. The search found dozens of smaller tools that
weren't opened.

## The candidates

"Keeps" means that a session stays in the archive after Claude Code deletes its transcript. That is essential here,
because the plan is to let transcripts expire.

| Tool | Licence | Keeps | Secrets | Verdict |
| --- | --- | --- | --- | --- |
| [agentsview](https://github.com/kenn-io/agentsview) (Go) | MIT | Yes | Masked on display and export, stored in clear | Try first |
| [deja-vu](https://github.com/vshulcz/deja-vu) (Go) | MIT | Yes | Replaced when indexed | Runner-up |
| [ai-session-search](https://github.com/ahundt/ai-session-search) (Rust) | Apache-2.0 | Yes | Not established | Reserve |
| [claude-vault](https://github.com/kuroko1t/claude-vault) (Rust) | MIT | Yes | No handling found | Too little: no cost, tokens or tool results |
| [memex](https://github.com/nicosuave/memex) (Rust) | MIT | **No** | Redacted for its model feature | Ruled out |
| [session-knowledge](https://github.com/nameforjt-afk/session-knowledge) (Python) | MIT | **No** | Replaced when indexed, originals kept in a separate vault | Ruled out, but the nearest to the brief's design |
| [cc-warehouse](https://github.com/CaptainCodeAU/cc-warehouse) (Python) | PolyForm Noncommercial 1.0.0 | Yes, as originals | Not checked further | Ruled out on licence |
| [coding_agent_session_search](https://github.com/Dicklesworthstone/coding_agent_session_search) (Rust) | MIT with a rider barring OpenAI, Anthropic and anyone acting for them | Yes | Not checked further | Ruled out on licence |

## agentsview against the brief

The commit read was `0ce0f84`. The latest release was v0.53.0, published 2026-12-22.

| Requirement | Finding |
| --- | --- |
| Keeps sessions whose transcript has gone | Met. Its rules call SQLite "the persistent archive", and rebuilds copy those sessions across |
| Full-text search, with filters | Met, with optional semantic search |
| Cost and tokens, repeats counted once | Appears met. Usage rows are grouped by Claude message and request id, and `cost-state` records are read. To be tested |
| Subagents linked to their parent | Met |
| Failed tool calls | Met with full content; mostly lost under `"transcripts"` |
| Refused permissions | Not established. `denied` counts as a failure, but no separate report was found |
| Images left out | Met, with `tool_result_images = "drop"`. The default keeps them |
| Summaries on request | Met. It can use a configured model endpoint. A cost estimate beforehand wasn't found |
| Nothing leaves the machine | Mostly met. Telemetry is off unless turned on. Update checks are on by default and can be turned off |
| **Secrets removed before storage** | **Not met.** Its security policy says to treat the archive as if it holds every secret in any indexed session |
| **Never writes to `~/.claude`** | **Not met in full.** `prune` deletes source transcripts, and it can install skills there. Both are explicit commands |
| List of sessions safe to let expire | Not found |

The `archive_content` setting decides how much is kept, and both useful values cost something:

- **`"full"`** keeps commands and tool output, so failures can be searched. Any credential a tool printed is kept too.
- **`"transcripts"`** drops tool inputs and output, where credentials are most likely to be. Commands can't be searched,
  and failure detection that depends on output stops working. The project says it isn't a redaction guarantee.

It is also far larger than the brief's tool: a daemon, a web interface, desktop apps and support for many agents. It
moves quickly, with 53 minor versions since February 2026, so an upgrade could change the archive. Back the archive up
before each one.

## deja-vu

It replaces known credential shapes before writing its index and keeps sessions whose transcripts were deleted, so it
meets the two requirements that matter most. It is the choice if storing secrets in clear is unacceptable. Three
cautions:

- Its index is a format of its own rather than SQLite, so ad hoc queries need its command line.
- Its purpose is feeding memory back to agents. Installing it adds hooks and guidance to their configuration.
- `deja secrets --scrub` rewrites source transcripts, which the brief forbids.

## The trial

Keep it apart from normal use: a data directory of its own (`AGENTSVIEW_DATA_DIR`), images dropped, update checks off,
no skills installed, `prune` never run. Then check:

1. `~/.claude/projects` is unchanged by a full import, apart from sessions that were running.
2. Every transcript is present, or its absence is explained.
3. Costs for ten sessions agree with their `cost-state` records, including one session copied between project folders.
4. After a copied transcript is imported and then deleted, a full resync still finds it.
5. Ten questions about past work, written beforehand, are answered.
6. The archive's size and import time, under both `"full"` and `"transcripts"`.

## What would be left to build

If the trial passes, `gleanings` shrinks to a release check: compare the transcripts on disk with the archive, list any
that are missing or out of date, and say whether an age limit is safe to set. That is a script, and may not need a
repository of its own. If stored secrets turn out to be the obstacle, try deja-vu before building anything.
