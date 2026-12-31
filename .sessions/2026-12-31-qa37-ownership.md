# 2026-12-31 — Coordinated grants and Work XP

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** #2838 QA36 close and Q-0293.
- **Pointed to but didn’t need:** Production migrations.
- **Discovered by hand:** Work and chat awards currently share the message update.
- **Decisions made alone:** Test producer intake and settlement through one coordinator.
- **Flagged for maintainer:** No activation. Keep role ownership partial.
- **🛠 Friction → guard:** Exercise delayed callbacks after replacement and moderator intervention.

## 📤 Run report

#2961 includes #2960. Separate peers checked the producer replay boundary,
delayed promotions and the Work/chat award path. Fixed stale mock witnesses
and blocked cleanup when a retained tier becomes temporary. Check Actions
and review receipts before merge. No production ownership storage or
conversion. Keep both drafts held pending a fresh release decision.

Follow-up peer checks covered malformed siblings, a renewed timer, permission
loss during the pending check and full-batch proof. Rehearsal only. No live
writer uses these adapters. See #2838 for final results.
