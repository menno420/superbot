# 2026-12-31 — Commit money and its audit row together

> **Status:** `complete`
> **📊 Model:** Claude

## Context delta

- **Needed but not pointed to:** #2838 QA37/QA38 comments and Q-0293.
- **Pointed to but didn’t need:** Live Discord, database or Railway.
- **Decisions made alone:** Held draft, no release.
- **Flagged for maintainer:** Needs supervised release approval before any runtime merge.

## 📤 Run report

Money moved and its audit row now commit together. Stacked on #2975 (same service file): merge after it.

`economy_service.credit` (and so `refund`) and `debit` committed the wallet, then inserted the audit row separately; a failed insert left money moved with no record and the caller seeing a failure. Reproduced on disposable PostgreSQL with a trigger refusing the insert. Events still emit after commit; return values and `InsufficientFundsError` unchanged.

**Please check:** `credit` and `debit` were added to `OWN_GUARD` in the payout invariant rather than wrapped in the member turn, because their first statement is one locking write and a member turn could deadlock a caller already holding database locks.

**Unchanged:** an overdraft debit still records the requested amount even when the balance floored at zero.
