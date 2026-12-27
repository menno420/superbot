# SuperBot — next tasks

**Next workday · owner direction, 25 December.** Follow the [community experience directive](operations/member-experience.md#community-experience-directive). [Test through SuperBot first](operations/member-experience.md#test-through-superbot-first), including setup and cleanup. Record every necessary handoff to Discord settings. Focus on the five existing communities, including older setups and servers with many channels. Give owners, moderators and members equal attention. Split testing and fixes about 50/50. The [26 December retest](audits/discovery-2026-12-26.md) verified the original catch searches, layout shortcut and moderator revocation. The [role cleanup and recovery retest](audits/discovery-2026-12-26.md#role-cleanup-delegation-and-recovery--26-december) removed every temporary role. Next verify #2675 delegated role search and stale result refusal in Acceptance, then compare staff diagnosis and interrupted recovery against the remaining [discovery cases](planning/test-round-plan-2026-12-24.md#community-discovery-round). Keep privacy and recovery work urgent. Apply this direction across the backlog below.
Read-only owner check · [Compare channel reports and verify private delivery](audits/discovery-2026-12-26.md#cloud-follow-up--report-identity-and-delivery) before considering any overwrite changes.


**Proposed next · 26 December.** Make SuperBot show what it does: the [plan with mock-ups](planning/visual-experience-plan-2026-12-26.md) (Q-0285). Its first row repairs BUG-0037 and BUG-0038 in the advanced setup, and bugs go first. The rest follows his choices.

Member QA follow-up (legacy paths, notifications, OAK recovery rehearsal) · [My SuperBot, privacy boundaries and cases to retest](operations/member-experience.md).
Check wallet and inventory disclosures across games, expired panels, mobile layouts and non-RPS invitations.

> **Status:** `living-ledger` — **the one ranked list** for the live bot. Set on **2026-12-24** from the owner's
> answers (Q-0282) and the [stock-take](audits/stock-take-2026-12-24.md). Source code and merged PRs win.
> What is true now: [`current-state.md`](current-state.md).

**Cloud handoff · 27 December.** [AI routing, model retirement and spending reserve](planning/ai-routing-and-budget-2026-12-27.md) covers the 14 January model deadline, protected grant reserve and staged verification. Keep the supervised acceptance order below. No automatic provider switch or rollout. Before #2740, resolve the [duplicate migration and worker-wide effects](operations/ai-operator-handoff.md#what-the-ai-review-established). Review sharing scope and cost with the owner before choosing.

**First · owner, 27 December (Q-0289).** The [rest of the filters](planning/filters-per-channel-and-reply-packs-2026-12-27.md#what-is-left-of-part-1), then the website in [his order](planning/website-stages-ai-help-plan-2026-12-26.md#the-order-he-chose-on-27-december): history with undo, roles and channels, posts on a schedule, copying settings. The reply packs (Q-0287) move behind history with undo. **Next session (Q-0290):** [message rules, word lists by AI, translation and styles](planning/message-rules-words-and-styles-2026-12-27.md), investigate first. See the [investigation](../.sessions/2026-12-27-message-rules-map.md) before picking up implementation. Check the existing filter and History evidence before repeating acceptance. Include member scope, revoked access and one uncoached undo.

**Owner direction · 26 December.** [SuperBot Awareness](planning/superbot-awareness-2026-12-26.md) starts with command guidance and safe channel links, then setup. Limit optional external setup advice to previewed public structure and selected names. Exclude private areas.

**Proposed next, after his yes · 26 December.** The [plan for the website, feature stages and AI help](planning/website-stages-ai-help-plan-2026-12-26.md) (Q-0286), 13 steps that each go live alone. Its steps 1 and 2 are the setup and command advice of Awareness, so they come first; feature cards and the changelog follow. Steps 5 and later mix with the list below.

**Direction (owner, 2026-12-24).** The bot is first for his own servers. It is used in about 5 servers now and he
expects slow growth, "not beyond 10-20. so plan around that for now". So a new server and an ordinary member come
early, and work for hundreds of servers is not on the list. The work is a careful mix: test what exists, finish
it, add to it, and fix what turns up. Claude and ChatGPT do much of the testing by taking over his screen.

**Finished on 2026-12-24, so not on the list:**

| What | Pull requests | Still to see live |
|---|---|---|
| Pictures: ask in ordinary words, a picture per adventure scene, fantasy fights without gore. 10 per member per day | #2585, #2587, #2588, #2590, #2595, #2600 | the pictures of three endings; the limit per member |
| AI storyteller in adventures, on where a server has AI on | #2591, #2597, #2599, #2602, #2604 | a group of real players |
| Owner monitoring: usage, charts, health, a daily report, notices when the bot is down | #2589, #2596, #2598, #2601, #2603, #2605 | a real outage and seven complete UTC days |
| Library updates, all 13 waiting ones | #2592, #2593, #2594 | nothing |

The last column comes from the pull requests and session cards. Item 2 has them all in one list.

**Usage** records commands and routed buttons since #2589. Compare seven UTC days with existing diagnostics before
drawing conclusions. See [coverage and follow-up](operations/usage-meter.md#next-coverage-work).

Size: **S** is part of a session, **M** one session, **L** several.

| # | Task | Size | Why it is here |
|---|---|---|---|
| 0 | **The [owner's wishes of 2026-12-25](planning/owner-wishes-2026-12-25.md)**: posts on a schedule, Bloons events by themselves, a profile card that renews itself, server templates, the AI as a helper, fewer settings. The order and the decisions are in the [plan](planning/wishes-plan-2026-12-25.md) | L | He asked for them on 2026-12-25, and the bug fixes, the clock and `/posts` are done; go on at [Where to go on](planning/owner-wishes-2026-12-25.md#where-to-go-on-evening-of-2026-12-25) |
| 1 | **Quests for SuperBot's own server**: a general quest system, with a short story after choosing a character, three first quests and a first reward as its first use ([plan](planning/superbot-server-plan-2026-12-25.md#the-first-ten-minutes)). Then roles for games and the mining refresh. The [start](subsystems/new-member-start.md) it follows is built | L | The owner chose the server on 2026-12-25 (Q-0284). After the button a newcomer has nothing to do yet |
| 2 | **Use the bot as an ordinary member, then in a brand-new server**, and fix what is wrong. Everything to try is in the [test round](planning/test-round-plan-2026-12-24.md). Project Moon and the limited-access server were exercised. Verify #2618 private onboarding, existing resources, a configured ticket, access loss and recovery on the isolated server. | M | New servers are coming, and nearly everything was only seen as the owner. The first half found counting open to every member |
| 3 | **Verify command and button counts** per server and per day, then cover direct views | S | Verify #2612 direct Shop, Inventory, Treasury and preview counts. Continue with Back and deeper screens. Exclude Dec 24 UTC and compare Dec 25-31 once complete |
| 4 | **More settings through the AI**: picture style, AI in a channel, announcement channels. Opening menus and eight harmless settings are live since 2026-12-25 ([plan](planning/cards-and-ai-controls-plan-2026-12-24.md), part 4). | S | The owner asked for it (Q-0283) |
| 5 | **Play with three or more people**: a tournament of several rounds, side pots in poker, an adventure with three or four heroes. Two accounts have played all of it. Then adjust the balance. | S | Two accounts cannot show these parts |
| 6 | **Deepen adventures and characters**: staffs, bows and robes ([plan](planning/characters-and-skills-plan-2026-12-24.md)), then a prepared picture for each character and enemy (scenes have theirs) | M | The last open parts of what was built this week |
| 7 | **Make the work itself faster and safer**: split the tests over several machines (they already use every core of one), then cut the 1,030-line function every AI message passes through into steps. The 6,052-line Bloons file after that | M, then L | Every merge waits 6 to 7 minutes on the tests. That function changed 16 times in eight days |
| 8 | **One small new feature**: away messages (AFK), first in the earlier ranking. Birthdays and automatic replies after it | M | New things belong in the mix, after the testing |
| 9 | **Moderation menu**: it has no buttons for its five parts (Automod, Cleanup, Security, Logging, Giveaways). Cleanup and Logging are in Admin; the others open by command, Find something or Settings | S | Found on 2026-12-25 by the test that checks every back button. The layout is the owner's choice |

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
- Leaderboard step 2 (Bloons numbers): off the list on 2026-12-25 for the Channels page; saved as
  [an idea](ideas/leaderboard-bloons-step-2-2026-12-25.md).
- Image moderation: off at the owner's request. More Project Moon: two people used it.
- The plans under "Parked" in [`planning/README.md`](planning/README.md).

The list of July: [`archive/next-tasks-2026-07-17.md`](archive/next-tasks-2026-07-17.md).
