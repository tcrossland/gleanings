# gleanings

Keeps your Claude Code sessions after their transcripts expire.

Claude Code saves each session as a transcript under `~/.claude/projects`. They grow quickly, and Claude Code can be set
to delete old ones. `gleanings` copies them into a compressed archive first, and tells you when every copy is good. It is
one Python file with no dependencies, and it never changes a transcript.

Search and summaries are planned: see [the brief](docs/brief.md).

## Use

It needs macOS or Linux and Python 3.15 or later. It has been run on macOS only. From this folder:

```bash
python3.15 gleanings.py harvest
```

copies new and changed transcripts to `~/.local/share/gleanings/archive`. Run it again at any time: it skips files
that haven't changed.

```bash
python3.15 gleanings.py check
```

compares every transcript with its copy, byte by byte, and lists any that aren't safely archived. It exits with 0 only
when there are none. A session in use is listed as "grown since harvest".

`--source` and `--home` change where transcripts are read from and where the archive goes.

## What is kept

Everything in each project's folder is copied, including subagent transcripts and saved tool output, except Claude's
`memory` folder, which doesn't expire. If a transcript was rewritten and no longer begins with its old contents, the
older copy is kept beside the new one, with the date in its name. Nothing is ever deleted from the archive.

**The archive is private.** Transcripts hold whatever Claude read or ran, passwords and keys included, and the archive
holds exact copies. Only your user account can read it, but it isn't encrypted.

## Restore a transcript

Each copy is an ordinary [Zstandard](https://facebook.github.io/zstd/) file. With the `zstd` command installed:

```bash
zstd -d --long=27 <copy>.jsonl.zst -o <session>.jsonl
```

`claude --resume` accepts the full path of a restored file.

## If `check` reports a problem

| Message | What to do |
| --- | --- |
| `no copy`, `grown since harvest` | Run `harvest` again |
| `differs`, `damaged copy` | Run `harvest` again. If the message stays, move that copy out of the archive and harvest once more |
| `damaged copy`, and the original has gone | Restore the copy from a backup of the archive |
| `unreadable` | Check the permissions of the file or folder named |

## Let transcripts expire

Only once `check` passes, set an age limit in Claude Code's own settings. Its
[settings reference](https://code.claude.com/docs/en/settings-reference) describes `cleanupPeriodDays`, and
`desktopSessionCleanupPeriodDays` for sessions from the desktop app. Run `harvest` more often than the limit you set, or
sessions will be deleted before they are copied.
