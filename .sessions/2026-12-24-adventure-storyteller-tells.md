# 2026-12-24 — the AI storyteller, step 1: it tells

> **Status:** `complete`
> **Run type:** owner-directed build

- **📊 Model:** claude · opus-5.6 · low · feature build
- **📍 Venue:** owner laptop (Windows), fresh clone

## Order

The owner on Q-0279: "Yes, build it sooner. I put it right after the image work, without waiting for a game night."

## Done

- After a turn the AI tells what happened. The written text is there at once and stays when the AI is late, off,
  refused or over its limit. The rolls, damage and items stay the game's own lines.
- `ai_storyteller` in the adventure settings, off by default. 60 calls for one adventure, 200 a day for one server.
- Members' names and ids are never sent: heroes are "the Mage", or "the second Mage".

## Decisions made alone

- ⚑ The AI reads the lines the players read, not the raw events. With raw events it misread fights.
- ⚑ The safety check for its text allows plain violence, because the written stories have fights too. Graphic violence
  and everything else is as strict as for pictures. The picture check is unchanged (Q-0281 is still open).
- ⚑ An answer with a digit in it is thrown away: numbers are the game's.

## Checks

- Full suite, and the adventure tests on a real Postgres. 182 real calls while the instructions were being written; the
  last 36: none refused, 2.1 seconds in the middle, 3.8 the slowest, $0.00015 for a turn.

## Context delta

- **Discovered by hand:** two open pull requests had migration 127. Git merges both files without a conflict, and the
  bot refuses to start with a double number. The usage meter was merged first, so this one became 128. What showed the
  clash was luck: both also changed `telemetry/model-usage.jsonl` and the generated files.
- The story's safety check is counted by the usage meter as `moderation.story`.

## 💡 Session idea

Let the check on a pull request compare its migration number with those of the other open pull requests: today only luck
shows a double number before it is on `main`.

## ⟲ Previous-session review

The picture session kept the painter's hook apart from the turn; the storyteller could use the same shape in an hour.
It left the plan's phase 2 text unchanged although one scene could now carry AI content. Improvement: name the hook in
the folio as the place for anything that may come late.
