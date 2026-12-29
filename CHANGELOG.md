# Changelog

All notable, user-facing changes. Format: Keep a Changelog; versions follow SemVer.

## [Unreleased]

### Added

- `harvest` copies Claude Code transcripts into a compressed archive, and `check` compares every copy with its original.
- `harvest` loads prompts, replies and commands into a SQLite database, `gleanings.db`, with credentials masked.
- `search` finds sessions by the words in them, with `--project` and `--since`.
