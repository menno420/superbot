# Owner's wishes of 2026-12-25

> **Status:** `plan` — asked by the owner on 2026-12-25. The order of work is only in
> [`NEXT-TASKS.md`](../NEXT-TASKS.md). Source code and merged PRs win.

What matters most to him: everything that exists works without bugs and looks clear. The website should make setting up and
changing a server easier than Discord does, and the panels in Discord must stay easy too.

**The plan, with what is cut and what only he decides: [`wishes-plan-2026-12-25.md`](wishes-plan-2026-12-25.md).**

| # | Wish | Where it stands |
|---|---|---|
| 1 | A guided setup on the website, and choosing where the log and announcements go | live since #2646. Only seen in the demo: signing in to the panel is not switched on yet |
| 2 | Staff commands work in every channel; a slash command only the member sees works where commands are off | live since #2647, [how it works](../../disbot/services/command_reach.py) |
| 3 | **Posts on a schedule**: messages at a time or every so often, set by a server owner | the clock is repaired (#2653) and `/posts` makes posts in Discord (#2654). Nothing goes out until he sets `AUTOMATION_SCHEDULER_ENABLED`. The website page is next |
| 4 | **Bloons events posted by themselves** in a channel the server chooses | designed, not built. Needs a small migration of its own only if the key asks for it |
| 5 | **A profile card in its own channel** that a member may switch on and that renews itself, for example daily | decided: small, at most 25 cards, on the same clock. First a trial with editing day-old messages |
| 6 | **More server templates**: log channels, game channels, and the right commands on in each | designed, not built: four kinds of server |
| 7 | **The AI as a better helper** for the server and the bot, tried on test servers with different layouts | the AI knows a server's owner now and says when it can not answer (#2652). The checkup of a server is designed, not built |
| 8 | **Fewer settings**: look for outdated defaults, and drop switches nobody needs because the default is right | list with real counts is made; seven settings can go. The four empty log channels are no longer offered (#2651) |
| 9 | **The AI and pictures, perhaps videos, in the chat**: test it more | the AI says so when it gets a file it can not open (#2652). Not tried live. Still frames of a video: advice is not now |
| 10 | **Making videos** through Cloudflare | not built, on purpose. No price per clip was found in the repo; he decides after naming a monthly amount |

## Where to go on (evening of 2026-12-25)

**28 December update.** This is a dated record. Panel login merged in #2720. Follow the
[website order](website-stages-ai-help-plan-2026-12-26.md#the-order-he-chose-on-27-december)
for the post editor, and use [Server check](../../disbot/services/server_check.py) for existing
read-only diagnostics. The proposed AI tool needs separate review.

**Live:** the bug fixes #2649 (games), #2651 (moderation, tickets, log), #2650 (Bloons), #2652 (setup, AI, website), the clock #2653 and
`/posts` #2654. All merged; the bot came back up after each one.

**Original order on 25 December:** the website page for posts → Bloons events → profile card (trial first) → ready-made servers → the AI's checkup →
fewer settings. The [plan](wishes-plan-2026-12-25.md) has the decisions, the [designs](wishes-designs-2026-12-25/) the details:
[posts and events](wishes-designs-2026-12-25/posts-on-a-schedule.md) with [the attack on it](wishes-designs-2026-12-25/posts-attack.md),
[ready-made servers](wishes-designs-2026-12-25/server-templates.md), [the AI](wishes-designs-2026-12-25/ai-helper.md),
[settings with counts](wishes-designs-2026-12-25/settings.md).

**Tried live in the test server:** the vault's price, `*` refused as a banned word, a banned word behind `!`, `?` or a command, the logging
screen, a blackjack sign-up opened from the private menu, and `/posts` from the time zone to a saved post ("Good morning! This is a
test post.", daily at 08:00 in #qa-proof: the first one to watch once the switch is on).

**Not tried live:** a post that really goes out and a restart around it, the setup and command access after #2652, two bets at once,
a full inventory, two people closing a ticket, the Bloons screens, pictures and videos for the AI. No new test servers were made.

**Seen on the way, not looked into:** that blackjack sign-up still said "Registration Open" with a Join button almost an hour later; the bot
had restarted in between.

**Left out of the fixes:** plain words on the AI's Tools and Behavior pages, hiding the bot owner's buttons on the AI panel, raw values such as
`warn,timeout` in the Discord settings, a staff list to take down published Bloons strategies.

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
