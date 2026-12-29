# 2026-12-29 — Blackjack round delivery

> **Status:** `complete`
> **Run type:** owner-directed · stacked review · no release

## Previous-session review

[Launch recovery](2026-12-29-blackjack-launch.md) handled a wholly failed start.
With mixed delivery, a missing player was ranked ahead of a genuine zero-chip
finish. A failed next deal or private finish notice could block settlement.

## Implementation and verification

Record delivery failures separately. Wait for playable seats. If any hand
could not be delivered, void the paid game through the existing refund path.
In free games only completed seats are eligible. A failed edit or private
notice cannot invalidate a played hand. Timeout and button completion share
one claim and one path to advance or retire a seat.

Added tests for mixed free and paid launch, a failed final notice and edit,
and a failed next hand after play or timeout. Connector inspection only.
Run the blackjack persistence, edge and settle-once tests in combined CI.
Coordinator owns PostgreSQL, release checks, and Discord acceptance.

## Context delta

- **Needed but not pointed to:** the last seat to finish triggers payout.
- **Pointed to but didn't need:** database migration steps.
- **Discovered by hand:** zero also represented a missing deal.
- **Decisions made alone:** preserve valid free scores and void incomplete paid games.
- **Flagged for maintainer:** confirm mixed paid refund behavior in integration.
- **Improvement:** compare unavailable seats with a real zero in each reward mode.
- **🛠 Friction → guard:** re-enter the timeout after completion to catch double advances.

## 💡 Session idea

Simulate delivery loss on both paths that can advance a hand.

## 📤 Run report

Stacked change against #2825. No production or local access, no readiness claim.

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session | 0 |
| CI-red rounds | 0 at submission |
| Repo-rule trips | 0 |
| New ideas contributed | 0 |
| Ideas groomed | 0 |
