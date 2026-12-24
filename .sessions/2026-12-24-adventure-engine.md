# 2026-12-24 — adventure engine: the plan and the first story

> **Status:** `complete`
> **Run type:** owner-directed build

- **📊 Model:** claude · opus-5.6 · low · feature
- **📍 Venue:** owner laptop (Windows)

## Order

*"work out the plan in the document. start with thinking about the best way to create a solid foundation that
allows us to keep building on it."* The document is a brainstorm with ChatGPT about a multiplayer adventure
game with an AI Dungeon Master; it is input, checked against source (Q-0120).

## Done

- The plan: `docs/planning/adventure-engine-plan-2026-12-24.md`, with what was changed from the brainstorm.
- Phase 1, playable: `!adventure` / `/adventure`, four heroes, votes, dice, fights, one story with four endings,
  for one to four people. How it works: `docs/subsystems/adventure.md`.
- Every choice is stored, so a restart or a refused Discord message costs nothing. Because of that the pace
  *Take your time* (a day per turn) came with it.
- Its numbers come from `tools/game_sim/adventure_sim.py`, which plays the real rules.

## Decisions made alone (reversible)

- The game is on by default (Q-0278); the AI will be off by default (Q-0040).
- In a fight everybody acts at the same time instead of in turn.
- No coins and no XP as a reward.

## Asked

- Q-0279: may the AI storyteller be built? Until then there is no AI in it.

## Checks

- Whole stories played in tests by pressing the real buttons, on memory and on a real Postgres: two votes at once,
  four presses at once, a restart, a lost message, a deleted message and thread, somebody who leaves.
- Live: after the merge, because the merge puts it online. Results come in the folio.

## Context delta

- **Discovered by hand:** `interaction_router` already gives buttons that work after a restart: put everything in
  the `custom_id` and register one handler. No view has to be kept or registered again.

## ⚑ Self-initiated

Nothing beyond the order.

## 💡 Session idea

A **story preview for staff**: walk through a story file in Discord without dice, choosing the outcome yourself.
Whoever writes the next story sees it as players do, before it goes live.

## ⟲ Previous-session review

It opened every screen as a new and as an advanced player on a real database, and that found what mocks hid. The
playthrough tests here copy that idea. It left the walk outside the repo; these tests are in it.
