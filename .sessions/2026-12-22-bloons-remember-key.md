# 2026-12-22 — members can have their Bloons key remembered

> **Status:** `complete`
> **Run type:** owner-directed build

- **📊 Model:** claude · opus-5.6 · high · feature
- **📍 Venue:** owner laptop (Windows)

## Order

Owner: remember the key when a member chooses that, with a forget button.

## Done

- 💾 Remember my key under the stats. From then on My Stats opens right away. 🗑️ Forget my key deletes the row.
- Migration 112, `btd6_player_keys`: one row per member, no audit copy. `user_preferences` was not used because its
  audit table keeps every old value, so a forgotten key would live on there.
- A remembered key that stops working is never deleted by itself: the member can replace or forget it.
- The migration and the three queries were run on a real PostgreSQL.

## Decisions made alone

- The key is stored readable, like the rest of the database. It only gives read access to game stats, and the bot
  has no encryption key management.
- It counts for every server, because it belongs to the member's game account.

## Context delta

- **Discovered by hand:** a form can only be the first answer to a click, so the button reads the key before it
  responds.
