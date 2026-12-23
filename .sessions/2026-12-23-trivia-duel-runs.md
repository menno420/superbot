# 2026-12-23 — trivia for the channel, endless duels

> **Status:** `complete`
> **Run type:** owner-directed build

- **📊 Model:** claude · opus-5.6 · low · feature build
- **📍 Venue:** owner laptop (Windows)

## Order

*"now build the trivia one and the endless duels against the bot"*

## Done

- `!trivia` asks the channel one quiz question; the first right answer gets the points.
- Endless duels against the bot, with the quiz's levels and lives, and a big hit that Defend blocks.
- One table and one service for the records of endless runs, with a leaderboard each.

## Checks

- Difficulty tuned with simulated runs (`services/duel_run.py`); tests for rules, screens and rows.

## 💡 Session idea

Rock Paper Scissors against the bot can use the same records with one name and one `RunProvider`.

## ⟲ Previous-session review

The live test found a double click that cost a help. Here the buttons were placed with that in mind.
