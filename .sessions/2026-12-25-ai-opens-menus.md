# 2026-12-25 — the AI opens menus and proposes settings

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** claude · opus-5.6 · low · feature build
- **📍 Venue:** owner laptop (Windows)

## Built

- "Open the shop" or "laat het spelletjesmenu zien": the AI names it, the bot puts buttons for it under the answer.
- "Zet het welkomstbericht op …": the bot shows the old and the new value with **Change it** and **Cancel**, then
  **Undo**. Only the asker can press; the right is read again at the press; the audit row is the normal one.
- The AI hears of its settings tool only when the asker's own words ask for a change. Quoted text does not count.
- `!help welcome settings` found giveaways and XP: "settings" and "menu" weighed more than "welcome". Fixed for the
  finder, so for Help, Settings and the AI at once.
- Two Bloons sections with one button now open that one thing directly.

With the real everyday model: 9 of 14 at first, 14 of 14 after three fixes. Not measured: a real channel, until it is live.

## ⟲ Previous-session review

The member round changed a text and an alias list without running `tests/unit/runtime`, so its first check failed there.

## 💡 Session idea

Let the finder answer Dutch words itself, so `!help spelletjes` works without the AI.
