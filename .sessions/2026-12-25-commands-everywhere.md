# 2026-12-25 — Staff commands and private answers in every channel

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** claude · opus-5.6 · low · feature build
- **📍 Venue:** cloud session

Staff commands, and slash commands whose answer only the member sees, now work in channels where commands are off. PR #2647.

- One rule (`services/command_reach.py`), followed by all four gates. What is off for the whole server stays off.
- `/profile`, `/leaderboard` and `/roll` turn private where commands are off, instead of being refused.
- A private menu says where to go when it would post something public.
- Found and fixed: a blackjack challenge from the private games menu could not be seen by the opponent.
- The owner's wishes of the day are in `docs/planning/owner-wishes-2026-12-25.md`. Next there: posts on a schedule.
- The review found that the older channel on/off panel was not asked before a public post; it is now.
- Not yet tried in Discord.

## 💡 Session idea
Let the help pages show which commands work privately in the channel you are in.

## ⟲ Previous-session review
The setup page (#2646) held its merge until the automatic review had answered. That review found two real mistakes, so
this session does the same.
