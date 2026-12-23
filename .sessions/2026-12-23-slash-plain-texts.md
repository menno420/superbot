# 2026-12-23 — The `/` menu uses the shared plain texts

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** claude · opus-5.6 · high · feature
- **📍 Venue:** owner laptop (Windows)

## Done

- All 100 commands in Discord's `/` menu take their text from `disbot/data/json/command_texts.json`; the 28
  that differ or are only for the people who run the bot are under `slash`.
- 25 fields that showed only "…" say what to fill in; ten others lost their builder words.
- The start-up sync compares texts too, so a new text reaches Discord without `!syncslash global force`.

## Open

- A text over 100 characters is not used in the menu; the command keeps its own description there.

## Enders

- **💡 Session idea:** suggest tower and hero names while somebody types in `/btd6 tower`.
- **⟲ Previous-session review:** `!help` got the shared list first, which made this a small step.

## Context delta

- **Discovered by hand:** the start-up sync ignored changed descriptions on purpose, for fear of syncing
  at every start. A test now shows a second start stays quiet.
