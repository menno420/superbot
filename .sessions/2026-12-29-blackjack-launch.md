# 2026-12-29 — Blackjack launch recovery

> **Status:** `complete`
> **Run type:** owner-directed · coordinated review · no release

## Previous-session review

[Session 06](2026-12-29-operation-recovery.md) covered empty seats on #2817.
Available seats can still all fail to receive a hand. Ranking failures at zero
would pay the first listed player. A failed start announcement could also leave
the already collected entry fees pending.

## Change and checks

Cancel through existing escrow recovery if the start announcement fails or
no first deal succeeds. Drop only the failed hand from active play. Keep
the existing scoring for mixed successful and failed seats. Six new synthetic
cases check free and paid launch failures, including repeated completion.
Connector review only. The coordinator owns integration CI, disposable database
tests, historical stake checks, deployment and supervised Discord acceptance.
No production, database, provider or local access in this review.

## Context delta

- **Needed but not pointed to:** first-deal failures can set zero results before scoring.
- **Pointed to but didn't need:** migration procedures.
- **Discovered by hand:** the active hand registers before Discord accepts a deal.
- **Decisions made alone:** a failed start notice cancels before any hand is dealt.
- **Flagged for maintainer:** check mixed outcomes and restart recovery separately.
- **Improvement:** include launch failure alongside result announcement failure.
- **🛠 Friction → guard:** test delivered hands separately from available seats.

## 💡 Session idea

Exercise independent failures at each outward message before paying a winner.

## 📤 Run report

Stacked change against #2817 only. No live evidence or readiness claim.
Run tests/unit/cogs/test_blackjack_tournament_persistence.py in integration.

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session | 0 |
| CI-red rounds | 0 at submission |
| Repo-rule trips | 0 |
| New ideas contributed | 0 |
| Ideas groomed | 0 |
