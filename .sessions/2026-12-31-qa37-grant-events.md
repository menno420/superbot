# 2026-12-31 — Bind grant producers before role filtering

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** #2838 QA36 close and Q-0293.
- **Pointed to but didn’t need:** Production migrations.
- **Discovered by hand:** Already-held rewards disappear from legacy role plans.
- **Decisions made alone:** Keep every adapter disconnected pending coordinated review.
- **Flagged for maintainer:** No activation. Keep role ownership partial.
- **🛠 Friction → guard:** Exercise delayed callbacks after replacement and moderator intervention.

## 📤 Run report

#2964 on #2963. Peer review caught verify-mode capacity, lost permissions
during a receipt wait, and an unbound recovery reader. Added explicit source
recovery and rechecked the whole menu, reaction and timer at dispatch.
262 isolated checks passed with a synthetic owner configuration. See #2838
for integration results. No migration, backfill, live producer or activation.
