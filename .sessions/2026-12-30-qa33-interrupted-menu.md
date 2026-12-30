# 2026-12-30 — Interrupted new menu

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** The busy flag clears even when linking is cancelled.
- **Pointed to but didn't need:** Production database access.
- **Discovered by hand:** A second press could send a second post.
- **Decisions made alone:** Hold a new editor after an interrupted publish. Allow retry after an interrupted defer.
- **Flagged for maintainer:** Explicit reposts, external edits and restarts need separate durable reconciliation.
- **🛠 Friction → guard:** Simulate cancellation at the link and require a single send.

## 📤 Run report

- **Did:** Peer and Codex review prompted reopening the saved revision before retrying edits. Codex clear at 5fda995d7b. 181 isolated builder tests passed with refreshed dependencies. **Outcome:** partial
- **Shipped:** Candidate only at handoff. No release authorization or live verification.
- **Run type:** manual
- **⚑ Owner decisions needed:** Worker release after a fresh game check
- **⚑ Owner manual steps:** Supervise the isolated retest
- **↪ Next:** Verify fresh saved-menu navigation with a disposable menu. Do not retry an uncertain post without checking the destination.

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session | 0 |
| CI-red rounds | 1 |
| Repo-rule trips | 1 |
| New ideas contributed | 0 |
| Ideas groomed | 0 |

## Explicit Discord repost follow-up

Cancellation during link, an unconfirmed database write and a send timeout
each allowed two sends from one preview. The panel now remembers uncertainty
per menu and offers channel inspection and a fresh list. A definite 403
remains retryable. All 185 isolated builder tests passed. This does not
persist across panels, restarts or web sessions. See #2838 for review,
release and live evidence.
Peer review added a round trip through another menu. Only the affected
menu stays blocked. All 185 passed after that check.

## Supervised QA34 continuation

Worker 7c03e970 restored 42 anchors and 17 menus. All 116 commands were
in sync. Both private checks before Help reported 32 healthy providers.
After private Help the next check reported 33 healthy providers. The count
alone does not identify which provider loaded. Both web services stayed on
8364643a. The timer expired automatically. See issue #2838 for live checks.
