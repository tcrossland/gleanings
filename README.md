# gleanings

Keeps your Claude Code sessions after their transcripts expire.

Claude Code saves each session as a transcript under `~/.claude/projects`. By default it deletes a transcript after 30
days, except for sessions from the desktop app's Code tab, which it keeps at any age unless your organisation's
settings say otherwise. `gleanings` copies them all into a compressed archive, and tells you when every copy is good.
It is one Python file with no dependencies, and it never changes a transcript.

**If you use Claude Code in a terminal, run `harvest` now,** and at least once in every 30 days after that.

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

Everything under `~/.claude/projects` is copied, including subagent transcripts and saved tool output, except Claude's
`memory` folder, which doesn't expire. Symlinks aren't followed: both commands name each one they find and exit with 1.
If a transcript was rewritten and no longer begins with its old contents, the older copy is kept beside the new one,
with the date in its name. Nothing is ever deleted from the archive.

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
| `differs` | Rename the copy, for example from `abc.jsonl.zst` to `abc.jsonl.20260101.zst`, and run `harvest`. Both versions are then kept |
| `damaged copy` | Move that copy out of the archive and run `harvest`, which makes a new one. See the note below |
| `damaged copy, set aside by harvest` | A new copy has already been made. Move the damaged one out of the archive. See the note below |
| `damaged copy`, and no transcript has its name | Restore the copy from a backup of the archive |
| `symlink, not followed` | Harvest the folder it points to separately, with `--source` and another `--home`. The message stays while the link does |
| `not an ordinary file` | Nothing to copy: it is something like a named pipe, which Claude Code doesn't make |
| `unreadable` | Check the permissions of the file or folder named |

A new copy holds only what the transcript holds now. If the transcript may have been rewritten since the damaged copy
was made, restore the older copy from a backup, and keep the damaged one until you have.

## Let transcripts expire

Claude Code's [settings reference](https://code.claude.com/docs/en/settings-reference) describes both limits:

- `cleanupPeriodDays` is the general one, 30 days unless you change it.
- `desktopSessionCleanupPeriodDays` covers sessions from the desktop app's Code tab, and is off unless you set it. Those
  transcripts are deleted once they are older than both limits.

Before you set or lower a limit, run `harvest` and then `check`. Go ahead only if `check` lists nothing except sessions
in use and symlinks whose targets you have harvested separately. After that, run `harvest` more often than the shortest
limit, or sessions will be deleted before they are copied.
