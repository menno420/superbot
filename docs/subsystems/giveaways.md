# Giveaways — folio

> **Status:** `living-ledger` (area index). Source + `docs/current-state.md` win.
> **Last updated:** 2026-12-25 (requirements, extra tickets and a guided menu, owner-directed:
> *"very customizable all throughout"*).

## What & where

Giveaways are part of the **proof_channel** subsystem: the proof channel is where a
winner claims the prize, so a giveaway ends by granting it. Staff post a giveaway; members
click **🎉 Enter**; when the time runs out the bot draws the winners by lot, announces
them, and — when the server turns it on — opens the proof channel to them (the same lock
as `+prize`, timed by a setting).

- **DB:** `disbot/utils/db/giveaways.py` + migrations `108_giveaways.sql` (`giveaways`, one row
  per giveaway; `giveaway_entries`, one row per entrant, ids only) and `133_giveaway_rules.sql`
  (`giveaways.rules`, what staff chose for that one giveaway; `{}` is no rules).
- **Rules (pure):** `disbot/services/giveaway_rules.py` — `GiveawayRules`, `missing`, `tickets`,
  and the texts members read.
- **Service (the only write seam):** `disbot/services/giveaway_service.py` — `create`
  (validated, at most 25 running per server), `enter` / `leave`, `finish` (running →
  ended / cancelled **once**: the end timer and `/giveaway end` race safely), `load_facts` and
  `weigh` (who can win now, with how many tickets), `draw` (pure, `secrets.SystemRandom`),
  `record_winners`. Start / end / cancel / reroll are audited.
- **Config read model:** `disbot/services/giveaway_config.py` over three proof_channel
  settings (`disbot/utils/settings_keys/proof_channel.py`); specs in
  `disbot/cogs/proof_channel/schemas.py` (schema version 2).
- **Views:** `disbot/views/giveaways.py` — the embeds and `GiveawayEntryView`, an
  anchor-free persistent view (static custom_ids `giveaway:enter`, `giveaway:chances`), so the
  buttons work after a restart. A second click offers **Leave** instead of a second entry.
  `disbot/views/giveaway_builder.py` is the guided menu for staff.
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
| `giveaways_enabled` | on (Q-0278) | Lets staff start giveaways. Running giveaways keep working if it is turned off; saving "off" says how many still run (`_giveaways_change_note`). |
| `giveaway_grant_proof` | on | Winners get the proof channel when drawn. |
| `giveaway_proof_minutes` | 60 | How long they keep it (0–10080; 0 = until `-prize`). |

## The guided menu

`!giveaway`, `/giveaway list` or `!prizemenu` → **Start a giveaway**: a form for prize, time and winners,
then a private page with the giveaway as it will look. From there staff choose the channel, **Who can
enter** and **Chances**, or take over the rules of their last giveaway. The page says how many members could enter right now.
Only **Post it** posts. `/giveaway start` stays the quick way (one optional role, equal chances).

## Who can enter

All of what is set must be true. Default: everybody.

- Roles (one of them, or all), level, XP, days in the server, age of the Discord account.
- Up to three scores: any leaderboard category that is counted per day, from the start of the
  giveaway or 7 to 365 days before it. The first day is fixed, so a score that was enough stays enough. Days
  are UTC and exist since the scorebook began (December 2026).
- Roles that can't enter, and roles that skip the requirements. "Can't enter" is stronger.

A refused member sees privately what is missing and what they have. **My chances** shows the same list with ✅ and ❌.
Everything is read again at the draw and at a reroll: who left, or no longer meets it, can't win. Fewer eligible
entrants than winners means every eligible entrant wins.

## Chances

Default: equal. With any extra on, everybody starts with 10 tickets and the draw picks tickets.

- Extra for a role (up to 5 roles), for every level, for every 30 days in the server, and for every giveaway
  in a row without a win.
- After a win in the last so many days: half, a quarter or a tenth of the tickets.
- A maximum per member (10 to 100, default 50). Everybody who may enter keeps at least one ticket, so nobody is
  certain to win as long as somebody else can.
- **Fill in a good start:** +1 per level, +1 per 30 days, +5 per entry without a win, half after a win in the
  last 30 days, at most 50. *Agent default, open to change.*

Earlier entries and wins are read from this server's finished giveaways (`db.history`), so there is no counter to
keep in step. Cancelled giveaways do not count. A member sees their own number and the sum behind it; nobody sees
another member's.

**Limits (owner):** nothing for inviting people, no coins to enter, no automatic payouts, no recurring giveaways.
The AI decides nothing here.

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
