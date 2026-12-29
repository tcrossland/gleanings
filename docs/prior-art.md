# Prior art

2026-12-29. Existing tools that archive or search Claude Code transcripts, compared with [the brief](plans/archive/brief.md).

**Decision: build a small tool.** Several projects do more than the brief asks. None of those examined is small enough
to read in full while also keeping exact copies of transcripts, masking credentials in search and recording cost.

## How this was checked

GitHub was searched with eight queries, and the web with two. Eight candidates were cloned, and their licence files,
documentation and parts of their source were read. None was installed or run, so what follows is what each project says
or what its code appears to do. Dozens of smaller tools turned up in the search and weren't opened, so one of them may
fit.

## The candidates

"Keeps" means that a session stays in the archive after Claude Code deletes its transcript.

| Tool | Licence | Keeps | Credentials | Why not |
| --- | --- | --- | --- | --- |
| [claude-vault](https://github.com/kuroko1t/claude-vault) (Rust) | MIT | Yes | No handling found | Closest in size, but no cost or failed calls |
| [agentsview](https://github.com/kenn-io/agentsview) (Go) | MIT | Yes | Masked when shown, stored in clear | Too large to check |
| [deja-vu](https://github.com/vshulcz/deja-vu) (Go) | MIT | Yes | Masked before storing | Too large, and changes agents' configuration |
| [ai-session-search](https://github.com/ahundt/ai-session-search) (Rust) | Apache-2.0 | Yes | Not established | Many agents, an MCP server and analytics |
| [session-knowledge](https://github.com/nameforjt-afk/session-knowledge) (Python) | MIT | **No** | Masked, with originals in a separate vault | Drops sessions whose transcript has gone |
| [memex](https://github.com/nicosuave/memex) (Rust) | MIT | **No** | Masked for its model feature | Drops sessions whose transcript has gone |
| [cc-warehouse](https://github.com/CaptainCodeAU/cc-warehouse) (Python) | PolyForm Noncommercial 1.0.0 | Yes, as originals | Not checked | Licence |
| [coding_agent_session_search](https://github.com/Dicklesworthstone/coding_agent_session_search) (Rust) | MIT with a rider barring OpenAI, Anthropic and anyone acting for them | Yes | Not checked | Licence |

## The three closest

**claude-vault** has nearly the brief's shape: a single program that copies prompts, replies and commands into
SQLite with full-text search, and stores repeats once. It is about 3,500 lines of Rust. It keeps text, not the
original transcripts, records no cost or failed calls, and no masking of credentials was found. It is the one to use
if building proves not worth it.

**agentsview** covers the most: search, cost, subagents, failed calls and summaries. It is also a background process, a
web interface and desktop apps for many agents, with 53 minor versions since February 2026. Its security policy says to
treat the archive as if it holds every secret in any indexed session. Its `prune` command deletes source transcripts.

**deja-vu** masks known credential patterns before storing text and keeps deleted sessions. Its purpose is to feed
memory back to agents, so installing it adds hooks and guidance to their configuration. Its index is a format of its
own, not SQLite, and `deja secrets --scrub` rewrites transcripts.

## Ideas worth taking

- From claude-vault: storing each file's size, modification time and offset, so that a later run reads only what is new.
- From session-knowledge: masking before text reaches the index, and a command that checks the index for leaks.

These are ideas, not code. Copying any code would mean carrying its MIT notice.
