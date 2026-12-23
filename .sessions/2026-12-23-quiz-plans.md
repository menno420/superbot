# 2026-12-23 — quiz: planned quizzes and knockout

> **Status:** `complete`
> **Run type:** owner-directed build

- **📊 Model:** claude · opus-5.6 · low · feature
- **📍 Venue:** owner laptop (Windows)

## Order

Owner, same request as the quiz itself: admins start server-wide quiz tournaments at once, after a delay,
or repeated at intervals they choose.

## Done

- `!quizadmin` → **Plan a quiz**: starts after a chosen time, once or repeating, and survives a restart.
- A knockout mode: everybody plays, one wrong answer puts you out, the last one left wins.
- Found while playing live: a menu that was replaced by another screen still timed out after three minutes
  and painted its greyed-out buttons over the new screen. Fixed in `BaseView`, so for every menu that
  swaps screens with `safe_edit`.
- Behaviour and limits are in `docs/subsystems/quiz.md`.

## Decisions made alone

- Own small table instead of the automation rules: their scheduler is switched off in production, cannot
  start at a chosen moment, and has no action that starts a game.
- Knockout is a mode, not a bracket of duels; the reason is in the folio.

## Context delta

- **Discovered by hand:** `utils/duration.py` already reads `1h30m`; no new time parser was needed.

## 💡 Session idea

Planned giveaways could use the same claim-by-moment table shape as `quiz_plans`.

## ⟲ Previous-session review

The quiz session listed this work as its next step with the restart requirement spelled out, which made
the start quick. It pushed before the website tests had run on the laptop, which cost two CI rounds.
