# Giveaways — folio

> **Status:** `living-ledger` (area index). Source + `docs/current-state.md` win.
> **Last updated:** 2026-12-21 (a prize session now ends with `#proof`'s exact earlier
> permissions; built the same day — owner-directed: *"there is already a sort of
> givaway feature in the bot with the prize channel thing, but it would be nice if it
> would be improved"*).

## What & where

Giveaways are part of the **proof_channel** subsystem: the proof channel is where a
winner claims the prize, so a giveaway ends by granting it. Staff post a giveaway; members
click **🎉 Enter**; when the time runs out the bot draws the winners at random, announces
them, and — when the server turns it on — opens the proof channel to them (the same lock
as `+prize`, timed by a setting).

- **DB:** `disbot/utils/db/giveaways.py` + migration `disbot/migrations/108_giveaways.sql`
  (`giveaways`, one row per giveaway; `giveaway_entries`, one row per entrant, ids only).
- **Service (the only write seam):** `disbot/services/giveaway_service.py` — `create`
  (validated, at most 25 running per server), `enter` / `leave`, `finish` (running →
  ended / cancelled **once**: the end timer and `/giveaway end` race safely), `draw` (pure,
  `secrets.SystemRandom`), `record_winners`. Start / end / cancel / reroll are audited.
- **Config read model:** `disbot/services/giveaway_config.py` over three proof_channel
  settings (`disbot/utils/settings_keys/proof_channel.py`); specs in
  `disbot/cogs/proof_channel/schemas.py` (schema version 2).
- **Views:** `disbot/views/giveaways.py` — the embeds and `GiveawayEntryView`, an
  anchor-free persistent view (static custom_id `giveaway:enter`), so the button works
  after a restart. A second click offers **Leave** instead of a second entry.
- **Cog:** `disbot/cogs/proof_channel_cog.py` — commands, the end timers, the boot sweep
  (an overdue giveaway is drawn at once), the throttled entry-count refresh (one message
  edit per 10 s, however many clicks), and `_grant`, the one way a prize session starts.

## Commands

All need **Manage Channels** (or the bot owner) — the prize feature's existing bar.

| Slash | Prefix | Does |
|---|---|---|
| `/giveaway start prize duration [winners] [channel] [required_role]` | `!giveaway start <duration> [winners] <prize>` | Post a giveaway (1 min – 30 days, 1–20 winners) |
| `/giveaway end giveaway_id` | `!giveaway end <id>` | End now and draw |
| `/giveaway reroll giveaway_id [winners]` | `!giveaway reroll <id> [winners]` | Draw new winners; nobody already drawn wins twice |
| `/giveaway cancel giveaway_id` | `!giveaway cancel <id>` | Cancel — nobody wins |
| `/giveaway list` | `!giveaway` / `!giveaway list` | The running giveaways |

## Settings (`!settings` → Proof Channel)

| Setting | Default | Meaning |
|---|---|---|
| `giveaways_enabled` | **off** | Lets staff start giveaways. Running giveaways keep working if it is turned off; saving "off" says how many still run (`_giveaways_change_note`). |
| `giveaway_grant_proof` | on | Winners get the proof channel when drawn. |
| `giveaway_proof_minutes` | 60 | How long they keep it (0–10080; 0 = until `-prize`). |

## Who can win

Anyone who entered, is still in the server, is not a bot and — if the giveaway names a
role — still holds it at the draw. Fewer eligible entrants than winners means every
eligible entrant wins.

## Safety

- The announcement pings **only the winners** (`AllowedMentions` lists them; no
  `@everyone`, no roles), whatever the prize text says; the giveaway message pings nobody.
- Nothing a member wrote is stored or quoted — entries are ids.
- Giveaway ids are global, so every staff command checks the giveaway belongs to the
  server it is run in.
- Server leave: `guild_lifecycle._teardown_giveaways` drops the rows (entries cascade).

## Prize sessions restore `#proof` exactly (binding)

A grant (`+prize`, `timedprize`, the panel, a giveaway draw) makes `#proof` visible to the
winners and the bot only, by replacing the channel's permission overwrites. Ending the session
puts back **exactly** what was there before — it is not "read-only again":

- **Saved before the first grant:** `disbot/services/proof_session.py` reads the channel from
  Discord (not the cache) and stores its overwrites, plus whether it was synced to its category,
  in `proof_channel_snapshots` (migration 109). If that fails, nothing is granted.
- **A second grant keeps the first copy**, so a reroll mid-session never saves the winner-only set.
- **Every ending restores it:** `-prize`, the panel's End Session, the timer, and the boot sweep.
  A channel that was synced is synced again. The copy is deleted only after Discord accepted the
  change, so a refused restore can be retried with `-prize`; a timer that fails tries again after
  1, 5 and 15 minutes. The saved copy and the timed deadline are deleted in one statement, so a
  deadline without a copy always means a session from before migration 109.
- **Nobody is dropped on a guess:** if Discord rejects the restore (400), only members it confirms
  have left are taken out; any other error keeps the full copy for the next try.
- **No session, no change:** `-prize` with nothing open leaves the channel alone (it used to wipe
  its overwrites).
- During the session only winners, the bot and server administrators see the channel; staff roles
  get their access back when it ends.
- A session started before migration 109 saved nothing, so it still ends in the old fixed
  read-only state (readable by everyone), and `-prize` says so. An **untimed** one is recognised
  only by its exact overwrites, so a new grant over it is refused until staff end it with `-prize`
  — a private channel can look the same, and must not be opened up on a guess.

## Prize-lock fixes (sb #2499)

- A plain `+prize` (or the panel's Grant) after a `timedprize` used to leave the old timer
  running, so it ended the **new** winner's session early. `_grant` now cancels it and
  clears its persisted deadline.
- A cancelled timer's cleanup used to forget its replacement's entry; it now only forgets
  itself.
- `timedprize` and the Timed Access modal accept 1–10080 minutes (they took 0, negatives
  and overflowing values).
