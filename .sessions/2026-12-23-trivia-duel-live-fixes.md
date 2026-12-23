# 2026-12-23 — fixes from the live test of trivia and duels

> **Status:** `complete`
> **Run type:** owner-directed build

- **📊 Model:** claude · opus-5.6 · low · bug fix
- **📍 Venue:** owner laptop (Windows)

## Order

*"test it live and show me how it looks"*

## Done

- An old menu's time-out no longer paints its buttons over the screen that followed (`has_other_view`).
- Endless duels: the big hit comes at least every fourth turn; a press meant for Attack does not skip the result.
- Clearer texts on the Deathmatch panel, after a slow turn, and in the trivia picture.

## Checks

- Seen live: trivia with two members, a run on Easy with a block, three slow turns, the record, both boards.

## 💡 Session idea

Move the direct message edits to `safe_edit`, so the private field of discord.py is not needed.

## ⟲ Previous-session review

Its tests used a fake Discord that has no timers of older menus. Only the live test showed that bug.
