# 2026-12-23 — More features on by default

> **Status:** `complete`
> **Run type:** owner-directed feature

- **📊 Model:** claude · opus-5.6 · high · feature
- **📍 Venue:** owner laptop (Windows)

## Done

- Giveaways, member counters and the welcome message are on by default (Q-0278). They stay silent until
  staff start a giveaway or pick a channel or role.
- A server that adds the bot gets the goodbye message and five kinds of logs switched on once
  (`services/new_server_defaults.py`). Running servers keep what they have.
- Setup names the goodbye message, offers the three extra log kinds, and says "already on" only when
  something can post.
- Checked on a real Postgres: new server, running server, and a server that switched things off.

## Open

- Live check in the test server after the deploy. The join step itself needs a server the bot has
  never been in.

## Enders

- **💡 Session idea:** a line in `!settings` that says "on, waiting for a channel", so an owner sees which
  features only need a pick.
- **⟲ Previous-session review:** the live round (PR #2532) fixed answers, but its session card still
  called the defaults list open work without naming where the answer would be recorded; it is Q-0278.

## Context delta

- **Discovered by hand:** a changed default reaches running servers too; "new servers only" has to be
  written at join time.
