# 2026-12-23 — `!help` and the website use the same texts

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** claude · opus-5.6 · high · feature
- **📍 Venue:** owner laptop (Windows)

## Done

- `disbot/data/json/command_texts.json` holds the plain text of 316 commands. `!help` reads it through
  `utils/command_texts.py`; the website gets it through the export (`text` in `site.json`).
- `!help <command>` also shows the options of 29 commands in plain words (`more` in the same file).
- A command without a text still shows its own docstring.

## Open

- The descriptions in Discord's slash menu are separate and unchanged.

## Enders

- **💡 Session idea:** give the slash menu the same texts; Discord allows 100 characters there.
- **⟲ Previous-session review:** the website texts first lived with the website only, so the bot could
  not read them.

## Context delta

- **Discovered by hand:** `!help <command>` showed the whole docstring, builder notes included.
