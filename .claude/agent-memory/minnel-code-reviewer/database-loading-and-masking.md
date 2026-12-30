---
name: database-loading-and-masking
description: Recurring ways the database half of gleanings goes wrong - wrong-typed fields, grown versus rebuilt rows, masking tails, untested branches, private words in the plan
metadata:
  type: project
---

Found in the stage 2 review (2026-12-29, range 66d1836..49f8c1c). Check that each still applies
before citing it.

- **Missing is handled, wrong type isn't.** `parse_line` catches what goes wrong inside it, but a
  value of the wrong type passes through and fails later, in `parse_transcript` or in SQLite, and
  stops the whole load. Probe with a number, list, dict, empty string, null and half a surrogate
  pair in each field taken as it is.
- **Grown versus rebuilt.** Compare a database that took several harvests with one rebuilt from the
  same archive. Cost, and which session keeps a forked record, differed. `find_new` orders by
  modification time, which moves when an old session goes on.
- **Masking tails.** A pattern can match and still leave the end of the secret behind. Probe with
  `&`, `@`, `,`, `;`, quotes and escaped JSON inside the value, and assert that no part of it is left.
  In the review of `privateKey` (2026-12-30, 5ecf853..9b8633b) a base64 value whose JSON writes `/` as
  `\/` was masked only up to its first slash. Use a value with a real key's fixed prefix. A repeat of
  backslashes in a fix needs a bound, as the name's pattern before it also takes backslashes.
  In the re-run (2026-12-30, 9b8633b..616f65e) the fix covered named values only. The same `\/` still
  cut short, or hid from the pattern, a Bearer value, a password in a URL, a Slack webhook, `whsec_`
  and a cut-short private key. When one pattern is fixed, try the same text on every other pattern.
- **What a masking change does to real data.** Run the new `mask` over the stored text, read-only, and
  print only counts: how many messages, calls and summarised conversations change.
- **Masking patterns that hang.** Fixes to a pattern can add nested repeats that match the same text
  two ways. In the re-run (2026-12-29, 2c803cc..f5c8eaa) the header lines of a cut-short private key
  took exponential time on `word: word: word:`, which hung `harvest` with its lock held. Time each
  changed pattern on short text that nearly matches, and on its own prefix repeated.
- **A fix proved on one example.** In the same re-run the URL password still leaked after an `@`,
  though the earlier finding named that character. Try every character the finding lists.
- **A speed fix that masks less.** In the third run (2026-12-29, f5c8eaa..dcb4b57) making the repeats
  possessive stopped the hang, but a cut-short key with its headers on one line was no longer masked.
  Compare old and new `mask` on the same list of secrets, not only the new one on its tests. The
  header lines were also still quadratic when each held another `-----BEGIN`: time units that
  end in the middle of a line, as well as whole lines.
- **Order still matters with three parts.** In the same run a session's title differed between grown
  and rebuilt when the last of three parts had none. Try three parts, equal end times, and a session
  known only from subagents.
- **A masking or parser fix needs a higher `SCHEMA_VERSION`**, or databases already built keep the
  old rows, secrets included.
- **Untested branches.** Removing the unknown-cost rule, the load order, the title fallback or
  the best-first ordering of results failed no test.
  In the re-run, neither did the rule for shared records with no `derived-from`, nor removing a
  leftover `.new` database.
  In the review of plurals in "us" (2026-12-29, 38e32df..8de5914), neither did replacing `sum(words.score)`
  in `search.FIND` with `min`, nor dropping the cap of 1 in `search.matches`. Revert ranking rules too.
  In the re-run of 2026-12-30, neither did taking the escaped slash out of either lookahead in
  "named value". Revert each lookahead by itself: a value with a digit and a letter early passes both.
- **Private words in the plan.** Deviations about searches of real sessions can quote them. Read
  new plan lines against "Never commit real transcript text". Don't quote them in a note either.

**Why:** the database can be rebuilt, but a secret stored in clear, or a load that fails on every
run, defeats what the README promises.

**How to apply:** run probes through `tests/support.py`'s `Sandbox` in a scratch copy, and revert
behaviours one at a time to see which a test notices. See also
[[silent-omissions-and-path-guards]].
