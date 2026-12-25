# 2026-12-25 — Fresh QA and Bloons event menus

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** ChatGPT · Codex · live QA and repair
- **📍 Venue:** laptop session

Fresh QA already had messages. Setup had not started (0/6 essentials).
Worker 52de270f. On Chrome, the member received private replies for help,
myprofile, games, adventure, economy, quiz, karma, pm and btd6menu. Desktop
showed no member panels. The owner opened setup, setup-status, permission
explanations and posts privately. Posts clearly warned that delivery is off.
Roll, profile and leaderboard appeared on both accounts. The owner got a
private refusal on the member's My SuperBot button. No settings saved. This covers entry points, not every action or blocked channels.

Race failed twice from Live Events → Leaderboards. Discord rejected duplicate
option values at 20:51:55 and 20:52:25 UTC. Boss listed events and the direct
race command returned ten entries. Keep the newest fact per event ID when
building the shared list. Both regression cases failed before the change.
32 focused tests passed locally after it. Verify the picker after deployment.

## 💡 Session idea
Show a private retry or direct command when a panel edit fails.

## ⟲ Previous-session review
The posts follow-up left command access open. Limited access and the disabled
scheduler were visible. A clean install and a commands-off channel remain.
