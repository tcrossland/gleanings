<!--
  CLAUDE.md — starter template.
  Drop in at the project root as `CLAUDE.md`, then fill the < > placeholders.

  KEEP THIS LEAN. This file loads on EVERY turn. If something applies to only part
  of the codebase, or only sometimes, it does NOT belong here:
    - conditional / path-specific rules  -> .claude/rules/
    - explanatory architecture           -> docs/architecture.md (add both pointers when it exists)
    - detailed specs and plans           -> docs/plans/
  A good ceiling is roughly one screen. If it grows past that, move things out.
-->

# gleanings

Keeps Claude Code sessions after their transcripts expire: compressed copies, a searchable SQLite
database, and summaries on request. For anyone who uses Claude Code and wants the history without
the gigabytes.

## Invariants

- Never write to `~/.claude/projects`.
- A copy counts only once it has been decompressed and compared with what was read.
- Never overwrite history: if a transcript doesn't begin with its old contents, keep both copies.
- Never drop a session because its transcript has gone.
- No network access except in `summarise`, and there only with `--yes`.
- No dependencies outside Python's standard library.
- Never commit real transcript text, project names or paths.

## Commands

- Test: `python3.15 -m unittest`
- Lint / format: `uvx ruff@0.17.8 check . && uvx ruff@0.17.8 format --check .`
- Run: `python3.15 -m gleanings <command>`

## Conventions

- British English, plain and direct, in prose, comments and user-facing strings. Dates are ISO
  `YYYY-MM-DD`.
- Code style: whatever `ruff format` produces.
- Commit style: Conventional Commits, imperative mood, one concern per commit.
- Changelog: Keep a Changelog with SemVer and ISO dates, `CHANGELOG.md` at the root.

## Active plan

The active plan is named under "Now (this plan)" in `docs/backlog.md`.

## Working agreement

These rules govern *how* we work, not what the code does. Global working rules
(worktree hygiene, verify-before-asserting) live in `~/.claude/CLAUDE.md` or
`~/.claude/rules/` and apply alongside these; neither scope automatically overrides the
other, so keep them consistent.

- **Plan before you leap.** If the approach isn't obvious — a structural refactor, or
  anything touching an invariant in `CLAUDE.md` — drop into plan mode and agree the
  approach before editing. This is cheap; use it freely, even for a one-file change.
- **Persist a plan only when it must outlive the session.** Write `docs/plans/<name>.md`
  when the work is multi-stage or won't finish before the context compacts or you stop —
  that is what the file is for. Otherwise do the thinking and skip the file.
- **One plan file, status folded in.** Each plan is a sequence of Stages worked through
  in order; status (current stage, ticked steps, deviations, decisions) lives in the
  same file. After a compaction or restart, resume from the active plan.
- **Review before merge.** Run the `minnel:code-reviewer` subagent with `/minnel:premerge`
  (`code-reviewer` and `/premerge` if you copied Appendices A and R instead of installing the
  plugin) once on the final branch diff before any merge to the main branch, not after every
  change. Re-run it only where that skill says; check any other fix against its finding
  yourself, and new work after the last re-run against the Definition of Done. There is no
  second reviewer; this is it. Keep auto-merge off while Auto-fix, a `/ship` or `/steward`
  watch, or anything else that pushes on its own can push to the pull request: a commit pushed
  after the review would merge unread. Commit the reviewer's memory notes
  (`.claude/agent-memory/`) on the branch: in a worktree, uncommitted notes are lost when the
  worktree is removed.
- **Verify, don't assume.** Run the commands in `CLAUDE.md` to confirm a change works,
  and check it against the Definition of Done, before reporting it done.

## Where to find more

- Design decisions (ADRs): `docs/design/`
- Plans (with folded status): `docs/plans/`
- Backlog: `docs/backlog.md`
- Changelog (user-facing, curated): `CHANGELOG.md` (repo root)
- Conditional rules + Definition of Done: `.claude/rules/`
- Subagents: `.claude/agents/` (`code-reviewer`, `test-writer`), or the plugin's
  `minnel:code-reviewer` and `minnel:test-writer`
- Skills (procedures and rituals): `.claude/skills/`, or the plugin's `/minnel:<name>`;
  older-format commands in `.claude/commands/`

<!--
  Maintenance: treat this file as a living spec. When a rule goes stale, delete it —
  a contradicted instruction is worse than a missing one.
-->
