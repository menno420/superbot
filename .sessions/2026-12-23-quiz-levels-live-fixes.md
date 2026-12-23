# 2026-12-23 — quiz fixes from the live test

> **Status:** `complete`
> **Run type:** owner-directed build

- **📊 Model:** claude · opus-5.6 · low · bug fix
- **📍 Venue:** owner laptop (Windows)

## Order

Live test of the quiz levels and endless runs with two accounts, and fixing what it showed.

## Done

- The startup command sync also compares options and choices, so `/quiz` gets its level and new mode names.
- The help buttons are above Stop: a double click on Next does not cost a help.
- "Next question in 5 seconds", and "See the result" after the last life.
- Hard waits 5 seconds in group quizzes too, as its text says.

## Checks

- Full test suite; the live check is in `docs/subsystems/quiz.md`.

## 💡 Session idea

A changed slash command could be checked after each deploy by reading Discord's own list back.

## ⟲ Previous-session review

The levels were tested on every rule, but nobody asked what Discord itself had stored.
