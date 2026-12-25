# 2026-12-25 - Private panels and activity

> **Status:** `complete`

- Model: OpenAI GPT-6
- Previous-session review: #2622 verified ticket privacy but owner prefix checks revealed that moderation policies were rendered in the shared channel. Earlier usage records measured entries and callbacks without the resulting transactions.
- 💡 Session idea: reconcile completed quiz matches, awards and scheduled runs against their owning records over one complete UTC day.

## Changes and checks

Use a generic caller-bound launcher for privileged prefix panels and private replies when navigating from shared surfaces. Recheck access before opening. Historical posts are unchanged. Test a revoked permission, a different caller, failed builders and return paths.

Count named scheduled runs and committed game and economy outcomes through the existing writer. Keep actions and AI tasks separate from effects. No schema, entitlement or balance changes. Tested denied access, transaction rollback, expired escrow, reminder delivery, match replay, report options and totals. See PR #2623 for integrated results and release status. Reverting the patch leaves the existing event schema usable.

## Context delta

- Needed but not pointed to — shared navigation can rebuild administrative hubs on public messages.
- Pointed to but unused — no need for another event listener or a schema change.
- Discovered by hand — a settled loss consumes escrow even when no payout occurs.
- Improved — the usage guide distinguishes runs, saved matches, awards and transactions.
