# 2026-12-23 — endless runs in the quiz

> **Status:** `complete`
> **Run type:** owner-directed build

- **📊 Model:** claude · opus-5.6 · low · feature build
- **📍 Venue:** owner laptop (Windows)

## Order

*"there shoud be multiple difficulty endless runs … try to improve my idea and see what else of the existing
cog we could use for this … reuse existing systems as much as properly possible"*

## Done

- Survival became the endless run: topic after topic, lives per level, a life back for a finished topic.
- Hard goes on by itself after five seconds.
- Records per level: at the end of a run, on the personal page, and as a leaderboard category.

## Checks

- Tests for lives, topic order, the pause and the records (also on a real database). Details:
  `docs/subsystems/quiz.md`.

## 💡 Session idea

`!trivia` has 25 questions without wrong answers; one question from the quiz for the whole channel would
do the same better.

## ⟲ Previous-session review

Levels as one row of data paid off the same evening: lives and the pause were two more columns.
