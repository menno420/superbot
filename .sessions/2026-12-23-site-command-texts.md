# 2026-12-23 — Plain texts for every command on the website

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** claude · opus-5.6 · high · docs
- **📍 Venue:** owner laptop (Windows)

## Done

- All 316 commands on the website have a text in plain words, in `botsite/data/guide.json` under
  `commands`. The last 264 were written in this session, the unclear ones after reading their code.

## Open

- A new command shows the bot's own short text on the website until it gets a line in `guide.json`.

## Enders

- **💡 Session idea:** let `!help` in Discord use the same texts, so both say the same.
- **⟲ Previous-session review:** the Games tab session did the main commands and named the rest as open.

## Context delta

- **Discovered by hand:** many commands show their arguments only in an example, so the texts keep one.
