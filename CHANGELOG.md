# Changelog

All notable, user-facing changes. Format: Keep a Changelog; versions follow SemVer.

## [Unreleased]

### Added

- `rm --project` deletes the sessions that `ls --project` lists, instead of some given by id.
- `rm --since` and `--until` delete the sessions that ended on those days, alone or with `--project`.

### Changed

- `rm` lists sessions by project, names the sessions that a whole project shares text with only once, and says how many sessions it deleted.
- `rm -i` shows each session's details just before it asks, and asks by project. It also takes `a` for the rest of a project and `q` to stop asking. Ctrl-C at a question deletes nothing.
- `rm` says when a session's folder is only assumed from its project's name, and where the session was last.
- `rm` says so when a session that it deleted is still listed, because the transcript of a fork names it.
- `ls` prints its last line, the number of summaries, to stderr, and "nothing found" too. So another command can read the list of sessions. `ls -l` and `ls -ll` are as before.
- `--project` takes text that starts with `/` for a whole path: that folder and those in it. So `/src/zoo` no longer finds `/src/zoo2`, and part of a path can't start with `/`.
- The database has the folder of each session's project. The next `harvest` builds it again, and until then other commands ask for that.

### Fixed

- `--project` with a path finds a project's sessions that ended in another directory, in `ls`, `search`, `summarise` and `rm`.
- A value named `privateKey`, as in some JSON key files, is masked. So is the whole of a named value that has `/` written as `\/`. The next `harvest` builds the database again to apply it.

## [0.3.0] - 2026-12-30

### Added

- `rm` deletes sessions for good, from the archive and from Claude Code's own folder. It only lists them without `--yes`, `-f` or `-i`.
- `summarise --digest` writes one account of a period from its summaries: what may still be open, and what was done in each project.
- `summarise --model` also takes `claude-opus-4-8`.
- `ls` and `show` give the size of each session's transcript.
- `ls --json` and `search --json` print an array for scripts, with an object for each session.

## [0.2.0] - 2026-12-29

### Added

- `status`, or `gleanings` alone, says when the last harvest was, what isn't archived, and how many sessions have a summary.
- `search` and `summarise` take `--until`, as `ls` does.
- `--since` and `--until` also take `today`, `yesterday`, `7d` or `2w`.
- In a terminal, names and headings are in bold, and the words that `search` matched in red. `NO_COLOR=1` turns it off.

### Changed

- `gleanings ls` is another name for `list`. Both now print one line for each session, as `list --short` did.
- `ls -l` prints summaries by project, as `list` did, and `ls -ll` replaces `list --full`. `--short` and `--full` are gone.
- `search`, `summarise` and `show` print the day a session ended, as `ls` does, not the day it started.

## [0.1.0] - 2026-12-29

### Added

- `gleanings` can be installed with uv, as a command that runs from any folder.
- `harvest` copies Claude Code transcripts into a compressed archive, and `check` compares every copy with its original.
- `harvest` loads prompts, replies and commands into a SQLite database, `gleanings.db`, with credentials masked.
- `search` finds sessions by the words in them, with `--project` and `--since`.
- `search status` also finds `statuses`, and `search focused` finds `focus`. The same goes for a few more such words.
- `summarise` has a Claude model summarise sessions. It shows the estimated cost, and sends nothing without `--yes`.
- `summarise --again` replaces the summaries of the sessions given, with another model if you choose one.
- `summarise` lists sessions over 500,000 characters, and what Claude Sonnet 5.6 would cost for them.
- `list` prints saved summaries by project, with `--project`, `--since`, `--until` and `--full`.
- `list --short` prints one line for each session, including those without a summary.
- `show` prints one session's details, summary and conversation, and the command that resumes it.
- `show` and `summarise` accept the first few characters of a session's id.
- Each new summary has a headline, which `list`, `search` and `summarise` show above the session's title.
- `gleanings` is licensed under the Apache License 2.0.

[0.3.0]: https://github.com/tcrossland/gleanings/releases/tag/v0.3.0
[0.2.0]: https://github.com/tcrossland/gleanings/releases/tag/v0.2.0
[0.1.0]: https://github.com/tcrossland/gleanings/releases/tag/v0.1.0
