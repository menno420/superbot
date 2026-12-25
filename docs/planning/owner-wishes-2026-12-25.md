# Owner's wishes of 2026-12-25

> **Status:** `plan` — asked by the owner on 2026-12-25. The order of work is only in
> [`NEXT-TASKS.md`](../NEXT-TASKS.md). Source code and merged PRs win.

What matters most to him: everything that exists works without bugs and looks clear. The website should make setting up and
changing a server easier than Discord does, and the panels in Discord must stay easy too.

**The plan, with what is cut and what only he decides: [`wishes-plan-2026-12-25.md`](wishes-plan-2026-12-25.md).**

| # | Wish | Where it stands |
|---|---|---|
| 1 | A guided setup on the website, and choosing where the log and announcements go | live since #2646. Only seen in the demo: signing in to the panel is not switched on yet |
| 2 | Staff commands work in every channel; a slash command only the member sees works where commands are off | built, [how it works](../../disbot/services/command_reach.py) |
| 3 | **Posts on a schedule**: messages at a time or every so often, set by a server owner | the engine exists (`services/automation_*`) but has no panel for owners and can not do "every day at 8:00" |
| 4 | **Bloons events posted by themselves** in a channel the server chooses | the event data is there (`btd6_current_event_service`), only new game versions are announced |
| 5 | **A profile card in its own channel** that a member may switch on and that renews itself, for example daily | the card exists (`!profile`) |
| 6 | **More server templates**: log channels, game channels, and the right commands on in each | `services/automation_templates.py` has presets, `services/channel_types.py` the types of channels |
| 7 | **The AI as a better helper** for the server and the bot, tried on test servers with different layouts | needs test servers, or made-up ones in the tests |
| 8 | **Fewer settings**: look for outdated defaults, and drop switches nobody needs because the default is right | list first which ones a server really changed |
| 9 | **The AI and pictures, perhaps videos, in the chat**: test it more | pictures and GIFs work (`services/ai_pictures.py`), switched on per server; uploaded videos are not read |
| 10 | **Making videos** through Cloudflare | not built. Costs money per second, so it needs a budget and the owner's yes on an amount |

## Rules he set

- Existing choices of live servers stay exactly as they are.
- Protection (spam filters, moderation) stays on everywhere, and nobody can switch it off for one channel by accident.
- The website never writes to the database and never decides permissions: every change goes through the bot's control API,
  which checks the person again.
- Hosting settings, secrets, paid plans and money are his. Prepare the choice, with an amount.
- A switch is removed only when the default is right **and** no server changed it. Make the list first.
- His servers never had another bot, so moving over from other bots is not a goal.
- Live tests only on his own test servers, never in other people's.

## What was found on 2026-12-25

Read in the code that day; the code wins.

**Posts on a schedule (3, 4, 5).** Extend `services/automation_*`, do not build a second engine.
- The clock runs only with `AUTOMATION_SCHEDULER_ENABLED=true` (`bot1.py`); the default is off. That variable is a hosting setting.
- `scheduled_time` is refused for new rules (`UNSUPPORTED_INSTALLABLE_TRIGGER_KINDS`): nothing reads a time of day yet.
  `_compute_next_run_at` knows only `interval`, counts from the moment it runs (so it drifts), and quiet hours are UTC.
- A new rule has no `next_run_at`, so it runs at the first tick after it is switched on.
- `send_message` sends plain text. The bot never pings everyone or a role by default (`bot1.py`), so a post that must ping a role needs its own rule.
- A missing channel counts as success, so nobody hears about it. `post_leaderboard_summary` is only a placeholder.
- Only the server's owner may change rules (`_validate_actor`); administrators can not.
- Kinds of triggers and actions are also fixed in the database (migration 032), so a new kind needs a migration.

**Bloons events (4).** `btd6_version_announce.py` is the pattern for "a channel the server chooses".
**Templates (6).** `services/setup_role_templates.py`, `views/setup/sections/` and `services/channel_types.py` are what exists.
**Pictures (9).** At most 3 pictures of 8 MB in the message or the one it answers; a GIF becomes 4 stills. A server switches it on
(`ai_guild_policy.see_images`, off by default). The bot reads what YouTube tells about a linked video, never the film itself.
**Making videos (10).** Pictures are made at Cloudflare (`core/runtime/ai/providers/cloudflare_image.py`) with models inside the free
daily amount. The video models he looked at are from other companies and cost money for every clip. Whether the account on his
screen is the bot's account can only be seen in Cloudflare and Railway.
