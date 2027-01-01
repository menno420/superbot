# 2026-12-31 — Release departed party members and keep unreadable saves safe

> **Status:** `complete`
> **📊 Model:** Claude

## Context delta

- **Needed but not pointed to:** #2838 QA37/QA38 comments and Q-0293.
- **Pointed to but didn’t need:** Live Discord, database or Railway.
- **Decisions made alone:** Held draft, no release.
- **Flagged for maintainer:** Needs supervised release approval before any runtime merge.

## 📤 Run report

Two adventure recovery bugs, reproduced on disposable PostgreSQL (`tests/unit/db/test_adventure_recovery.py`). Persisted format and schema unchanged.

1. **A member who leaves the server stayed in the party** — the lobby seat stayed taken and shared turns waited for the full deadline. They now leave lobbies and shared adventures; a solo adventure is kept for a rejoin. **Product choice to confirm:** leaving a shared adventure is permanent even if they rejoin.
2. **A save this version cannot read** (for example after a rollback) raised `TypeError` and broke *My adventures*. It is now listed, presses are refused clearly, and the stored state is never rewritten.

Checks run: 8 new tests; adventure, menu, teardown, invariant and picture tests 1072 passed, 1 skipped; ruff, mypy (changed files), strict architecture.

**Not verified:** departures while the bot is offline; whether a paused adventure's thread auto-archiving (7 days, pause lasts 14) blocks page updates — needs a live check on a disposable adventure, not the two preserved ones.
