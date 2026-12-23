# Event sign-ups — folio

> **Status:** `living-ledger` (area index). Source + `docs/current-state.md` win.
> **Last updated:** 2026-12-23 (built that day, owner-directed: *"a feature sort of like the giveaway
> system but then made for keeping track how many people intend to join a certain event"*).

## What & where

Staff post a message with two to five answer buttons. A member has one answer and can change it, or
press it again to take it back, until the sign-up closes. The message shows a count per answer.

- **DB:** `disbot/utils/db/event_signups.py` + migration `disbot/migrations/113_event_signups.sql`.
- **Service (the only write seam):** `disbot/services/event_signup_service.py`.
- **Answer sets, limits, forecast (pure):** `disbot/services/event_signup_config.py`.
- **Views:** `disbot/views/event_signups.py`: `SignupView` (static custom_ids, works after a restart),
  the organiser's private view, the panel and its two forms.
- **Cog:** `disbot/cogs/event_signup_cog.py`: commands, closing timers, the boot sweep, and the count
  update (one edit per 3 seconds, however many clicks; tried again when Discord drops the connection,
  which the first live test ran into).

## Commands (Manage Channels)

| Slash | Prefix | Does |
|---|---|---|
| `/signup bloons [closes] [partly] [details] [title] [channel]` | `!signup`, first button | The ready-made Social Season sign-up |
| `/signup event title [answers] [closes] [details] [channel]` | `!signup`, second button | Any event; answers separated by a vertical bar |
| `/signup close number` | `!signup close <number>` | Close now; ⚙️ Organiser under the message does it too |
| `/signup list` | `!signup` | The open sign-ups |

## Who sees what

Counts are public. Names are private to the organiser and to staff, behind ⚙️ Organiser, also after
closing: "I can give up my place" can be sensitive. This default was chosen by the agent and told to
the owner on 2026-12-23. Members who left the server are not counted.

## The Social Season forecast

Owner's numbers: a team can collect 175,000 stars, one player 15,000, and a team has 15 places. The
first two match the wiki (50 goals: ten times 40 + 80 + 180 + 400 + 800; the last team reward is at
175,000). So twelve players who do everything finish the event.

- Going for 100% counts as 15,000. Playing partly counts as 50% of that unless the organiser sets
  another percentage; the 50 is a guess, not a measurement.
- Only the 15 most active players count. The percentage is rounded down, so 100% is really reached.
- The numbers are stored per sign-up, so a later change in the game does not rewrite old results.

## Not built

- Typed times such as "next Friday 8pm" (router Q-0112) and reminders: a paid scheduler, not asked for.
- Role menus keep their own 📣 Event RSVP template, which gives a server role per answer.
