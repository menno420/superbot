# 2026-12-30 — QA31 RPS admission

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** The checkpoint uses the lower player ID, while the unused pair registry ignored channel and guild.
- **Pointed to but didn't need:** No wager or storage format change.
- **Discovered by hand:** Two free matches collapsed to one record and the first clear removed both in an isolated simulation with production save and clear methods.
- **Decisions made alone:** One active match per participant per channel on the single worker. Reuse the registry. Combine with #2918 for one restart.
- **Flagged for maintainer:** No cross-worker exclusion or recovery of an interrupted wager launch.
- **🛠 Friction → guard:** Exercise concurrent acceptance, stale cleanup, cancellation, separate channels and rematch.

## 📤 Run report

- **Did:** Checked simultaneous matches and added regression cases. Codex clear at 0644335605 and #2918 at 54559254d6. **Outcome:** partial
- **Shipped:** Candidate only at preparation.
- **Run type:** manual
- **⚑ Owner decisions needed:** Supervised worker release after checks and preflight
- **⚑ Owner manual steps:** Restore ordinary tester sign-in
- **↪ Next:** Verify both fixes, free match and rematch. Record results in #2838. No READY.

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session | 0 |
| CI-red rounds | 1 |
| Repo-rule trips | 0 |
| New ideas contributed | 0 |
| Ideas groomed | 0 |
