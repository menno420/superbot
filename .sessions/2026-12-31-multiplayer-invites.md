# 2026-12-31 — Recover multiplayer invites and wagers

> **Status:** `complete`
> **📊 Model:** Claude

## Context delta

- **Needed but not pointed to:** #2838 QA37/QA38 comments and Q-0293.
- **Pointed to but didn’t need:** Live Discord, database or Railway.
- **Decisions made alone:** Held draft, no release.
- **Flagged for maintainer:** Needs supervised release approval before any runtime merge.

## 📤 Run report

Multiplayer invitation, wager and settlement recovery fixes, reproduced first (17 cases in `tests/unit/views/test_multiplayer_invite_recovery.py`; database cases use disposable PostgreSQL).

- **Coins stuck:** an accepted RPS bet or blackjack challenge whose match message failed to send kept both stakes held (and blackjack seats locked). Now refunded and freed.
- **Coin mint:** two solo RPS panels could both bet the same balance, so a loss cost nothing. Check and apply are now one locked transaction (`economy_service.bet_and_settle`).
- Two accepted blackjack challenges dealt four hands; a finished hand could remove a newer game's seat.
- Wager accepted after the challenger left; failed settlement posted no result; a queued "No thanks" cancelled an accepted quiz duel; duplicate rematch challenge and duplicate `!rpsbot` channel.
- Tournament matches now count toward one RPS match per player per channel.
- Deathmatch challenge stayed dead after a load error on Accept.

Checks: game, economy and invariant tests 2070 passed, 5 skipped; ruff, mypy on changed areas, strict architecture without new errors. Full unit suite left to CI.

**Not verified:** real Discord. **Open:** poker double press across streets (play chips); a blackjack tournament deal can still overwrite a running seat entry.
