# 2026-12-23 — quiz: what the live test found

> **Status:** `complete`
> **Run type:** owner-directed build

- **📊 Model:** claude · opus-5.6 · low · bugfix
- **📍 Venue:** owner laptop (Windows)

## Order

Same request as the quiz: test it live with two accounts and fix what turns up.

## Done

- Stopping a quiz while an answer was on screen still asked one more question. It now ends at once.
- A question that was cut off no longer counts in "N questions".
- The button on the staff page reads as what it does: "Let only staff start quizzes".

## Checks

- A new test for stopping between two questions; quiz tests with a real Postgres.
- Played live with two accounts: solo (right, wrong, too late), sprint, a channel quiz with join, leave
  and result, a duel, my scores, the staff page.

## 💡 Session idea

A test helper that presses Stop at every moment of a quiz would have found this before the live test.

## ⟲ Previous-session review

The plans session left its behaviour in the folio, so testing it live needed no reading of code.
