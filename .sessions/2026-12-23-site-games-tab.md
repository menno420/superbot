# 2026-12-23 — The website's Games tab, and plain texts

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** claude · opus-5.6 · high · feature
- **📍 Venue:** owner laptop (Windows)

## Done

- The Games tab lists what you play in Discord. Mining is there now; the games menu is gone.
- Bloons TD 6 and Limbus Company have their own part, "Help with other games", and Bloons its own job
  under "What it does".
- Every feature and about 45 commands have a text in plain words (`botsite/data/guide.json`).
- "What's new" shows whole texts and has today's changes. "Get started" tells what is on by default.

## Open

- About 250 less used commands still have the bot's own short text.

## Enders

- **💡 Session idea:** let the bot's own help use the plain texts of the website.
- **⟲ Previous-session review:** the default features changed in the morning, and the website still told
  the old story until the owner looked at it.

## Context delta

- **Discovered by hand:** `is_game` came from the category alone, so helpers counted as games.
