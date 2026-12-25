# 2026-12-25 — Posts on a schedule, part 1a: a clock that never sends twice

> **Status:** `in-progress`
> **Run type:** owner-directed

- **📊 Model:** claude · opus-5.6 · medium · feature build
- **📍 Venue:** laptop worktree

How it is done, and why:

1. The automation clock stays the only clock and is repaired; a second one next to it would need the same care twice.
2. Two database gates (claim, then take) decide who sends, because two bots overlap at every update. What may already be in the channel is never repeated.
3. A person's change and the clock's work lock the same row, so an edit, a pause or a new time zone can not bring back an old moment or lose one silently.
4. Every way to switch a rule on works out its next moment in one place; "no next moment" now means "not planned".
5. The heart is one test per crash point against a real Postgres, also in GitHub's checks, since a mocked database proves nothing here.

Nothing sends yet: `AUTOMATION_SCHEDULER_ENABLED` stays off by default, and there is no screen or command in this part.
