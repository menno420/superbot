# 2026-12-24 — the coin board shows coins earned

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** claude · opus-5.6 · low · feature
- **📍 Venue:** owner laptop (Windows)

## Order

*"yes, make the coin board show coins earned"*

## Done

- The all-time coin board ranks what was earned, like its week and month already did. Spending costs no place.
- Migration 121 fills the history from `economy_audit_log`; the scorebook only counted since 2026-12-23.
  Coins held before that log began count as earned, and a staff reset stays a reset.
- The spotlight said "Richest"; it now says what the list is.

## Left alone

- `!rank` shows the balance next to the coin place. The place now follows earned coins.

## 💡 Session idea

`!resetxp` should leave the coins alone, or say that it deletes them.

## ⟲ Previous-session review

The scorebook left coins out of its first fill and nothing said so; switching the board alone would have emptied it.
