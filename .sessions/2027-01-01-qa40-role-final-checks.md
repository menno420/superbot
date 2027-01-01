# 2027-01-01 — Role dispatch and timer recovery

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** #2838 verification lane comment 8268483586.
- **Pointed to but didn’t need:** Historical cleanup instructions.
- **Discovered by hand:** Empty routing still permits stale menu submissions.
- **Decisions made alone:** Preserve previous tiers while time links are missing.
- **Flagged for maintainer:** Unlinked time rules need explicit review before release.
- **🛠 Friction → guard:** Simulate an exemption arriving after planning.

## 📤 Run report

#2982 stacks on #2980. Separate review caught an overbroad timer exclusion.
Test both sides of the join and the exact boundary. First CI exposed a
formatting error. Read current CI and #2838 for final results. No merge,
deployment, enrollment or activation. Keep parallel drafts separate. Refresh
game activity and staged settings before requesting release clearance.
