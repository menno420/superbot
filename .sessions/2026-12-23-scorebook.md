# 2026-12-23 — one scorebook for every leaderboard

> **Status:** `complete`
> **Run type:** owner-directed build

- **📊 Model:** claude · opus-5.6 · low · feature
- **📍 Venue:** owner laptop (Windows)

## Order

The owner wants everything members score on a proper leaderboard, later also between servers, as a root
feature of the bot. He agreed to the design and added rules for aliases. This is step 1 of 4.

## Done

- The scorebook (migration 116): totals and days, written in the transaction that earns the score.
- 16 boards on one base: this week, this month, all time; one fish, ore, job, topic or game; own place.
- New boards: messages, jobs, quiz, creature battles. Mining ranks ore dug up instead of ore held.
- "Hide me" was stored but never read. It now holds on every board and in `!rank @member`.
- `!lb fishing` opened the XP board; it opens fishing now.
- Staff resets take a member off the boards too; level-ups and karma places of hidden members are left out.
- The plan and the alias rules are in `docs/subsystems/leaderboard.md`.

## Checks

- Full test suite; the storage, and taking over the old counts, against a real Postgres.
- Live check follows the merge.

## 💡 Session idea

A test that finds a stored member choice nobody reads would have caught the dead "Hide me" switch.

## ⟲ Previous-session review

The quiz stored its scores behind one service, so adding them to the scorebook took one call.
