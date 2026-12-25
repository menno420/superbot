# 2026-12-25 — a picture above every game menu

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** claude · opus-5.6 · low · feature build
- **📍 Venue:** owner laptop (Windows)

## Built

- The Games menu, the World and eleven games have a picture above them with the name and one line, on the background of
  that game or in the style of the server. The quiz keeps its own, a story its scenes.
- One list (`views/games/menu_picture.py`) and one way to send it along (`view.help_nav_card`): from Help, from the
  Games menu, from the World and by typing the command. A new game fails a test until it is on the list.

## ⟲ Previous-session review

Help had a way for a picture to travel with a menu since the visual card engine; only the XP menu used it.

## 💡 Session idea

Let a server choose the background for each game apart, next to the one style for everything.
