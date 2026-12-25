# 2026-12-25 — Setup, AI and website panel: the confirmed bugs

> **Status:** `in-progress`
> **Run type:** owner-directed

- **📊 Model:** claude · opus-5.6 · low · bug fixes
- **📍 Venue:** Claude Code on the owner's laptop

## How, and why
1. One rule for every setup button (`_StepView.press`), so no step can forget it: a second press never repeats work.
2. A starter set only writes what the server never chose, and never "off", so live servers keep their protection.
3. A member who asks the AI directly always gets a sign; the audit rows and the model calls stay as they were.
4. "Forgotten at" is kept in the existing server settings, so no new table. Discord's own clock is used on both sides.
5. The website only passes on what the bot allows. The limits it names are compared with the bot's own checks in a test.

## Not done
- The texts of the AI Tools and Behavior start pages, and the owner-only buttons on the AI panel (A6 partly, A9).
- Raw values such as `warn,timeout` in the Discord settings pages (part of S8).
- After signing in, a deep link does not come back to its page (part of W6).
- Saved presets still can not be switched on by an owner: that belongs to the scheduled posts.
- Nobody tried this in Discord. The demo pages were looked at on desktop and phone width.

## 💡 Session idea
Give every settings menu one shared "pre-selected from what is stored" helper, with a test that finds menus without it.

## ⟲ Previous-session review
The session before (#2647) left setup's double presses alone; its gates made the "selected channels" fault smaller, not gone.
