# 2026-12-31 — Grant writer and expiry evidence

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** #2838 QA35 close and Q-0293.
- **Pointed to but didn’t need:** Production migrations.
- **Discovered by hand:** The rehearsal accepts a caller's sweep cutoff separately from the active timer.
- **Decisions made alone:** Test authenticated enrollment, clock and original deadline independently.
- **Flagged for maintainer:** No activation. Keep role ownership partial.
- **🛠 Friction → guard:** Exercise delayed callbacks after replacement and moderator intervention.

## 📤 Run report

#2959. Independent review caught the impossible role ID damage case.
The first PostgreSQL run rejected exactly those two updates at the immutable
identity trigger. Use the existing rejection test and check flag damage
separately. All 59 producer scenarios passed in memory. The final Actions
run owns the PostgreSQL, publication, staff delivery, quiz and free RPS
results. No live acceptance or change to Work and chat XP semantics.
