# 2026-12-24 — the AI storyteller, step 3: it invents

> **Status:** `complete`
> **Run type:** owner-directed build

- **📊 Model:** claude · opus-5.6 · low · feature build
- **📍 Venue:** owner laptop (Windows), fresh clone

## Order

The owner on Q-0279: "Yes, build it sooner." Step 3: the AI makes new adventures, and nobody plays one before the checks
and the simulator accepted it.

## Done

- **Invent a story** under New adventure: the AI fills in a form, code builds the story, then the safety check, the story
  check and about 360 simulated plays decide. An accepted one is kept for that server; staff can remove it.
- The simulator's player moved from the tool into the bot; the tool uses that one.

## Decisions made alone

- ⚑ A form and two fixed shapes instead of a free story file: a dead end or an impossible number can't come out of it.
- ⚑ `gpt-5.4-mini` for this task only, about $0.011 a story: the cheaper model wrote dull ones.
- ⚑ Three tries a day and twelve kept stories for one server.

## Checks

- Unit tests with nonsense forms, and pressed through on the imitation Discord with memory and a real Postgres.
- Real stories: with `gpt-5.4-mini` 8 of 8 passed in the end, with `gpt-4o-mini` 3 of 4.
- Live in the test server after the merge: one story asked for, accepted, and played to an ending with its pictures.
- Found there and fixed in a second pull request: choices that used an item the player did not have.

- After the report the owner chose: "it should be available on all servers". The setting is now on by default; the
  server's AI switch and the limits stay.

## Context delta

- **Discovered by hand:** newer OpenAI models refuse `max_tokens` and want `max_completion_tokens`; the provider now
  picks the name by model.

## 💡 Session idea

Let players rate an AI story with one press at its ending, and show the rating in the menu: the simulator can tell
that a story is fair, not that it is fun.

## ⟲ Previous-session review

Step 2 kept its question to the AI small (the open choices and one sentence), which made it cheap and easy to judge. It
found the website's own words for a setting only because GitHub refused step 1.
