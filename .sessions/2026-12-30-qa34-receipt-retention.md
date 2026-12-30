# 2026-12-30 — Keep mixed grant evidence

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** See #2838 for live boundaries.
- **Pointed to but didn’t need:** Production database credentials.
- **Discovered by hand:** Three regressions failed in PostgreSQL job 163576868092. Removing a target allowed new dispatch after a mixed result. Preserve target history and check the whole manifest.
- **Decisions made alone:** Use synthetic cases only.
- **Flagged for maintainer:** Synthetic fixture only. Production role ownership remains partial.
- **🛠 Friction → guard:** Keep isolated failure cases in CI.

## 📤 Run report

Three regressions failed in PostgreSQL job 163576868092. Removing a target allowed new dispatch after a mixed result. Preserve target history and check the whole manifest. Synthetic fixture only. Production role ownership remains partial.

Independent peer and Codex reviews clear at 031844ceba. Run final CI with the two-server restore workflow from #2931. Erasure is scoped to the exact membership. A missing manifest and all of its receipts together cannot be recovered from this fixture.
