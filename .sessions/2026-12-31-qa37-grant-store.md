# 2026-12-31 — Unwired grant storage and settlement

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** #2838 QA36 close and Q-0293.
- **Pointed to but didn’t need:** Production migrations.
- **Discovered by hand:** Settlement and recovery need the same sealed menu evidence.
- **Decisions made alone:** Extract storage without adding tables to startup.
- **Flagged for maintainer:** No activation. Keep role ownership partial.
- **🛠 Friction → guard:** Exercise delayed callbacks after replacement and moderator intervention.

## 📤 Run report

#2963 on #2962. Peer feedback led to whole-batch settlement, immutable
bounded input, sealed malformed observations and a menu-specific recovery
entry point. Generic menu and timer recovery stay closed. Only test pools
exercise the store. No startup DDL or production ownership changes. See
#2838 for checks and the separate release and rollout holds.
