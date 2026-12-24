# 2026-12-24 — !resetxp leaves the coins alone

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** claude · opus-5.6 · low · bug fix
- **📍 Venue:** owner laptop (Windows)

## Order

*"yes, make !resetxp leave the coins alone"*

## Done

- XP and coins share one row, and the reset deleted that row. It now sets XP, level and messages to zero.
  The balance and the member's place on the coin boards stay. The button **Reset XP** does the same.
- `db.delete_xp` is now `db.clear_xp`, because it no longer deletes.

## 💡 Session idea

`!reset_inventory` could name what it took, so staff can undo a mistake.

## ⟲ Previous-session review

It found this while avoiding `!resetxp` in a live check, and asked instead of changing it unasked.
