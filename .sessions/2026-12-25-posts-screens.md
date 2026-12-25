# 2026-12-25 — Posts on a schedule: the screens in Discord

> **Status:** `in-progress`
> **Run type:** owner-directed

- **📊 Model:** claude · opus-5.6 · low · feature build
- **📍 Venue:** laptop session

How, and why:

1. The commands sit in the Server Management cog: posts have no subsystem of their own, and their right already lives there.
2. One file of screens. Every choice draws a new page from one object with what was typed, so no press can lose the text.
3. The page asks the same `check` as Save, so it can not promise something that Save refuses.
4. Every screen asks the posts right again at every press and pop-up, and ignores presses while a change is being written.
5. The clock's state is said by one function that every screen uses; the hub button follows it.

Builds on PR #2653 (the clock), which goes first. Not yet tried in Discord.

## 💡 Session idea
A post that went out once could offer "Plan it again" with a new date.

## ⟲ Previous-session review
The clock session put every check in one service with words for the person, so the screens needed no rules of their own.
