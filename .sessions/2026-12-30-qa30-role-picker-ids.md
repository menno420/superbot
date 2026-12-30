# 30 December — Distinguish same-name role choices

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** Reaction Roles binds each emote through the shared single-role selector.
- **Pointed to but didn't need:** No change to binding storage, permissions or pagination.
- **Discovered by hand:** The live report described indistinguishable choices. The selector kept the ID only in the submitted value.
- **Decisions made alone:** Show the full ID below matching role names across pages, ignoring case and surrounding whitespace. Count only eligible options.
- **Flagged for maintainer:** Other callers of this single-role selector share the display fix. Multi-role selection is separate.
- **🛠 Friction → guard:** Exercise equal maximum-length labels on separate pages, a filtered namesake and exact callback dispatch.

## 📤 Run report

- **Did:** Prepared an isolated correction. **Outcome:** partial
- **Shipped:** No PR, deployment or Discord writes. GitHub connector review only. Branch scans do not prove exclusive access.
- **Run type:** manual
- **⚑ Owner decisions needed:** None
- **⚑ Owner manual steps:** None
- **↪ Next:** Coordinator reviews, runs integrated checks and verifies the By ID path in a supervised session. First integration run held by the telemetry guard. Added the missing row after independent review.

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session | 0 |
| CI-red rounds | 1 |
| Repo-rule trips | 1 |
| New ideas contributed | 0 |
| Ideas groomed | 0 |
