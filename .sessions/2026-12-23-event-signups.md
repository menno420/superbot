# 2026-12-23 — sign-ups for events

> **Status:** `complete`
> **Run type:** owner-directed build

- **📊 Model:** claude · opus-5.6 · high · feature
- **📍 Venue:** owner laptop (Windows)

## Order

Owner: a message with buttons where people say whether they play an event (fully, partly, not, or
giving up their place), "not necessarily limited to only btd6", and for Bloons "an automatic calculator
as how much % of the event we expect to complete with the current sign-up".

## Done

- `/signup` and `!signup`: details in `docs/subsystems/event-signups.md`.

## Decisions made alone

- Counts are public, names are for the organiser and staff.
- Playing partly counts as half a player; the organiser can set another percentage.
- No on/off setting: nothing happens in a server until staff post a sign-up.

## Context delta

- **Discovered by hand:** `ruff check --fix` over `tests/` rewrites hundreds of files; CI does not lint
  the tests that way. Lint only the files you changed.
- `patch.multiple` cannot patch a function called `create`; use `patch.object`.
