# 2026-12-30 — Self rank ordering

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** Sibling command and message pipeline scheduling.
- **Pointed to but didn't need:** Production database access.
- **Discovered by hand:** Self rank can read the prior level before its own message earns XP.
- **Decisions made alone:** Wait for that message’s award decision, with a bounded retry.
- **Flagged for maintainer:** Discord delivery can lag the award. The wait is local to one dispatch.
- **🛠 Friction → guard:** Added both scheduling orders, blocked announcement and timeout tests.

## 📤 Run report

- **Did:** Reproduced both orders. Peer review and Codex identified a late signal. Moved it before delivery. Peer recheck clear and 34 isolated tests passed. See PR #2926 for final CI and Codex follow-up. **Outcome:** partial
- **Shipped:** Candidate only at handoff. No release authorization or live verification.
- **Run type:** manual
- **⚑ Owner decisions needed:** Worker release after a fresh game check
- **⚑ Owner manual steps:** Supervise the isolated retest
- **↪ Next:** Verify the same self rank journey after approved deployment.

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session | 0 |
| CI-red rounds | 0 |
| Repo-rule trips | 0 |
| New ideas contributed | 0 |
| Ideas groomed | 0 |
