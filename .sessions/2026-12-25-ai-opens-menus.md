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

- Adventures: at the AI limit the text box asked for "another way to say it" for ever; now it says that the AI is done.
- Bloons downloads: a lost connection is given up after 5 seconds and tried once more (88 failed batches in a week).

With OpenAI's everyday model: 9 of 14 at first, 14 of 14 after three fixes. The live bot answers with Claude Haiku, for
which this laptop has no key: that one is judged live, after the merge.

## ⟲ Previous-session review

The member round changed a text and an alias list without running `tests/unit/runtime`, so its first check failed there.

## 💡 Session idea

Let the finder answer Dutch words itself, so `!help spelletjes` works without the AI.
