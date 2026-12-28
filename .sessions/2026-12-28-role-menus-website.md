# 2026-12-28 — Role menus on the website

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** opus-5.6 · low · feature
- **📍 Venue:** owner laptop, with the owner; the page tried in a browser against the demo server.

## ⟲ Previous-session review

The builder in Discord (#2773) had its posting inside the buttons, so the website could not use it. That moved out first.
Improvement: when a thing gets a second front, take the saving out of the first one before the second is drawn.

## What was done

- `role_menu_publish.py` checks, makes roles, posts, changes, posts again and deletes. Discord and the website both call it.
- A page "Role menus" in the control panel and in the demo server, linked from the server page and from the feature Roles, and found
  by "autoroles".
- The preview is worked out in the browser. A test compares it with the message of the bot for every rule, theme and style.
- A staff role needs a yes on the page too, and the bot asks again when it got its rights in the meantime.

- Seen live in Discord after #2773: making, picking, changing in place and deleting work. A role called Staff without any staff right
  got no question; a staff name asks now too, because such a role can open private channels.

## Context delta

- The page is for administrators, like the rest of the panel; in Discord Manage Roles is enough.
- When two roles of a counted menu have members, the preview leaves out the total: only the bot knows who has both.
- **Known limit:** role menus are not in History, so a delete can not be undone. The page says so first.

## 🛠 Friction → guard

Python 3.10 allows 20 nested blocks, and the demo generator was at that limit. A new part gets its own `contextmanager`.

## 💡 Session idea

Show the preview of a scheduled post and of the welcome message with the same Discord look (`.dc` in `app.src.css`).

## 📤 Run report

- **Did:** the page for role menus · **Outcome:** shipped, live check after the merge
- **⚑ Self-initiated:** none
- **⚑ Owner decisions needed:** none
- **⚑ Owner manual steps:** none
- **↪ Next:** Setup and Cleanup in place (Q-0291).

## 📊 Telemetry

| Metric | Value |
|---|---|
| New ideas contributed | 1 |
| Ideas groomed | 0 |
