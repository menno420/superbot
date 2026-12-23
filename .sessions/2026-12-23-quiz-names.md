# 2026-12-23 — original and English names in the quiz

> **Status:** `complete`
> **Run type:** owner-directed build

- **📊 Model:** claude · opus-5.6 · low · feature build
- **📍 Venue:** owner laptop (Windows)

## Order

*"display the names in their original language by default, but with a reveal button to see their names in
english, and possibly per request later also in more languages"*

## Done

- The Norse pack writes every name the original way; a file has the English ones.
- **English names** under a question: in place when alone, a private copy that follows along in a group.
- The answer shows both names.

## Checks

- Tests: every name has its English form, none gives an answer away, and a late press never paints a
  question over its answer. Details: `docs/subsystems/quiz.md`.

## 💡 Session idea

Let the bot remember somebody's choice, so they need not press it in every quiz.

## ⟲ Previous-session review

The pack mixed Odin with Njörðr since the first day; a rule for spelling belongs with a pack's first draft.
