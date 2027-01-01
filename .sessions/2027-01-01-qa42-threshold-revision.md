# 2027-01-01 — Legacy threshold revision check

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** #2986 assumes equal settings mean the same record.
- **Pointed to but didn’t need:** Unrelated configuration migrations.
- **Discovered by hand:** A new tuple can have all the same visible values.
- **Decisions made alone:** Use a short-lived PostgreSQL version for in-memory previews only.
- **Flagged for maintainer:** Never recover a pending confirmation after restore or restart.
- **🛠 Friction → guard:** Exercise delete/recreate, identical edits and denial before commit.

## 📤 Run report

Held above #2986. PostgreSQL tableoid, xmin and ctid together identify
the reviewed tuple during a short preview. This is intentionally conservative.
A maintenance rewrite can require fresh review. Transaction IDs can wrap
and physical addresses can be reused. Do not retain tokens for delayed
jobs or historical receipts. Long-lived repair drafts would need a stable,
non-reused generation tracked by every writer and a reviewed migration.
No schema change, new grants, conversion, enrollment or deployment.

The caller supplies a read-only live authority check with no pool dependencies.
On denial, cancellation or timeout, roll back the tentative update. Do not
reuse an old snapshot for a new target. Audit and invalidate caches after commit.
Discord and PostgreSQL cannot commit atomically, so a change after the final
check remains possible. Ruff and compilation passed locally. Check CI for
disposable PostgreSQL results and independent review before integration.
