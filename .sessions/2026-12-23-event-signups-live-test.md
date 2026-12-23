# 2026-12-23 — event sign-ups, tried in Discord

> **Status:** `complete`
> **Run type:** owner-directed test and fix

- **📊 Model:** claude · opus-5.6 · high · fix
- **📍 Venue:** owner laptop (Windows)

## Done

- Clicked through in "SuperBot Test 2026-12-21": the panel, the Bloons form, an answer, a changed
  answer, taking it back, and the private names. All worked.
- **Found and fixed:** Discord reset the connection during one count update. The answer was saved and
  the message kept the old count until the next click; a final result could be lost the same way.
  discord.py retries only some of these errors, so the sign-up now retries after 1, 5 and 15 seconds.

## Context delta

- **Discovered by hand:** `aiohttp.ClientOSError` (errno 104) from `message.edit` is not a
  `discord.HTTPException`. Other places that catch only the latter have the same gap.
