# SuperBot — next tasks

> **Status:** `living-ledger` — **the one ranked list** for the live bot. Set on **2026-12-24** from the owner's
> answers (Q-0282) and the [stock-take](audits/stock-take-2026-12-24.md). Source code and merged PRs win.
> What is true now: [`current-state.md`](current-state.md).

**Direction (owner, 2026-12-24).** The bot is first for his own servers. It is used in about 5 servers now and he
expects slow growth, "not beyond 10-20. so plan around that for now". So a new server and an ordinary member come
early, and work for hundreds of servers is not on the list. The work is a careful mix: test what exists, finish
it, add to it, and fix what turns up. Claude and ChatGPT do much of the testing by taking over his screen.

**Finished on 2026-12-24, so not on the list:**

| What | Pull requests | Still to see live |
|---|---|---|
| Pictures: ask in ordinary words, a picture per adventure scene, fantasy fights without gore. 10 per member per day | #2585, #2587, #2588, #2590, #2595, #2600 | 19 of the 23 scene pictures; a reached limit |
| AI storyteller in adventures, on where a server has AI on | #2591, #2597, #2599, #2602, #2604 | a group of real players |
| Owner monitoring: usage, charts, health, a daily report, notices when the bot is down | #2589, #2596, #2598, #2601, #2603, #2605 | a real outage and seven complete UTC days |
| Library updates, all 13 waiting ones | #2592, #2593, #2594 | nothing |

The last column comes from the pull requests and session cards. Item 1 has them all in one list.

**Usage** records commands and routed buttons since #2589. Compare seven UTC days with existing diagnostics before
drawing conclusions. See [coverage and follow-up](operations/usage-meter.md#next-coverage-work).

Size: **S** is part of a session, **M** one session, **L** several.

| # | Task | Size | Why it is here |
|---|---|---|---|
| 1 | **Use the bot as an ordinary member, then in a brand-new server**, and fix what is wrong. Everything to try is in the [test round](planning/test-round-plan-2026-12-24.md). Project Moon and the limited-access server were exercised. Verify #2618 private onboarding, existing resources, a configured ticket, access loss and recovery on the isolated server. | M | New servers are coming, and nearly everything was only seen as the owner. The first half found counting open to every member |
| 2 | **Verify command and button counts** per server and per day, then cover direct views | S | Verify #2612 direct Shop, Inventory, Treasury and preview counts. Continue with Back and deeper screens. Exclude Dec 24 UTC and compare Dec 25-31 once complete |
| 3 | **More settings through the AI**: picture style, AI in a channel, announcement channels. Opening menus and eight harmless settings are live since 2026-12-25 ([plan](planning/cards-and-ai-controls-plan-2026-12-24.md), part 4). | S | The owner asked for it (Q-0283) |
| 4 | **Member cards and own backgrounds** (the card `!profile` with a staff view is there since 2026-12-25; so are nineteen backgrounds and one made by the AI; left: the small card in leaderboards, and a banner above menus): one general card, also small in leaderboards, more for staff only; backgrounds to choose or have made by the AI ([plan](planning/cards-and-ai-controls-plan-2026-12-24.md), parts 1 and 2) | M | The owner asked for it (Q-0283). Five commands show a member now, each in its own way |
| 5 | **Tidy the menus.** Into a bigger one: Diagnostics (Administration), Spotlight (Leaderboard), Inventory (character and mining bag), Treasury (Economy), Blackjack and Casino (one card menu), 420 and General (Utility). Hidden: UX Lab, Project Moon, Image moderation. Every command keeps working | M | The owner said yes. Fewer places to look, nothing deleted |
| 6 | **Play the group games with several accounts**: poker, a tournament, a duel, an adventure party. Adjust the balance to what happens. | M | Balance was only simulated; poker and tournaments were never seen with a group |
| 7 | **Deepen adventures and characters**: staffs, bows and robes ([plan](planning/characters-and-skills-plan-2026-12-24.md)), then a prepared picture for each character and enemy (scenes have theirs) | M | The last open parts of what was built this week |
| 8 | **Make the work itself faster and safer**: split the tests over several machines (they already use every core of one), then cut the 1,030-line function every AI message passes through into steps. The 6,052-line Bloons file after that | M, then L | Every merge waits 6 to 7 minutes on the tests. That function changed 16 times in eight days |
| 9 | **Leaderboard step 2**: Bloons numbers within a server, each member says yes first ([plan](subsystems/leaderboard.md)). Steps 3 and 4 compare servers and wait until more servers use the bot | M | Bloons is what members ask about most after chat |
| 10 | **One small new feature**: away messages (AFK), first in the earlier ranking. Birthdays and automatic replies after it | M | New things belong in the mix, after the testing |

**How to use this list.** Take the highest item nobody has claimed ([`owner/claims/`](owner/claims/README.md)).
A bug found on the way goes first. A new wish of the owner goes where he says. When an item is done, remove it;
never let the list grow past ten.

**Texts:** what a command does is written once, in `disbot/data/json/command_texts.json`. `!help`, the `/` menu
and the website all read it. A new command gets a line there; then run `scripts/export_dashboard_data.py`.

## Waiting on the owner

In the estate's [owner queue](https://github.com/menno420/fleet-manager/blob/main/docs/owner-queue.md):

- `OQ-SUPERBOT-LIVE-PICKS`: small choices about the live bot. Each has a default already in effect.
- `OQ-SUPERBOT-SUCCESSOR-SCOPE`: is a *successor* for one server or for many? His answer above is about the live
  bot. Nothing on this list waits for it.

## Not on the list, on purpose

- Moving servers over from other bots, a public listing, server against server: not needed for 10 to 20 servers.
- Image moderation: off at the owner's request. More Project Moon: two people used it.
- The plans under "Parked" in [`planning/README.md`](planning/README.md).

The list of July: [`archive/next-tasks-2026-07-17.md`](archive/next-tasks-2026-07-17.md).
