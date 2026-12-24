# 2026-12-25 — a chicken farm that is worth playing

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** claude · opus-5.6 · low · runtime
- **📍 Venue:** owner laptop (Windows), fresh clone

## Why

The owner: "it should also be improved and be more rewarding to play. it feels like it's currently just a money drain".
He was right: a coop held a fixed number of eggs, so ten hens paid the same per visit as one.

## Done

- A coop holds hours of laying (3, and one more per level) instead of a fixed number of eggs: every hen pays each time.
- Gentler prices; a hen lays every 10 minutes instead of 5. Nobody's coop became smaller.
- One egg in a hundred is golden, worth 25 coins extra.
- The shop says what a purchase gives in a day and when it is earned back.
- `tools/game_sim/farm_sim.py` plays 60 days with the real numbers; a test holds it between two limits.

## Checks

- Simulated, four visits a day: 1,796 coins a day after day 1, 5,184 after a week, 5,832 at the end. Before: about 1,000 at
  most, after spending 7,600. For comparison, a daily gives about 1,700.
- Unit tests for the rules, the texts and the balance.

## Left open

- Real players: the numbers are simulated.

## Context delta

- **Needed but not pointed to:** what other coins pay is spread over `economy_helpers.py` and the games.

## Decisions made alone

- Slower laying together with the bigger coop: with the old speed the farm paid 11,000 coins a day.

## 🛠 Friction → guard

A purchase that never pays back now fails `test_buying_is_worth_it`.

## 💡 Session idea

One table with what every activity pays in an hour, made by the simulators, to see at once what is out of balance.

## ⟲ Previous-session review

The completion certificate called the double payout "low risk in practice". It was real; a guess about risk deserves a test.

## 📤 Run report

- **Did:** the farm pays for what you put in · **Outcome:** shipped
- **Run type:** manual
- **⚑ Owner decisions needed:** none
- **⚑ Owner manual steps:** none
- **⚑ Self-initiated:** golden eggs
- **↪ Next:** the rest of the test round, `docs/planning/test-round-plan-2026-12-24.md`
