# SuperBot — next tasks

> **Status:** `living-ledger` — **the one ranked list** for the live bot. Set on **2026-12-24** from the owner's
> answers (Q-0282) and the [stock-take](audits/stock-take-2026-12-24.md). Source code and merged PRs win.
> What is true now: [`current-state.md`](current-state.md).

**Direction (owner, 2026-12-24).** The bot is first for his own servers. It is used in about 5 servers now and he
expects slow growth, "not beyond 10-20. so plan around that for now". So a new server and an ordinary member come
early, and work for hundreds of servers is not on the list. The work is a careful mix: test what exists, finish
it, add to it, and fix what turns up. Claude and ChatGPT do much of the testing by taking over his screen.

**Pictures:** asking the AI for a picture in ordinary words (#2587) and a picture for each adventure scene (#2588)
were merged on 2026-12-24. The limit stays 10 pictures per member per day. Cost is not much of a problem for now.

**First usage data** starts with #2589. Item 4 tracks remaining coverage.

Size: **S** is part of a session, **M** one session, **L** several.

| # | Task | Size | Why it is here |
|---|---|---|---|
| 1 | **The AI tells the story in adventures**, next now that the image work is merged: phase 2a of [the plan](planning/adventure-engine-plan-2026-12-24.md): it tells, the rules decide. Off by default, a limit per adventure and per day. Understanding typed text (2b) follows once 2a runs well | M | The owner said yes, right after the image work, "without waiting for a game night" (Q-0279). The session that made the adventures arranges it |
| 2 | **Use the bot as an ordinary member, then in a brand-new server**, and fix what is wrong. Left as a member: Shop, Inventory, Treasury, a ticket, Poll, Remind Me, deeper Bloons screens, Project Moon. The new server is not started; the owner adds the bot there. Each kind of bug found becomes a test over the whole bot | M | New servers are coming, and nearly everything was only seen as the owner. The first half found counting open to every member |
| 3 | **Library updates**: the 13 open dependabot pull requests, oldest from August. `certifi` (#2465) and `anyio` (#2455) in the dashboard first, small ones together, checked live; #2469 fails its checks | S | GitHub shows open security alerts, some critical: those two in the live dashboard, and tools of the design system that only builders use |
| 4 | **Verify command and button counts** per server and per day, then cover direct views | S | #2589 measures commands and routed buttons. Some private controls bypass the router |
| 5 | **Tidy the menus.** Into a bigger one: Diagnostics (Administration), Spotlight (Leaderboard), Inventory (character and mining bag), Treasury (Economy), Blackjack and Casino (one card menu), 420 and General (Utility). Hidden: UX Lab, Project Moon, Image moderation. Every command keeps working | M | The owner said yes. Fewer places to look, nothing deleted |
| 6 | **Play the group games with several accounts**: poker, a tournament, a duel, an adventure party. Adjust the balance to what happens. Fix the chicken farm: two quick clicks can pay the same eggs twice, because the eggs are read before the lock | M | Balance was only simulated; poker and tournaments were never seen with a group |
| 7 | **Deepen adventures and characters**: staffs, bows and robes ([plan](planning/characters-and-skills-plan-2026-12-24.md)), then a prepared picture for each character and enemy (scenes have theirs) | M | The last open parts of what was built this week |
| 8 | **Make the work itself faster and safer**: split the tests over several machines (they already use every core of one), then cut the 1,030-line function every AI message passes through into steps. The 6,052-line Bloons file after that | M, then L | Every merge waits 6 to 7 minutes on the tests. That function changed 16 times in eight days |
| 9 | **Leaderboard step 2**: Bloons numbers within a server, each member says yes first ([plan](subsystems/leaderboard.md)). Steps 3 and 4 compare servers and wait until more servers use the bot | M | Bloons is what members ask about most after chat |
| 10 | **One small new feature**: away messages (AFK), first in the earlier ranking. Birthdays and automatic replies after it | M | New things belong in the mix, after the testing |

**How to use this list.** Take the highest item nobody has claimed ([`owner/claims/`](owner/claims/README.md)).
A bug found on the way goes first. A new wish of the owner goes where he says. When an item is done, remove it;
never let the list grow past ten.

**Usage follow-up (PR #2589).** Compare seven UTC days of observed activity with existing
diagnostics, especially direct panel callbacks, missing provider units and any writer gaps.
Follow the [coverage matrix](operations/usage-meter.md#next-coverage-work) alongside new-server testing.

**Texts:** what a command does is written once, in `disbot/data/json/command_texts.json`. `!help`, the `/` menu
and the website all read it. A new command gets a line there; then run `scripts/export_dashboard_data.py`.

## Waiting on the owner

- **Q-0281** in the [question router](owner/maintainer-question-router.md): may members make pictures of ordinary
  fantasy fights? Until he answers, the safety check stays as strict as it is.

In the estate's [owner queue](https://github.com/menno420/fleet-manager/blob/main/docs/owner-queue.md):

- `OQ-SUPERBOT-LIVE-PICKS`: small choices about the live bot. Each has a default already in effect.
- `OQ-SUPERBOT-SUCCESSOR-SCOPE`: is a *successor* for one server or for many? His answer above is about the live
  bot. Nothing on this list waits for it.

## Not on the list, on purpose

- Moving servers over from other bots, a public listing, server against server: not needed for 10 to 20 servers.
- Image moderation: off at the owner's request. More Project Moon: two people used it.
- The plans under "Parked" in [`planning/README.md`](planning/README.md).

The list of July: [`archive/next-tasks-2026-07-17.md`](archive/next-tasks-2026-07-17.md).
