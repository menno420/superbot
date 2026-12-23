# 2026-12-23 — quiz levels

> **Status:** `complete`
> **Run type:** owner-directed build

- **📊 Model:** claude · opus-5.6 · low · feature build
- **📍 Venue:** owner laptop (Windows)

## Order

*"I think it should have different types of difficulty as well … this should not work too complicated,
people should knw what they're getting into"*, a plan, then *"Build it all"*

## Done

- Easy, Normal and Hard: questions, time, help and points in one choice, remembered per member.
- Two helps: remove a wrong answer, and English names. Private in a group.
- After a quiz: the next level, and practising mistakes. 25 easy Norse questions.
- The leaderboard counts points; what was there counts as Normal.

## Checks

- Tests per level alone and in a group, and the migration on old rows in a real database. Details:
  `docs/subsystems/quiz.md`.

## 💡 Session idea

Count per question how many had it right, so a question with the wrong difficulty shows up by itself.

## ⟲ Previous-session review

The names button went out one hour before levels gave it a price; a design round first would have saved that.
