# gleanings

Keeps your Claude Code sessions after their transcripts expire.

Claude Code saves each session as a transcript under `~/.claude/projects`. By default it deletes a transcript after 30
days, except for sessions from the desktop app's Code tab, which it keeps at any age unless your organisation's
settings say otherwise. `gleanings` copies them all into a compressed archive, tells you when every copy is good, and
puts their text in a database that you can search. On request, a Claude model summarises a session. It needs nothing but
Python's standard library (and Claude Code, for summaries and for `rm`). It never changes a transcript, and only `rm`
deletes one.

**If you use Claude Code in a terminal, run `harvest` now,** and at least once in every 30 days after that.

## Use

It needs macOS or Linux and Python 3.15 or later. It is used on macOS. On Linux, only its tests are run, on Ubuntu.
With [uv](https://docs.astral.sh/uv/), install the `gleanings` command from this folder:

```bash
uv tool install "git+file://$PWD@main"
```

It then runs from any folder. It is built from what is committed on `main`, so unfinished work in this folder never runs
on your archive. When `main` has changed, `uv tool upgrade gleanings` brings the command up to date. To run what is in
the folder as it stands, without installing it, use `python3.15 -m gleanings` here in place of `gleanings`.

```bash
gleanings harvest
```

copies new and changed transcripts to `~/.local/share/gleanings/archive`. Run it again at any time: it skips files
that haven't changed.

```bash
gleanings check
```

compares every transcript with its copy, byte by byte, and lists any that aren't safely archived. It exits with 0 only
when there are none. A session in use is listed as "grown since harvest".

```bash
gleanings status
```

says how things stand, and so does `gleanings` alone:

```text
Last harvest: 2026-01-14 09:30 UTC, 3 days ago
Not archived: 12 new files and 2 changed files, the oldest from 2026-01-12. Run `gleanings harvest`.
Summaries: 40 of 42 sessions have one, and 1 is out of date.
```

It changes nothing, and is quicker than `check` because it compares only sizes and times. So it can say that `harvest`
is due, but not that every copy is good. Sessions where nothing was said aren't counted. It exits with 1 if there was
something that it couldn't read, and 0 otherwise.

`--source` and `--home` change where transcripts are read from and where the archive goes. If you use them, give the
same ones to `check`, `status`, `summarise`, `show` and `rm`, and the same `--home` to `search` and `ls`.

## What is kept

Everything under `~/.claude/projects` is copied, including subagent transcripts and saved tool output, except Claude's
`memory` folder, which doesn't expire. Symlinks aren't followed: `harvest` and `check` name each
one they find and exit with 1.
If a transcript was rewritten and no longer begins with its old contents, the older copy is kept beside the new one,
with the date in its name. Only [`rm`](#delete-a-session) deletes anything from the archive.

**The archive is private.** Transcripts hold whatever Claude read or ran, passwords and keys included, and the archive
holds exact copies. Only your user account can read it, but it isn't encrypted.

## Search

```bash
gleanings search walrus census --project zoo --since 2026-01-01
```

This lists up to ten sessions, best match first, with the day each ended, its title, directory, a matching extract and
its id. A session whose summary has a headline (see below) is listed by that, with its title underneath, and marked if
the session has gone on since. With `--json` it prints them [for scripts](#output-for-scripts).

The search looks for any of the words, in most forms (`delete` also finds `deleted`), and rarer words count for more. A
whole question works too. It can only find words that were used, so if a search fails, try another name for the thing.

`search`, `summarise` and `ls` all take these options:

- `--project` takes part of a project's path, or a whole one that starts with `/`. A whole path, such as `"$PWD"`, means
  that folder and those in it, so `/src/zoo` leaves out `/src/zoo2`. It finds the sessions of the projects there, even
  those that ended in another directory, and any other session that ended there. A symlink stands for the folder it
  leads to.
- `--since` and `--until` take the first and last day to include. A session belongs to the day it ended, which is the
  date that every command prints for it.

A day can be a date such as `2026-01-31`, `today`, `yesterday`, or a number of days or weeks ago: `7d` or `2w`. Days are
in UTC, so a session late in the evening can show the day before or after, and `today` can be yesterday or tomorrow
where you are.

In a terminal, the words that matched are in red. Names and headings are in bold, here and in `summarise`, `ls -l` and
`show`. Output that goes to a file or another program is plain. For plain output in a terminal too, set `NO_COLOR=1`.

## Summarise

```bash
gleanings summarise --project zoo --since 2026-01-01
```

says how many sessions match and roughly what summarising them would cost, and sends nothing. Add `--yes` to go ahead.
You can give session ids, as `search` prints them, instead of `--project`, `--since` and `--until` or with them. The
first few characters of an id, four or more, are enough here and for `show` if they fit only one session.

**This sends text to Anthropic.** It is the only command that uses the network. It runs `claude`, so you need Claude Code
installed and signed in, and the cost goes wherever your use of Claude Code does. What it sends is the session's prompts
and replies as they are in the database, with known kinds of credential masked. Some will be missed. Commands, tool
output and subagents' text aren't sent.

A summary gives the goal, the outcome, the decisions made, what was left undone, and a headline of a few words to tell
the session apart from others. It is written by a model, so check anything that matters against the session. Summaries
written before headlines were added have none, and still work.

The list of what was left undone is the least reliable part. In a trial on ten sessions on 2026-12-29, about a quarter of
the items listed by Claude Haiku 5.5, the default, weren't open. Claude Sonnet 5.6 made no such mistake, but listed
nothing for three sessions that did have something open. Choose it with `--model claude-sonnet-5-6`. At the prices of
that date it costs 20 times as much, or 4 times when the text sent for a session is over 100,000 tokens. Run `summarise`
without `--yes` to see the estimate for either model.

Haiku can also leave large pieces of work out of a very long session. On 2026-12-29 Sonnet's summaries of the seven
longest sessions tried, all over 500,000 characters, were each better than Haiku's. Without `--yes`, `summarise` lists
any that long that it would send to Haiku, with what Sonnet would cost for them.

Each summary is kept as a small `.summary.json` file beside the session's copy in the archive, and `search` looks through
them too. A session that already has one is skipped, unless it has changed since. To have one written again, give the
session's id and `--again`, with another `--model` if you like:

```bash
gleanings summarise 11111111-1111-1111-1111-111111111111 --again --model claude-sonnet-5-6
```

This too only gives the cost until you add `--yes`. The new summary replaces the old one, which is kept if the new one
fails. A model may refuse a session, for example one about security research, and the request may still be charged.
Nothing is tried a second time unless you run the command again.

### Digest

```bash
gleanings summarise --digest --since 7d
```

gives the cost of one account of all the week's sessions. With `--yes` it writes and prints it: first a list of up to 25
things that may still be open, in any project, and then what was done in each project, in a line or two. What could be
lost or exposed comes first in the list. It takes `--project`, `--since` and `--until`, and saves nothing, so send the
output to a file if you want to keep it.

It is written from the summaries that the sessions already have. What it sends to Anthropic is those, with the
sessions' names, dates and project folders, and no transcript. Sessions that ran in a temporary folder, such as `/tmp`,
are left out unless you name one with `--project`.

It can only be as good as the summaries, so check anything that matters. It can also leave out something important, as
the model is asked for no more than 25 things and chooses them. Something finished after the last session's summary was
written, or outside Claude Code, still looks open. So does something finished in a session that the options leave out.
Each item gives the ids of the sessions it came from, to look up with `show`, and says if a summary is out of date. The
end says how many sessions have no summary, when the last harvest was, and what it hasn't copied. To fill the gaps
first, run `harvest`, then `summarise` with the same options.

One request covers everything, so if the model refuses, there is no digest, and the request may still be charged. Claude
Opus 4.8 writes it unless you choose another `--model`. In a trial on 2026-12-30, Claude Opus 5.6 refused a week of
summaries, some of them about security research, and Opus 4.8 didn't.

## List sessions

```bash
gleanings ls --since 7d
```

prints one line for each session that ended today or in the seven days before, across projects, in the order in which
they ended:

```text
2026-01-14  11111111  2.3 MB  zoo     Count the walruses and record the number
2026-01-15  22222222  640 kB  garden  (no summary) prune-the-roses

1 summary. 1 matching session has none.
```

Each line has the day the session ended, the start of its id, the size of its transcript, the last part of its project's
folder, and its summary's headline. Without a headline, it has the session's title in Claude Code. Sessions without a
summary are marked, and so is any summary that is out of date. The short id is enough for `show`. In a terminal, long
lines are cut to fit. The last line, with the number of summaries, goes to stderr, so a pipe gets only the sessions.

The size is that of the original transcript when it was last harvested, not of the compressed copy. Subagents and saved
tool output aren't counted. A `?`, or `unknown` in the longer formats and `show`, means that the archive has no
readable copy of the session's own transcript.

`gleanings ls -l` prints the summaries instead, grouped by project, oldest first. It only counts the sessions that have
none. Each entry gives the transcript's size, the goal, the outcome, and how many decisions and unfinished things there
are. The session's title in Claude Code is given too, if it differs from the headline:

```text
~/src/zoo: 1 summary, 2026-01-14

2026-01-14  Count the walruses and record the number
    Title: walrus-census
    11111111-1111-1111-1111-111111111111
    Size: 2.3 MB
    Goal: Find out how many walruses there are, and keep a record.
    Outcome: There are forty, now recorded in census.csv.
    Decisions: 2, left undone: 1

1 summary. 1 matching session has none.
```

`gleanings ls -ll` lists the decisions and what was left undone as well.

`--project`, `--since` and `--until` work as they do in `search`, and without them every session is listed. Sessions run
in a Git worktree under `.claude/worktrees` are listed with the project it belongs to. `gleanings list` is another name
for `gleanings ls`. Neither sends anything.

### Output for scripts

`ls` and `search` take `--json`, and then print one JSON array with an object for each session. For example, with
[jq](https://jqlang.org), this gives the ids of the week's sessions that are still to be summarised:

```bash
gleanings ls --since 7d --json | jq -r '.[] | select(.no_summary == "missing") | .id'
```

Each object has these fields. Any that isn't known, or that the session doesn't have, is `null`:

| Field | What it holds |
|---|---|
| `id` | the whole id |
| `project` | the project's folder, or Claude Code's name for it, such as `-Users-me-src-zoo`, if the folder can't be told |
| `directory` | the directory that the session was last in |
| `title` | its title in Claude Code |
| `headline` | its summary's headline |
| `started`, `ended` | when, in UTC, such as `2026-01-14T09:30:00.000Z` |
| `size` | the size of its transcript, in bytes |
| `out_of_date` | `true` if the session has gone on since its summary, `false` if not, and `null` if it has no summary, or none that can be read |
| `summary` | in `ls` only: an object with `created`, `model`, `goal`, `outcome`, `decisions` and `undone`, the last two as arrays |
| `no_summary` | in `ls` only: why `summary` is `null`. `missing` if none has been written, `empty` if nothing was said in the session, and `unreadable` if it has one that can't be read, or could have in a folder that can't be |
| `extract` | in `search` only: the matching extract, on one line |

The order is the same as without `--json`. Texts are whole, with known kinds of credential masked and control characters
kept. Only the extract is cut. `ls` reads summaries from their files, and `search` from the database, as of the last
harvest.

Problems still go to stderr, and so does the number of summaries for sessions that aren't in the database. The exit code
is the same, though in a pipe the shell gives that of the last command. If nothing is found, the array is empty and the
exit code is 1. `ls --json` can't be used with `-l`, as it already gives everything.

## Show a session

```bash
gleanings show 11111111-1111-1111-1111-111111111111
```

prints one session, given its id or the first few characters of it: where and when it ran, the size of its transcript,
what it cost, its summary if it has one, and what was said. Known kinds of credential are masked. Commands, tool output
and subagents' text are left out. Times are in UTC. A session can be long, so you may want to add `| less`.

It ends with the command that resumes the session in Claude Code. If the transcript has gone, that command first restores
it from the archive to your home folder, which needs the `zstd` command.

A session that was forked or resumed from another may hold only what came after. `show` names those it was made from.

## Delete a session

```bash
gleanings rm 11111111
```

lists what would be deleted of a session, given its id or the first few characters of it, and deletes nothing. You can
give several ids. To go ahead, add one of these:

| Option | What it does |
| --- | --- |
| `-i`, `--interactive` | Asks about each session, by project |
| `-f`, `--yes` | Deletes them all without asking |

With `-i`, each session's details come just before its question, and a project's sessions are listed before the first of
them. These are the answers, in capitals or not:

| Answer | What it does |
| --- | --- |
| `y`, `yes` | Deletes the session |
| `a`, `all` | Deletes it, and the rest of its project without asking. Not offered for a session that isn't in the database |
| `q`, `quit` | Keeps it and all that follow. What you said yes to before still goes |
| anything else, or just Enter | Keeps it |

Nothing is deleted until the questions end. Ctrl-C at a question deletes nothing at all, whatever you answered before. But
the end of the input, such as Ctrl-D, counts as `q`. A single session is deleted only by `y` or `yes`.

To choose a project's sessions, give `--project` instead of ids:

```bash
gleanings rm -i --project zoo
```

This takes the sessions that `gleanings ls --project zoo` lists. As there, the text can be **any part of the path**, so
`zoo` also fits `~/src/zoo2`, and a session elsewhere that was last in a directory named `zoo`. Read the list before you
use `--yes`. For the folder you are in and those in it, give `--project "$PWD"`. A `.` doesn't stand for that, as the text
needs a letter or a digit.

Claude Code has one name for folders such as `/src/foo-bar` and `/src/foo/bar`. If a session's transcript never mentions
its project's folder, it is taken to be in the only one known with that name, which can be the wrong one. `rm` then
says `folder assumed`, and where the session was last, so look for that in the list before you use `--yes`.

`rm` names any other session that has files in a folder that fits, leaves it out, and exits with 1. There are two kinds:

- Those that `ls` doesn't list for that text, such as a session that went on in another project, which `ls` lists it with.
- Those that aren't in the database. Run `harvest` first. Any that are still named may be only leftovers, such as saved
  tool output. But they may have a transcript that `harvest` couldn't read, or whose messages it put under another
  session, so look at their files first.

To delete those as well, give their ids.

If a session's transcript never mentions its project's folder, or the session isn't in the database, `rm` goes by Claude
Code's name for the project, which has `-` for `/`. So it can name such a session of `/src/zoo-2` for `/src/zoo`. If the
text has no letter from A to Z and no digit, as with `é`, no name fits it.

To choose sessions by the day they ended, give `--since`, `--until` or both, alone or with `--project`:

```bash
gleanings rm -i --until 4w
```

The days work as they do in `ls`, and are in UTC. `rm` prints those it used, as `4w` stands for another day tomorrow. A
range can take in most of your sessions, so read the list before you use `--yes`. Sessions that aren't in the database
are left out, as the day they ended isn't known. Without `--project`, `rm` only says how many there are.

Run `harvest` before you use either. `rm` leaves out a session that has gone on since the last one, if it may have ended
after `--until`, or late enough for `--since`. It names those, and exits with 1. If one is still named after a `harvest`,
that couldn't load it, and says why. If one goes on while `-i` asks, and may have ended after `--until`, nothing is
deleted.

The day is that of the last message `harvest` understood. If it says that something is archived, but not in the database,
a session may have ended later than `ls` and `rm` say.

To choose in any other way, pass on ids. If they come from `xargs`, `-i` needs its `-o`, or there is nobody to ask.

**There is no undo.** `rm` deletes a session's transcript, subagents and saved tool output from `~/.claude/projects`, and
the copies of files that it edited from `~/.claude/file-history`. It deletes the archive's copies and the summary too,
and then builds the database again, which takes a while with a large archive.

**If you ran the session in the desktop app, delete it there first.** That removes the app's own record of it, but can
leave the transcript, which `rm` then deletes.

Nothing is deleted if any of the sessions is in use, or if `rm` can't tell, as it needs the `claude` command for that. The
desktop app keeps a session running for a while after its last turn. If you use `CLAUDE_CONFIG_DIR`, it has to name the
folder that the sessions are in. Nothing is deleted while `summarise` is running, either, or if the archive isn't where it
should be, such as on a disk that isn't connected.

Some traces stay:

- Plans, in `~/.claude/plans`. `rm` lists those named after the session, for you to delete.
- Prompts typed in a terminal, in `~/.claude/history.jsonl`.
- Anything else that Claude Code keeps outside `projects` and `file-history`, such as debug logs, task lists and pasted
  text. Its documentation has [the whole list](https://code.claude.com/docs/en/claude-directory#application-data).
- Whatever Anthropic keeps on its servers.
- Text that is also in another session. One that was forked or resumed from this one repeats what came before, and
  `search` may still find that. `rm` names the sessions it knows of, and says afterwards if the database still has
  messages of the one you deleted, or still lists it, with its title. To be rid of those, delete the other sessions too.

If `rm` is cut off, or says that not everything was deleted, run it again. With `--project`, `--since` or `--until`, run
`harvest` first, as the database may have gone. If `rm` then finds no files of the session, run `harvest`, which builds
the database again.

## Query the database

`harvest` also loads prompts, replies, shell commands and the paths of files that tools used into
`~/.local/share/gleanings/gleanings.db`. Tool output, thinking and images stay in the archive only. The tables are
described at the top of [database.py](gleanings/database.py), and any SQLite client can read them. This finds ten passages that
hold both words:

```bash
sqlite3 -readonly ~/.local/share/gleanings/gleanings.db "SELECT p.time, p.session, substr(p.text, 1, 200) FROM passages_index JOIN passages p ON p.id = passages_index.rowid WHERE passages_index MATCH 'sqlite index' ORDER BY rank LIMIT 10"
```

Known kinds of credential are replaced with `[masked]` in the database. Some will be missed, so the database is as
private as the archive. The database is made from the archive, so you can delete it and the next `harvest` builds it
again.

## Restore a transcript

Each copy is an ordinary [Zstandard](https://facebook.github.io/zstd/) file. With the `zstd` command installed:

```bash
zstd -d --long=27 <copy>.jsonl.zst -o <session>.jsonl
```

`claude --resume` accepts the full path of a restored file. `gleanings show` prints both commands for a session whose
transcript has gone.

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

## If `harvest` reports something about the database

None of these affects the copies in the archive.

- `archived, but not in the database` names something in a transcript that `gleanings` doesn't recognise, usually
  because Claude Code's format has changed. The rest of that transcript is loaded.
- `summary not loaded` names a summary's file that is damaged. Delete it, and run `summarise` for that session again.
- `summaries not loaded` names a folder in the archive that can't be read. Check its permissions, and run `harvest` again.
- `the database wasn't updated` gives the reason. If the file is damaged, delete `gleanings.db` and run `harvest` again.

## Let transcripts expire

Claude Code's [settings reference](https://code.claude.com/docs/en/settings-reference) describes both limits:

- `cleanupPeriodDays` is the general one, 30 days unless you change it.
- `desktopSessionCleanupPeriodDays` covers sessions from the desktop app's Code tab, and is off unless you set it. Those
  transcripts are deleted once they are older than both limits.

Before you set or lower a limit, run `harvest` and then `check`. Go ahead only if `check` lists nothing except sessions
in use and symlinks whose targets you have harvested separately. After that, run `harvest` more often than the shortest
limit, or sessions will be deleted before they are copied.

## Licence

Apache License 2.0: see [LICENSE](LICENSE) and [NOTICE](NOTICE).
