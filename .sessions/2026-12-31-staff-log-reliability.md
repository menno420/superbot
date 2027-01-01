# 2026-12-31 — Close staff log gaps

> **Status:** `complete`
> **📊 Model:** Claude

## Context delta

- **Needed but not pointed to:** #2838 QA37/QA38 comments and Q-0293.
- **Pointed to but didn’t need:** Live Discord, database or Railway.
- **Decisions made alone:** Held draft, no release.
- **Flagged for maintainer:** Needs supervised release approval before any runtime merge.

## 📤 Run report

Staff logging gaps, fixed through the existing audit and server-logging path (no new system).

- `!clear` / `!purge` left no staff record. Now recorded through `moderation_service`; a refused purge records nothing, a part-way failure says some messages may be gone. Staff may also see Discord's own bulk-delete card if that category is on.
- Manual XP gifts had no audit entry. New `services/xp_admin.py` records actor, target, before and after, only after commit.
- If the `mod_logs` insert failed after a ban, kick or timeout, no staff card went out and the moderator saw a failure. The card now says history was not saved.
- A missing, public or unsendable log channel now logs one warning per server and cause per process.

Tests: `test_staff_log_reliability.py` (mock-based, so no transactional claims), written alongside the fixes rather than run failing first. Not verified against real Discord.

Overlaps draft #2973 on the XP gift handlers: whichever merges second needs a small conflict resolution that keeps both the audit entry and the role check.
