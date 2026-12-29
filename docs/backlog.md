# Backlog

Ordered top to bottom. The top item is what gets picked up next.
Tag each item — type: feat/fix/debt/chore, value: H/M/L, effort: H/M/L — and a
one-line "why now". Optional ID (BL-NN) only if you want plans or commits to
reference items. Next may group its items under a heading for the release they are
meant for ("### <version>"), earliest first, with the rest under "### Unscheduled";
the release ritual lists any item still under a version's heading when that version
is cut. Later is never grouped by release. When an item ships, move its user-facing
outcome to CHANGELOG.md (Unreleased), then delete the line here. Now names the
active plan's file, and reads "(none — no active plan)" when no plan is live.

## Now (this plan)
- [ ] First version: archive, database and search, summaries — plan: docs/plans/first-version.md — feat — value: H, effort: M — why now: no age limit is safe to set until the archive exists

## Next

### Unscheduled
- (none)

## Later / maybe
- [ ] Delete old sessions from the archive, only on request: list what would go and its size, delete nothing until the user confirms, and let chosen sessions be kept for longer or for good. Never part of `harvest` — feat — value: L, effort: M — why now: not yet, as nothing deletes from the archive and it takes 1.6 GB

## Parked (with reason)
- (none)
