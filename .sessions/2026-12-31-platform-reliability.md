# 2026-12-31 — Counting, deleted ticket channels and repeat greeting

> **Status:** `complete`
> **📊 Model:** Claude

## Context delta

- **Needed but not pointed to:** #2838 QA37/QA38 comments and Q-0293.
- **Pointed to but didn’t need:** Live Discord, database or Railway.
- **Decisions made alone:** Held draft, no release.
- **Flagged for maintainer:** Needs supervised release approval before any runtime merge.

## 📤 Run report

## What this changes
- Counting state now loads per guild, and a guild whose boot read failed is never saved over with empty state.
- A ticket whose channel was deleted is closed, so the member can open a new one.
- The greeting and uptime start happen once per process, not on every gateway reconnect.

## Verification
- After the final rebase, on disposable PostgreSQL 16: the changed counting, admin and ticket tests plus `tests/unit/invariants`: 665 passed.
- Before the rebase (the branch then also had a starboard commit): ruff, mypy, strict architecture check passed; full suite 21268 passed, 3 failed, 27 skipped. The 3 are `test_interrupted_combat_rewards_and_replayed_final_vote`, which also fail on `main` against a re-used database (leftover `game_xp` rows push a test user over the daily soft cap). They pass on a fresh database.
- The new counting and ticket tests were not run against the old code.

## Notes
- A duplicate starboard fix was dropped from this branch; #2977 carries it.
- Touches `services/ticket_mutation.py`, as #2977 does. Check the merge of the two.
- Not fixed: `event_signup_cog` / `proof_channel_cog` mark themselves reconciled before the boot read succeeds (inferred from code, not reproduced); a ticket closed this way has no transcript.

**Hold:** merging deploys. Not merged, not deployed, not live tested.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01QRypXUvys1QmqfSYN4bGAX
