# 2026-12-31 — Run the role check after staff XP gifts

> **Status:** `complete`
> **📊 Model:** Claude

## Context delta

- **Needed but not pointed to:** #2838 QA37/QA38 comments and Q-0293.
- **Pointed to but didn’t need:** Live Discord, database or Railway.
- **Decisions made alone:** Held draft, no release.
- **Flagged for maintainer:** Needs supervised release approval before any runtime merge.

## 📤 Run report

Independent Work/chat XP verification on the #2965 head. **Base is the #2965 branch** because the fix calls its new `sync_level_roles`; merge only together with that stack.

**Held on disposable PostgreSQL:** Work never touches Messages or the chat cooldown; historical totals preserved; chat and command XP share one cooldown; 8 simultaneous first awards pay once; 5 simultaneous Work presses pay once; a failed Work transaction rolls back; guilds and users isolated.

**Fixed:** a staff XP gift that levelled someone up never ran the role check (also true on main). **Decision to confirm:** this reads "committed level increase" as including staff gifts.

**Open in the stack's files (strict xfails):** a chat-earned role can be lost if the level moves before the check runs; legacy XP rules without a role ID (already on #2838).

Checks: invariant, independent and XP cog/modal tests 828 passed, 3 xfailed; ruff, strict architecture, mypy on the two changed files.
