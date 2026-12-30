# 2026-12-29 — Distinguish voice chat destinations for role menus

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** Voice and stage channels can also host text messages.
- **Pointed to but didn't need:** Role assignment and count updates remain unchanged.
- **Discovered by hand:** The dashboard prefixed every destination with #, including voice chat.
- **Decisions made alone:** Label voice and stage chat explicitly. Keep ordinary text channel labels unchanged.
- **Flagged for maintainer:** Live verification belongs to the release coordinator.
- **Improvement:** Use similar text and voice names in future acceptance checks.

## 📤 Run report

- **Did:** Added optional chat type information to the dashboard. Clarified the destination in the selector, the confirmation and the saved list. Explained Show Chat and kept permission checks. **Outcome:** The two new tests failed before changes. Control API and dashboard role menu suites passed afterward, 169 tests. Node syntax and runtime Ruff checks passed.
- **Shipped:** Submitted for coordinated review. No deployment, schema, live setting or provider changes by this worker.
- **Run type:** manual
- **⚑ Owner decisions needed:** none
- **⚑ Owner manual steps:** none
- **⚑ Self-initiated:** none
- **↪ Next:** Check same-name destinations and saved menu labels in the authenticated dashboard after both services deploy. Track results with #2838.

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session | 0 at submission |
| CI-red rounds | 0 at submission |
| Repo-rule trips | 0 |
| New ideas contributed | 0 |
| Ideas groomed | 0 |
