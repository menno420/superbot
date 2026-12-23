# 2026-12-23 — leaderboards: what the live test found

> **Status:** `complete`
> **Run type:** owner-directed build

- **📊 Model:** claude · opus-5.6 · low · bugfix
- **📍 Venue:** owner laptop (Windows)

## Order

Same request as the scorebook: test it live and fix what turns up.

## Done

- The picture's bars now end where the widest value begins, and names get more room.
- Commands earn XP as before, but no longer count as chat messages.

## Checks

- Tests for both; the live results are in `docs/subsystems/leaderboard.md`.

## 💡 Session idea

A render test that measures overlap would catch crowded cards before a person sees them.

## ⟲ Previous-session review

The scorebook tests used short values, so the crowded picture only showed up live.
