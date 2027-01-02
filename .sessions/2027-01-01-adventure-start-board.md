# 2027-01-01 — A start panel for Adventures

> **Status:** `in-progress`
> **📊 Model:** sonnet-5

## Context delta

- **Needed but not pointed to:** None.
- **Pointed to but didn’t need:** None.
- **Discovered by hand:** The adventure channel of a real server ends in finished stories, with no way to start one on screen.
- **Decisions made alone:** A staff button posts the panel; no new command. Waiting parties are listed only for channels the member can see.
- **Flagged for maintainer:** No physical phone test. The panel is not pinned by the bot (no Manage Messages).
- **🛠 Friction → guard:** `tests/unit/views/test_adventure_board.py` and the waiting-party case in `test_adventure.py`.

## Verification

Adventure tests pass against memory and a throwaway Postgres (108 passed, 1 skipped). Runtime lint and formatting pass.
