# 2026-12-31 — Check completion ticks against source

> **Status:** `complete`
> **📊 Model:** Claude

## Context delta

- **Needed but not pointed to:** #2838 QA37/QA38 comments and Q-0293.
- **Pointed to but didn’t need:** Live Discord, database or Railway.
- **Decisions made alone:** Held draft, no release.
- **Flagged for maintainer:** Needs supervised release approval before any runtime merge.

## 📤 Run report

Docs only. Checked selected ticks in the feature-completion certificates against source (not all 41 units; games and setup only lightly). No rating raised; `units/role.md` untouched. Stays 41 assessed, 0 certified.

- **Ticket:** unticked two items. A hand-deleted ticket channel leaves the row `open` and the member at the cap; two concurrent claims both report success. Reproduced on disposable PostgreSQL with fake actors. Code fixes are a separate change.
- **Moderation:** documented that `!warn` needs Manage Roles while the panel form needs Timeout Members. **Owner decision wanted**; recommendation: Timeout Members on both.
- **Economy, logging, help:** corrected items listed as missing that already ship.
- Added shared tests for single moderator permissions, a deleted ticket channel, two staff on one ticket, and open controls across restart.

`check_docs --strict`, ledger parity and scoreboard checks passed; 483 related tests passed.
