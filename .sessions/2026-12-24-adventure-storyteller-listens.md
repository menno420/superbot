# 2026-12-24 — the AI storyteller, step 2: it listens

> **Status:** `in-progress`
> **Run type:** owner-directed build

- **📊 Model:** claude · opus-5.6 · low · feature build
- **📍 Venue:** owner laptop (Windows), fresh clone

## Order

The owner on Q-0279: "Yes, build it sooner." Step 2: players type what they do, the AI only picks which choice it is.

## Done

- **Say what you do** under a turn: a text box, then "You mean: … ?" in private. Only a yes counts as a choice.
- The design of step 3, new adventures, in the plan.

## Decisions made alone

- ⚑ No free roll outside the choices (the plan had one): nobody could say what it leads to.
- ⚑ The same switch and limits as step 1. Typed text is not stored, not logged and not given to the storyteller.

## Checks

- Unit tests, and pressed through on the imitation Discord with memory and a real Postgres. 40 real calls.

## 💡 Session idea

Show a player once which of their typed words were not understood, as a count for the owner without the words: it tells
which choice a story misses.

## ⟲ Previous-session review

Step 1 put its switch and limits in one place, so step 2 needed no new ones. It named its setting text after one use only;
a setting for "the AI in adventures" should have said that from the start.
