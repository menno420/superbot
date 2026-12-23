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
- After the deploy: the count corrected itself, the old buttons still worked, and closing by hand and
  by itself both left the final result with only the Organiser button.
- My Stats: all five pages, Remember my key (next time no form) and Forget my key (form is back).
- **Giveaways had the same gap, with worse results:** the winners are drawn first, so a dropped
  connection could leave them unannounced and without the winners' channel. Both features now share
  `disbot/utils/discord_retry.py`. A click during a giveaway count update is no longer missed.

## Open

- The start-up warning "Config arbitration" is still there. The log does not say whether it is
  `fallback` (a real signal, see `docs/subsystems/health-diagnostics.md`) or only `missing`.

## Context delta

- **Discovered by hand:** `aiohttp.ClientOSError` (errno 104) from `message.edit` is not a
  `discord.HTTPException`: discord.py retries errno 54 and 10054, not Linux's 104. Other places that
  catch only the latter have the same gap; use `retry_connection` when the call may run twice.
