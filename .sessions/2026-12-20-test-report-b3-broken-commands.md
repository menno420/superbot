# 2026-12-20 — fresh-server test report, batch 3: broken commands

> **Status:** `complete`
> **Run type:** runtime bugfix · owner-directed (unattended overnight)

- **📊 Model:** opus-5 · high · runtime bugfix
- **📍 Venue:** cloud-container
- **🔗 Session:** [session_01QRypXZbCchTkRD6TwHVYxM](https://claude.ai/code/session_01QRypXZbCchTkRD6TwHVYxM) · "SuperBot ChatGPT test issues"

## Order

Owner, session prompt, batch 3 (broken commands) of the 2026-12-20 fresh-server test:
`!deathmatch` errors; Creature Dex button errors; starter farm never lays; `!help ticket add`
dead-ends; prefix spellings for `!economy`, `!counting`, `!wordchain`, `!setup-status`.

## What was found

Each item traced in code; three also confirmed in the production log of deployment
`08f50f61` (Railway, 2026-12-20 22:00–22:25 UTC).

- **Dex button — real.** `View error | view=CreatureMenuView … label='Dex'` at 22:04:40,
  22:16:17, 22:16:24 (the tester) **and 22:03:07 / 22:03:58 for a user in another live
  server.** Cause: the dex filter's "All elements" option had `value=""`; Discord rejects an
  empty select-option value, so the whole edit failed. Same latent bug in the role-menu card
  picker ("None") and the role-pack colour walk ("No colour").
- **`!deathmatch` — real.** `CMD Deathmatch/dm_challenge` → `Ignoring exception in on_message`
  at 22:04:59 and 22:06:03. A bare `!deathmatch` had no opponent → `MissingRequiredArgument`
  → the cog's catch-all "An error occurred while processing the command."
- **Bot-duel "This interaction failed" — not reproducible.** No view error logged for
  `_BotDuelView` in that window; the code path has no exception at 40 vs 11 HP. Most likely
  a missed 3-second interaction acknowledgement (transient). Not changed.
- **Farm — real, and worse than reported.** A brand-new farm's `eggs_updated_at` is 0 and
  `_stored_state` normalised it to *now* on every read, but nothing persisted it until the
  first successful collect — which can never happen with 0 eggs. Every new farmer's coop stayed
  empty forever. The advertised rate (1 hen = 12/hour = 1 egg / 5 min) is correct.
- **`!help ticket add` — real.** `resolve_route` resolved the subcommand, then stored only
  `cmd.name` (`add`), which `open_route` re-resolved to nothing → "No command … found".
- **Prefix spellings — real.** None of `!economy`, `!counting`, `!wordchain`, `!setup-status`
  existed (`/setup-status` was slash-only).

## What was done

- `views/creature/menu.py`, `views/roles/role_menu_builder.py`, `views/roles/_role_pack_flow.py`:
  sentinel values instead of `""`. New invariant `tests/unit/invariants/test_select_option_nonempty.py`
  fails on any literal empty `SelectOption` value anywhere in `disbot/`.
- `cogs/deathmatch_cog.py`: opponent optional; bare `!deathmatch` opens the Deathmatch panel
  (Fight Bot · Challenge Player · Rules) and does not consume the challenge cooldown.
- `services/farm_workflow.py` + `utils/db/games/farm.py`: `_read_farm` starts a new farm's
  laying clock once via `start_chicken_farm_clock` (upsert that only fills a 0 timestamp, so it
  can never clobber a concurrent collect/purchase; fail-safe on DB error).
- `cogs/help/route.py`: routes keep `cmd.qualified_name`; the command card shows
  `!ticket add <member>`.
- Aliases: `economymenu`←`economy`, `countingmenu`←`counting`, `chainmenu`←`wordchain`; new
  prefix `!setupstatus` (`!setup-status`, `!setup_status`) sharing one body with the slash
  (`cogs/setup/_helpers.setup_status_reply`).

## Decisions

- Bare `!deathmatch` opens the panel rather than printing usage — the panel is what Help and
  Games already show, so the typed command now lands on the same place.
- `!ticket add` on someone who already has access still says "Added": it does write an explicit
  permission overwrite, so the message is true. Left as is.
- Existing farm rows already stuck at timestamp 0 heal on their owner's next `!farm` view
  (the first read starts the clock); no migration.

## Verification

Regression tests: `tests/unit/cogs/test_fresh_server_commands_2026_12_20.py`,
`tests/unit/services/test_farm_workflow.py` (+4), `tests/unit/views/test_creature_menu.py` (+2),
`tests/unit/invariants/test_select_option_nonempty.py` (it found the third empty-value select, in
the role-pack colour walk). Full suite: the first run found two Help tests whose mock commands had
no `qualified_name` (fixed in `aa674ca`); re-run green. Batch-2 deploy (`cf7d8911`, merge
`5f0a07f`) confirmed SUCCESS with 59 cogs loaded and no tracebacks before this flip.

## Review

- Codex round 1 requested at `aa674ca` → **refused by the Codex usage limit** (`status: failed`,
  00:01Z); no Codex review was available for the rest of the night.
- Exit per the round-cap rule: the full `disbot/` diff went to the free-key Gemini route
  (`gemini-3.6-flash`). One finding, **[survived]**: "P1 — `pool.execute` gets a tuple and a
  `conn=` kwarg asyncpg does not accept". `utils/db/pool.py:153` is the project's wrapper
  (`execute(query, params: tuple, *, conn=None)` → `target.execute(query, *params)`), the same call
  shape `set_chicken_farm` uses. No change.
- **Residue:** no Codex verdict on this PR; the clock-start upsert SQL was not run against a live
  Postgres here (the DB-backed tests skip without one).

## Re-check in the test server

1. `!creatures` → Dex opens; pick an element, then "All elements".
2. `!deathmatch` → the Deathmatch panel.
3. `!farm`, wait 5+ minutes, `!farm` → 1/20 eggs; Collect pays 2 coins. (The tester's farm heals
   on the first view after deploy — its clock starts then.)
4. `!help ticket add` → usage `!ticket add <member>`.
5. `!economy`, `!counting`, `!wordchain`, `!setup-status` each answer.
