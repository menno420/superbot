# 2027-01-01 — XP import ownership

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** Imports plan from the whole schedule, live XP from crossed rows.
- **Pointed to but didn’t need:** Older grant purchase receipts.
- **Discovered by hand:** Import could strip a staff-held role above the imported level.
- **Decisions made alone:** Legacy XP planning can award a tier but cannot establish sole ownership.
- **Flagged for maintainer:** Single mode may retain multiple tiers until verified reconciliation.
- **🛠 Friction → guard:** Exercise high and low held tiers, timers and existing winners.

## 📤 Run report

Held above #2987. Four of sixteen planner-to-apply simulations lost an
unproven tier before the change. All sixteen passed afterward, alongside
47 focused checks using isolated dependency doubles. The separate independent
writer remains inactive. Only independently evidenced XP retirement can
justify removing a tier without another valid source. No conversion, grant
history reconstruction, live import, migration or release.
