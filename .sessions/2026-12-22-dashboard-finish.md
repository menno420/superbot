# 2026-12-22 — the dashboard is finished and works from click to stored value

> **Status:** `complete`
> **Run type:** owner-directed build

- **📊 Model:** claude · opus-5.6 · high · code
- **📍 Venue:** owner laptop (Windows)

## Order

Owner: the dashboard must come back, "but first it also needs to be properly finished and functioning".
It stays off Railway until the owner agrees to a stated monthly cost.

## Done

- One frame for every page in the look of the other SuperBot site, a menu that works on a phone.
- The server panel speaks plain language: a switch per feature, readable setting names with a search
  box, Help items picked by name. After saving you are back at the part you changed.
- The switches show what the bot works out (`command_routing.off_for_server`), so Blackjack says it is off
  because Games is off, and what always stays on has no switch.

## Bugs fixed

- Renaming a hidden Help item made it visible again: the form always sent "not hidden".
- The login cookie held all of Discord's server data. Over 4 KB a browser drops it, so an administrator
  of several servers could not sign in. It now holds id, name and owner, compressed.

## After review (follow-up PR)

- One part of a feature that was switched off on its own (an old `BTD6OpsCog` choice) shows with its own
  "Switch on" button: the feature's switch can not undo it.
- Every page works when the data file is missing; the home page had stopped doing so.

## Tested

The real `disbot/control_api.py` and services with an in-memory database, and the real dashboard, on the
laptop: every action, a wrong value, a refused switch, a non-administrator, a server without the bot,
and the bot being away. Not tested: the Discord login itself, which needs the address it will live at.

## Still open

- Owner: the monthly cost of putting it online.
- `tests/unit/dashboard` skips its page tests when fastapi is not installed; install it before trusting them.
