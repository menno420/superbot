# 30 December — Disposable grant receipt verification

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** A connection pool can reset the search path on release. Set the test schema on every acquisition.
- **Pointed to but didn't need:** No production database, schema migration number, user data or Discord account.
- **Discovered by hand:** The migration runner applies numbered scripts at startup. Held branches also include multiple historical numbers.
- **Decisions made alone:** Test the contract in a unique, disposable schema. Store bounded stable source keys, including distinct reactions on the same message. Reserve each role before trying to change it.
- **Flagged for maintainer:** No role behavior changes. Production still needs typed writers, atomic enrollment and retirement, an expiry bridge, erasure and export wiring, recovery and release approval.
- **🛠 Friction → guard:** Exercise conflicting reservations on separate connections, stale revisions, dropped acknowledgments, cancellation, revocation and cleanup on rejoin.

## 📤 Run report

- **Did:** Added a test-only storage prototype with a disposable PostgreSQL job. **Outcome:** partial
- **Shipped:** No deployment. No table created by the migration runner. All seven tests passed on disposable PostgreSQL at 62a72e9b, job 163389342861 (56 total role tests). Independent review led to message and emoji identity and explicit staff restoration cases. Aborting restoration preserves the revocation fence. Codex found no major issues at that revision. Full integration CI remains separate.
- **Run type:** manual
- **⚑ Owner decisions needed:** None for disposable tests
- **⚑ Owner manual steps:** None
- **↪ Next:** Coordinator verifies full CI before integrating. No activation from test evidence alone.

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session | 0 |
| CI-red rounds | 0 |
| Repo-rule trips | 0 |
| New ideas contributed | 0 |
| Ideas groomed | 0 |
