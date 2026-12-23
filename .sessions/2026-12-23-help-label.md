# 2026-12-23 — The right label at `!help ban`

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** claude · opus-5.6 · high · bugfix
- **📍 Venue:** owner laptop (Windows)

## Done

- `!help ban` said "opens panel", while the command bans straight away. The label now reads "also a menu
  button", which is what `panel_action` means. All commands with it were unreachable in help before #2542.

## Open

- Nothing.

## Enders

- **💡 Session idea:** name the menu that has the button, so people can find it.
- **⟲ Previous-session review:** making hidden commands reachable also made their labels visible.

## Context delta

- **Discovered by hand:** every `panel_action` command is hidden from the lists.
