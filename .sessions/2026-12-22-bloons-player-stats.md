# 2026-12-22 — members can see their own Bloons stats

> **Status:** `complete`
> **Run type:** owner-directed build

- **📊 Model:** claude · opus-5.6 · high · feature
- **📍 Venue:** owner laptop (Windows)

## Order

Owner: like btd6apiexplorer.github.io, let people enter their profile code and see their stats inside Discord.

## Done

- 👤 My Stats on the BTD6 panel, `/btd6 profile` and `!btd6 profile`: how to get the key, a private form, then
  five pages (overview, monkeys, maps, events, collection). Only the member sees them.
- Reads `/btd6/save/{key}` and `/btd6/users/{key}`. Either one is enough: after a big game update the public one
  can be missing for days.
- Migration 040 kept the save out until its key had a privacy design. That design: the key is used for one lookup
  and never stored, logged or put in an error; it does not pass through the source registry or the facts tables.
  A key typed in a channel is removed.
- Run with the owner's own account: all pages filled, and medals counted from the save equal the official counts.

## Decisions made alone

- Keys are not remembered, so a member enters theirs each time. Remembering needs a stored key and a forget button.
- 15 seconds between lookups per member.

## Context delta

- **Discovered by hand:** `quests` and `instaTowers` differ per account, so every section is optional. Boss damage
  overflows to a negative number at Ninja Kiwi and is left out.
