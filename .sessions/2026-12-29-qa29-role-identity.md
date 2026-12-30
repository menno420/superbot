# 2026-12-29 — Distinguish same-name dashboard roles

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** Ready-made group buttons removed every name match, even for roles picked separately by ID.
- **Pointed to but didn't need:** Database and worker changes.
- **Discovered by hand:** Two identical option labels and a draft of zero roles after one group click in a Node fixture on 74e96d3d.
- **Decisions made alone:** Use full string IDs only for duplicate names in the editor. Leave the member message unchanged.
- **Flagged for maintainer:** Separate branch to preserve reviewed #2875. Keep its release hold and recheck the combined head before release.
- **Improvement:** Check the picker after one of the duplicates has been added.

## 📤 Run report

- **Did:** Preserve ambiguous choices, label staff prompts and selected controls, retain template warnings. **Outcome:** The fixture retains both roles and five Node assertion blocks pass. No authenticated dashboard or Discord access.
- **Shipped:** Candidate only. No restart. GitHub connector, no local Git checkout. Branch scans cannot establish exclusive ownership.
- **Run type:** manual
- **⚑ Owner decisions needed:** Original release clearance after game and menu recovery.
- **⚑ Owner manual steps:** Supervise live verification.
- **↪ Next:** Review against the candidate. Confirm independent role IDs in the dashboard and verify the saved result in Discord. Follow #2838 after merge.

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session | 0 |
| CI-red rounds | 0 at submission |
| Repo-rule trips | 0 |
| New ideas contributed | 0 |
| Ideas groomed | 0 |
