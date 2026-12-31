# 2026-12-31 — Verify membership on role menu selections

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** #2838 tracks the live acceptance boundaries.
- **Pointed to but didn’t need:** Database migration tooling.
- **Discovered by hand:** Two absent timestamps pass an equality test. Fetching the current membership cannot prove who made an earlier undated selection.
- **Decisions made alone:** Refuse missing and timezone-naive join times at the shared button and dropdown boundary. Retain the existing partial-cache behavior for verified members.
- **Flagged for maintainer:** A join time cannot establish the source of a role. The overlapping menu defect remains open.
- **🛠 Friction → guard:** Exercise both directions of both controls with both forms of unreliable evidence. Verify that no role, timer or pickup changes.

## 📤 Run report

- **Did:** Challenged [the original decision](https://github.com/menno420/superbot/actions/runs/52984624852/job/164051936534) against eight selection cases. **Outcome:** implementation complete, release held.
- **Shipped:** Draft #2954 on #2947. No live change or ownership conversion.
- **Run type:** `manual`
- **⚑ Owner decisions needed:** none
- **⚑ Owner manual steps:** none
- **⚑ Self-initiated:** none
- **↪ Next:** Check final CI and independent review, then verify both controls with authorized disposable roles. Preserve the eight parent candidates only once.
