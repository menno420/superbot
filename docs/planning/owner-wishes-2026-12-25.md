# Owner's wishes of 2026-12-25

> **Status:** `plan` — asked by the owner on 2026-12-25. The order of work is only in
> [`NEXT-TASKS.md`](../NEXT-TASKS.md). Source code and merged PRs win.

What matters most to him: everything that exists works without bugs and looks clear. The website should make setting up and
changing a server easier than Discord does, and the panels in Discord must stay easy too.

| # | Wish | Where it stands |
|---|---|---|
| 1 | A guided setup on the website, and choosing where the log and announcements go | PR #2646 |
| 2 | Staff commands work in every channel; a slash command only the member sees works where commands are off | built, [how it works](../../disbot/services/command_reach.py) |
| 3 | **Posts on a schedule**: messages at a time or every so often, set by a server owner | the engine exists (`services/automation_*`) but has no panel for owners and can not do "every day at 8:00" |
| 4 | **Bloons events posted by themselves** in a channel the server chooses | the event data is there (`btd6_current_event_service`), only new game versions are announced |
| 5 | **A profile card in its own channel** that a member may switch on and that renews itself, for example daily | the card exists (`!profile`) |
| 6 | **More server templates**: log channels, game channels, and the right commands on in each | `services/automation_templates.py` has presets, `services/channel_types.py` the types of channels |
| 7 | **The AI as a better helper** for the server and the bot, tried on test servers with different layouts | needs test servers, or made-up ones in the tests |
| 8 | **Fewer settings**: look for outdated defaults, and drop switches nobody needs because the default is right | list first which ones a server really changed |
| 9 | **The AI and pictures, perhaps videos, in the chat**: test it more | pictures and GIFs work (`services/ai_pictures.py`), switched on per server; uploaded videos are not read |
| 10 | **Making videos** through Cloudflare | not built. Costs money per second, so it needs a budget and the owner's yes on an amount |
