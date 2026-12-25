# 2026-12-25 — Bloons: texts that work, answers you can read

> **Status:** `in-progress`
> **Run type:** owner-directed

- **📊 Model:** claude · opus-5.6 · low · bug fixes
- **📍 Venue:** local session (Windows laptop), own worktree

How and why, before starting:

1. Wrong command texts are corrected in place, and one test follows every command named on a screen through the real command tree, so it cannot come back.
2. Answers keep all their facts as data (the AI reads them); only what is shown to people is cleaned, in the one place that draws answers.
3. One small helper turns a score into words for both leaderboard screens, and one line format serves all strategy lists.
4. Who may see a strategy is decided in one service function and one database filter; who may publish or switch sources is not touched.
5. Nothing in the big Bloons file moves unless a bug is on that line.

Found on the way: "Approve (guild)" always ended in an error, because the log refused the name of the action. Fixed.

Trap: worktrees share one `git stash` list. Two builders stashed at the same moment and got each other's changes. Nothing was lost, but do not stash while several worktrees are active.

Not yet tried in Discord.

## 💡 Session idea
Published strategies disappear from the review list, so taking one back later has no button. A "Published by this server" list for staff would fix that.

## ⟲ Previous-session review
The audit named a file and line for every bug and a second agent checked each one, which made this work quick. Doing the same for other parts of the bot is worth it.
