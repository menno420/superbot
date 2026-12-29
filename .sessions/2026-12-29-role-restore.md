# 29 December — Recover role menus on reconnect

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** on_ready also starts scheduled work after binding menus.
- **Pointed to but didn't need:** role creation and menus on the dashboard.
- **Discovered by hand:** the once flag used to be set before the database read, preventing recovery after exceptions or cancellation.
- **Decisions made alone:** One bounded retry after one second, then allow another ready event to recover. Log incomplete restoration. Leave successful bindings alone.
- **Flagged for maintainer:** Live clicks still need verification on a deployed worker.
- **Improvement:** Exercise cancellation and a changed message ID between attempts.

## 📤 Run report

- **Did:** Prevent a temporary menu lookup failure from disabling the remaining startup steps or suppressing future reconnects. **Outcome:** 38 focused tests passed on a Windows source overlay. Ruff check and format passed on the runtime file.
- **Shipped:** Integration PR #2865 includes #2864 and its parents #2861–#2863. Independent reviews returned no major issues. The combined local run before recovery changes passed 326 tests with 12 skipped. Release and live verification tracked separately. No database or live changes.
- **Run type:** manual
- **⚑ Owner decisions needed:** none
- **⚑ Owner manual steps:** none
- **⚑ Self-initiated:** none
- **↪ Next:** Check boot logs and an existing self-role menu after an authorized restart. Do not interrupt production database access to simulate failure.

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session | 0 at submission |
| CI-red rounds | 0 at submission |
| Repo-rule trips | 0 |
| New ideas contributed | 0 |
| Ideas groomed | 0 |
