# 2026-12-29 — Keep chosen roles when removing template suggestions

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** A menu's future selection rule does not describe existing role holders.
- **Pointed to but didn't need:** Database title flags already round-trip through the shared draft.
- **Discovered by hand:** Adding one role removed the Discord shortcut for clearing template suggestions. The dashboard summed potentially overlapping holders for Pick one.
- **Decisions made alone:** Retain explicit re-selections. Omit a combined dashboard count where per-role numbers cannot establish it.
- **Flagged for maintainer:** Live verification belongs to the release coordinator.
- **Improvement:** Exercise a changed rule with pre-existing overlapping memberships.

## 📤 Run report

- **Did:** Tracked suggestions only in the active Discord draft and aligned the removal label with the dashboard. Kept per-role counts in the preview. **Outcome:** Both new tests failed before changes. Both targeted suites passed afterward, 133 tests. Node syntax and runtime Ruff checks passed.
- **Shipped:** Submitted for coordinated review. No deployment, schema, live setting or provider changes by this worker.
- **Run type:** manual
- **⚑ Owner decisions needed:** none
- **⚑ Owner manual steps:** none
- **⚑ Self-initiated:** none
- **↪ Next:** Verify mixed template and custom choices, then check counts after switching to Pick one. Track live results with #2838.

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session | 0 at submission |
| CI-red rounds | 0 at submission |
| Repo-rule trips | 0 |
| New ideas contributed | 0 |
| Ideas groomed | 0 |
