# 2026-12-25 — the AI knows its own bot

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** claude · opus-5.6 · low · feature build
- **📍 Venue:** owner laptop (Windows), fresh clone

## Why

The owner's wish (Q-0283): the AI should know the bot it is. The 32 fixed questions were asked first, half in Dutch:
7 right, 3 made-up commands. A Dutch question got no command list at all, and an English one the first forty of 517
in alphabetical order.

## Done

- `services/bot_guide.py`: a short guide with the exact commands goes with every answer; staff lines only for staff.
- The AI can look up any other command with plain words (`find_bot_command`), only those the asker may use.
- The command list knew a feature's level, not a command's: 53 commands for staff or the bot owner looked like
  everybody's. Their own permission checks decide now.
- A made-up command becomes `!help <word>` before the answer is sent.
- A refused picture says why: the description, a fight that is not make-believe, or the finished picture.
- `scripts/run_evals.py --self` asks the questions again (paid, a few cents).
- The check for stale generated files builds its slow part once instead of twice.

Result: 32 of 32, nothing made up. Questions it was not tuned on showed gaps the fixed set hid (selling fish, hiding
from the leaderboard); those are in the guide now. Both sets of answers:
[`docs/ai/self-knowledge-answers-2026-12-25.md`](../docs/ai/self-knowledge-answers-2026-12-25.md).

## Found, not fixed here

- `!remind` lives in memory: a restart of the bot, and so every update, silently loses all reminders.

## ⟲ Previous-session review

The farm session simulated before it changed numbers. Same here: measure, then change.

## 💡 Session idea

Add each question a member asks that the AI gets wrong (`/ai` review log) to the fixed set.
