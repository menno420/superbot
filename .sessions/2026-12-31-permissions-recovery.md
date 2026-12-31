# 2026-12-31 — Re-check permissions on open panels

> **Status:** `complete`
> **📊 Model:** Claude

## Context delta

- **Needed but not pointed to:** #2838 QA37/QA38 comments and Q-0293.
- **Pointed to but didn’t need:** Live Discord, database or Railway.
- **Decisions made alone:** Held draft, no release.
- **Flagged for maintainer:** Needs supervised release approval before any runtime merge.

## 📤 Run report

Permission and recovery fixes.

- **High — demoted admins kept working controls.** Channel management panels, chain forms, XP give/reset forms, the feature-flag panel and the starboard threshold form checked authority only when opened. An already-open one could still delete channels or reset XP. They now re-check on each press (`BaseView.REQUIRED_PERMISSION`, `still_has_permission`).
- A refused Discord action now names the missing channel permission instead of "unexpected error" or silence; a prefix command in a closed channel falls back to a DM.
- Forms and views without `on_error` now answer on failure.
- Two simultaneous stars posted two starboard messages; polls were posted even when the bot could not add the voting reactions; two staff could both claim a ticket.

**Behaviour change to review:** on newly protected panels a demoted member's Help and Back buttons are refused too.

Checks: ruff and strict architecture pass; unit tests without PostgreSQL 20584 passed, 510 skipped; starboard and ticket database tests pass and fail without their fixes. The permission and form tests were not run against the old code. Not verified against live Discord.

**Integration:** overlaps draft #2976 in `cogs/utility_cog.py` and `views/xp/modals.py`, and #2973 on XP modals; merge one, then update the others.
