# The big test round

> **Status:** `plan` — one list of what was built on 2026-12-24 and nobody saw live, plus the older gaps. Written
> from the close-outs of four Claude sessions and a review of ChatGPT's monitoring work. The order of work is in
> [`NEXT-TASKS.md`](../NEXT-TASKS.md). Record the result beside each case. Archive after review.

**28 December update.** Compare against the [later review](../../.sessions/2026-12-27-session-review.md)
and [Showcase follow-up](../audits/showcase-followup-2026-12-26.md). Use currently authorized
test fixtures. Recheck audience and message reuse independently for public prefix gameplay (#2746)
and private slash menus (#2743), including a second member, expired Back and sensitive settings.

**How.** The test server, #qa-proof. Three points of view: the owner, staff who are not the owner, and an ordinary
member (MennoTest420 in Chrome, logged out on 2026-12-24; only the owner can log it in). A bug found goes first, and
each *kind* of bug becomes a test over the whole bot. Look at every screen on phone width too.

## A. Coins, limits and rights first

| # | Do | Expected |
|---|---|---|
| A1 | Chicken farm: let eggs build up, press Collect twice, fast | one payout. **The source says two are possible:** `farm_workflow.collect` reads the eggs before its transaction and takes no lock. Look for the same shape in other payouts. **Result, 2026-12-25 (#2610):** true, and proven on a real database for the farm, selling ore, vault and rod upgrades and `!pay`, which could make coins out of nothing; the daily and jobs had the same mistake. A blackjack hand cost nothing when you walked away, and a duel moved its coins twice. All fixed, with a test over the whole bot. Live: two fast presses paid 40 coins once |
| A2 | As an ordinary member: Shop, Inventory, Treasury, a ticket, Poll, Remind Me, deeper Bloons screens | works, or a clear refusal; no staff controls. **Result, 2026-12-25:** Shop, Inventory, Treasury and the ticket menu work. Wrong and fixed: a member could let the bot ping everybody (`!remind 1 @everyone`), a poll with ten answers hung, every update lost all reminders, `!utility` and three other menus "did not exist" with an exclamation mark. Live after the fix: the ten-answer poll, `!utility` and a reminder work. A whole ticket, from opening to closing, and the deeper Bloons screens work; a member can close the own ticket and not claim it. The Bloons menu no longer shows a member the staff button |
| A3 | As an ordinary member: `/ai usage`, `/platform`, `!settings`, `!ai` | refused; `/imagine usage` shows only the own numbers. **Result, 2026-12-25:** all as expected, live |
| A4 | Ten pictures in one day with `/imagine quick`, then one more | the eleventh gets a private message about the limit; refused ones count too. **Result, 2026-12-25:** as expected, live |
| A5 | A brand-new server with reduced permissions | On 25 December the owner verified private setup review, the permission guide, Embed Links and Add Reactions recovery, and Use existing only across a restart. Members were refused privately. Manual bindings and a non-owner admin still need live checks. Leave the low-access server in place. |

## B. Adventures

| # | Do | Expected |
|---|---|---|
| B1 | Two or more players, storyteller on: play The Sleeping Mountain with different characters | every hero is told right, nobody's name is changed, tasks for two work **Result, 2026-12-25, two accounts:** all as expected, also a tie decided by dice, a fight together and one task taken twice (the other one stays undone, and the story says so) |
| B2 | Two players use **Say what you do** at the same time | each gets a private "You mean: … ?"; only a yes counts, one choice each **Result, 2026-12-25, two accounts:** as expected, in Dutch and in English |
| B3 | Reach the limits: **Invent a story** a fourth time on one day; in one adventure **Say what you do** and **No** about 60 times | "The AI writes at most 3 stories a day"; the story goes on with the written text and the buttons. **Known, read in the source:** the text box then says it does not see which choice is meant, and a refused story still uses one of the three tries. **Result, 2026-12-25:** fixed. The box says that the AI has read as much as it can and points to the buttons; a refused story says that it counts. Tested in code |
| B4 | Turn the storyteller off during a story (`!settings`, Adventures), play two turns, turn it on again | written text, nothing hangs, **Say what you do** is gone from the next turn. A real failure of the AI: automatic tests or a test bot only **Result, 2026-12-25:** as expected. The settings page kept showing the old value and could not switch back: fixed, see section F |
| B5 | Staff remove "The Bread That Ran Away" (New adventure → choose it → **Remove this story**); also try it while somebody plays | gone from the list; refused while it is played; an ordinary member has no such button **Result, 2026-12-25, two accounts:** as expected. An ordinary member has no such button. The final removal waits for the owner's yes: it is permanent |
| B6 | A second server with AI on, nothing else changed: play one turn | **Invent a story** is there and the AI's text comes within seconds. With AI off, neither **Result, 2026-12-25:** as expected on two other servers, one with AI and one without. The AI's text came within nine seconds |
| B7 | Legend, and lasting effects such as poison; an enemy that hits back and opens (#2583) | as described on the page **Result, 2026-12-25:** Legend is as hard as described: the big hit took 18 of 25, the hero was knocked out and the story went on. The giant opens after a trick, is hit harder while open, and Defend stops the big hit. Poison comes from a skill of the second ring (stat level 10), weeks of play away: automatic tests only |
| B8 | Look at the 19 scene pictures nobody has seen | no wrong or ugly one. A refused scene has none until the bot restarts **Result, 2026-12-25:** 20 of the 23 scenes seen. Three did not fit and got a sharper description: the mule was a bull, the drawing of a sheep was a live sheep, and the librarian was a man in the last scene. The mule and the librarian were seen again and are right. Then the sheep and the ending The wood carriers had no picture: the server had used its share of the day (1,459 of 1,500 neurons), so that limit is seen live too. The budget page did not show that share and does now. In the other test server both were made at once and are right. Not seen: three endings (The light on the hill, Carried home, A warm winter). Each takes a whole adventure, and its picture is made for the first group that gets there |

## C. Pictures and the AI

| # | Do | Expected |
|---|---|---|
| C1 | An ordinary member uses `/imagine quick` and asks the AI in Dutch and in English | a picture with that member's name, no ping. **Live, 2026-12-25:** asked in Dutch by an ordinary member, made in 3 seconds, right name, no ping ✓ |
| C2 | Ask for something that is refused | a refusal. **Known:** it does not say why; make it say so. **Result, 2026-12-25:** built. It says whether the description, a fight that is not make-believe or the finished picture was refused, and that it counts. **Live, 2026-12-25:** two modern soldiers were refused with the reason and an example that is allowed ✓ |
| C3 | The question set of the [cards and AI plan](cards-and-ai-controls-plan-2026-12-24.md), part 3 | write down right, wrong and invented answers before changing anything. **Result, 2026-12-25:** 7 of 32 right and 3 made-up commands before; 32 of 32 and none after ([all answers](../ai/self-knowledge-answers-2026-12-25.md)). Those were asked of OpenAI's everyday model; the live bot answers with Claude Haiku. **Live, 2026-12-25:** the chicken farm in Dutch and the picture limit in English, both right ✓ |

## D. Owner monitoring (ChatGPT, #2589 to #2605)

Reviewed in the source on 2026-12-24: nothing found that must be fixed. To see live:

| # | Do | Expected |
|---|---|---|
| D1 | The day after: look in the monitor channel | Observed the Dec 24 UTC archive at 01:08 Amsterdam on Dec 25. Partial day only, 19:52-23:58 UTC. Preview labels cleared the cost footer. |
| D2 | Watch the channel during two or three deployments | no false "missed three readiness checks". It needs three misses, about three minutes **Result, 2026-12-25:** no false message around the deployments of that day, from 02:44 to 13:00. The monitor did switch between Healthy and Degraded because of its consistency check, without saying what failed. It names the check now; look again after a day |
| D3 | Do known actions, compare with `/ai usage` | the count goes up by that number. The owner command counted once, while text mode and Refresh did not increment the deployed total. Recheck direct callbacks against the [coverage matrix](../operations/usage-meter.md) **Result, 2026-12-25 (ChatGPT, #2622 and #2623):** the meter went up by exactly the commands and presses done |
| D4 | Bloons sources after a restart | the log says how many sources resumed. Then find out why some downloads time out. **Result, 2026-12-25:** 88 failed batches in a week, always one or a few pages that hang for 15 seconds while the rest come in a tenth of a second: lost connections. Now it gives up after 5 seconds and asks once more. Count again after a week |

## E. Older gaps

Poker, a tournament and a duel with several accounts; buying skill points back; changing character with learned
skills; the second and third ring; a server where the bot may not make threads.

**Results, 2026-12-25:** poker, a duel, a free and a paid Rock Paper Scissors tournament and a blackjack tournament with
two accounts: fees, prizes and the end are right, see F. Buying points back works: 100 coins for one tree. Changing
character with learned skills works: 500 coins, and skills the old head start paid for give their points back; the page
promised they would stay, fixed. The second and third ring open at level 10 and 20 and were only seen locked.
Without the right to make threads the adventure runs in the channel itself.
**Three or more players are really needed for:** a tournament of several rounds, side pots in poker, and an adventure
with three or four heroes.
**Not seen live:** the small cards from place 4 and very long names on a full leaderboard. The test servers have two or
three members, and other people's servers are not for testing. Ten made-up members with names of 32
characters were drawn instead: names shorten well, but the podium cut off long scores. Fixed, with a test over the
score of every board.

## F. Found with two accounts, 2026-12-25

- **Panels went dead.** An old copy of a panel ran out of time and took the buttons of the new copy with it. Fixed for
  the whole bot (`view_store_guard`).
- **The settings page kept the old value** after a change, and the same switch worked only once. A private page can only
  be redrawn through the press on it. Fixed, with a test over the whole bot.
- **Poker with two** could not be played: the host got no cards, the buttons went away after a join, an idle turn
  stopped the hand and the channel never came free. Rebuilt, with tests that press the buttons.
- **The Rock Paper Scissors tournament** never started by itself, kept the fees, and all servers shared one. Rebuilt.
  Played again after the fix: it started by itself after ten minutes, best of three, prize of 100 paid.
- **The second player in that tournament always won**: choices were typed in a channel both read. They are made behind a
  button now. The chat AI answered every typed choice as if it played along; it stays out of match channels now.
- Played again after the fixes: poker from the first hand to the last chip, with an idle player; a settings switch off
  and on again on the same page.
- **A blackjack tournament** kept the fees when the bot may not make channels. Fixed.
- A duel with two accounts works, also when the time runs out.
- **The tidied menus** (#2636) are live and walked through as owner and as member: Help, Games, Card games, Blackjack
  and back, Economy, Community, Leaderboard with recent level-ups, Fun, the pack at the character, Diagnostics with
  Platform, Settings. `!spotlight`, `!pm`, `!casino` and `!inventory` still open. Wrong and fixed: Leaderboard led back
  to Economy, which has no button for it. A test now checks this for every menu.
- **The image budget page** names both shares of a server (#2634), seen live.
- **Back to a menu** lost the picture above it. Fixed for every menu, with a test. `!rps` has its picture too.
- **The storyteller** kept writing "fireball" after the move was over. It names a spell only when the rules did.
- A challenge ran out after a minute; now three. The result says who won how many coins.

## 2026-12-25 follow-up

- A2. Member opened Shop, Inventory and Treasury on both servers. Back worked from Shop and Inventory. Zero coins gave a private refusal and Refresh worked. Tickets help offered the staff route. Poll and Remind named their missing arguments and pointed to help. Bloons Maps and Project Moon Sinners opened. A two-option poll accepted a vote and its removal. A one-minute reminder arrived. An unconfigured ticket was refused and My open tickets gave an empty state. A configured ticket remains open.
- A3. Member could not select the two owner slash commands. Typed AI usage and platform checks returned staff denials without statistics. Settings and AI also denied access. The personal image allowance reply was private and showed only the caller’s limit, use and reset.
- A5. A new server with no Administrator grant produced a private denial for member setup. The owner saw the missing Manage Channels permission and the suggested typed fallback opened the wizard. No preset applied.
- A5 follow-up on 25 December. Fresh QA owner saw Basic setup without channel or role creation. A temporary bot-only Add Reactions deny in general affected reaction polls while menus and reminders stayed available. Check again reflected both denial and restoration. Review explained the fallback to buttons. Category sync was restored. Use as is saved nothing.
- D3 follow-up for the [gameplay changes](../../.sessions/2026-12-25-game-outcomes-privacy.md). After deployment, compare one mine, cast and catch, farm collection and completed two-player game with the per-feature deltas after flush. Check XP and transactions independently. Reopening results must not count another game.
- D1/D3. Preview time labels clear the footer. Dashboard refreshed. First UTC archive verified, covering a partial day. The [session](../../.sessions/2026-12-25-member-usage.md) records the provisional comparison. D2 and D4 remain open.

## Resume and usage regression checks (2026-12-25)

- In a restricted guild choose **Use existing only** with the default selection. Reopen setup, resume from a different review and confirm the same single step with no Back button. Skip without saving settings. Repeat across a worker restart on a session written by migration 132 or later.
- Check that the ticket opener can use their room but cannot claim it or see private staff logs. Close only the dummy ticket. Check delivery on the owner account and ensure the room disappears for the member.
- When measuring D3, allow the writer to flush and include scope, mode and refresh clicks in the following reading. Count Shop and Inventory returns separately.

## Member privacy follow-up, 25 December

On #2635 in qa-proof, Desktop refused Chrome's Inventory button. Chrome alone got
the contents. Both saw a private-rank notice for a hidden self lookup. Restored
public XP. Quick tour and My adventures opened privately without advancing play.
No active game on the member account. #2637 reached worker 5e584b2b.
Retest creature invitations with opt-out and rematches, quiet delivery across an
actual level transition, long adventure lists and a phone layout.
See [member checks](../operations/member-experience.md) for boundaries.

On 5e584b2b, !mystats opened privately, !cbrecord and !creatures showed
private replies. Desktop received and declined Chrome's creature challenge.
Discord showed a missing reply reference above the working invitation because
the source was private. Both saw the Toolkit receipt for 2,000 QA coins without
the wallet total. The item appeared in Chrome's private Inventory. No wager.

On 5e584b2b the member saved quiet level-ups, reopened XP and restored the
standard. Desktop declined a Deathmatch challenge from the Games picker.
On 1c7dd4ae the member stopped creature invitations. Desktop's direct !cbattle
was refused. Restoring the standard allowed the same command and the member
declined. Fresh QA general showed private defaults and zero endings under
My adventures. No game started. On cd67cfef the Toolkit persisted privately.

Remaining live checks include an actual level transition, rematch refusal,
a paused game with permission loss, phone layouts and a naturally due weekly
post. Check the missing reply preview on invitations from private pickers.

### Fresh QA follow-up, 2026-12-25

A2 — Race menu failed twice with duplicate event IDs. Boss listed events.
Direct race lookup worked. [Evidence and remaining checks](../../.sessions/2026-12-25-fresh-race-menu.md).
Verified Race → Moonvasion → Back → Boss on 3c5b9019. Lych63 contradicted its scores.
Fixed in #2657 and verified in Chrome on 1addab2f, including the empty Race case.

### Global acceptance · 25 December

[Live cases, coverage matrix, fixture results and next checks](../audits/acceptance-2026-12-25.md).
Fresh install, delegation and revocation, private Help, a channel send denial and recovery, and a
temporary Manage Messages grant were exercised. Overrides and delegation restored. No preset saved.
Keep the existing server for restart and permission tests. Prioritize a quiet level change, real weekly
delivery, transaction races in disposable Postgres, role hierarchy, tickets and interrupted activities.
Use the [continuation](../../.sessions/2026-12-25-global-acceptance.md) for the next round.

### Community discovery round

**26 December, second pass.** [Cleanup, authority and Help results](../audits/discovery-2026-12-26.md#role-cleanup-delegation-and-recovery--26-december). No QA roles remain. Reproduce delegation only with an isolated, temporary Manage Roles grant. Test the task result and an already-open Edit control after revocation. The catalogue remains administrator-only. Compare #2675 scoped search against !roles, including a disabled channel, Help hide and stale click.

**26 December follow-up.** [Discord evidence, separate tool checks and remaining cases](../audits/discovery-2026-12-26.md). D1–D5 passed on the indicated releases. Preserve the two catches. Repeat the filtered searches when changing Help, governance or the task registry.

Follow the [owner directive](../operations/member-experience.md#community-experience-directive). Keep the [first matrix](../audits/acceptance-2026-12-25.csv) as dated evidence. Use the same keys for future rounds.

**25 December, 23:35–23:37 CET.** Worker `053efaac`, MennoTest420 in Chrome, SuperBot Acceptance 2026-12-25 #general, ordinary member, inherited permissions. Opened private /help (1586150421049905433) → Find something. Expect a private route to the saved catches without starting another cast.

| Case | Input or action | Actual and evidence | Result |
|---|---|---|---|
| D1 | Ik wil mijn gevangen vissen bekijken | Nothing found, Search again, 1586150513362341949 | Miss |
| D2 | Search again → I want to see the fish I caught | Nothing found, Search again, 1586150620362969109 | Miss |
| D3 | Search again → fishing | Play a game and Fishing, 1586150704723263608 | Found |
| D4 | Fishing → Fishdex → Back to results | Private log showed two Minnows and best 0.26 kg, then the original choices on 1586150733307453513 | Completed without a cast |
| D5 | My SuperBot → Customize | Guided displayed on personal card. Pins, hiding, All features and reset under Customize, no layout control there, 1586150797706526760 | Discovery gap, no settings changed |

These are private message identifiers for correlation. Each search retry added a private card. Returning from the log left two visible copies of the results. Prefer editing or clearly retiring obsolete controls where Discord allows. The keyboard search path required Find something, typing and submission, Fishing and Fishdex even with the right keyword.

**Offline comparison.** The modal uses `disbot/views/finder.py` and `disbot/services/task_finder.py`, separate from AI chat. The finder scores weighted tokens and drops rows below half the query weight matched. Test vocabulary and ranking before changing that threshold. Direct `find` with its default unfiltered predicate reproduced D1–D3. It also missed `fishdex`, `vissen`, `change help layout`, `mijn saldo`, `verberg mijn rang` and `spelletje spelen`. The English controls `show my fishing log`, `show my balance`, `hide my rank` and `play a game` all returned candidates. A match does not prove access or completion. No model was evaluated.

**Permission comparison.** Ran 11 queries through `find_for` for each of the user, moderator and administrator registry defaults, with a synthetic interaction and no live grants. No admin-only destination appeared for either non-admin profile. All three missed D1, D2 and `fishdex`. For `block a word` the administrator saw blocked-word settings first, while both non-admin profiles got the word-chain game. For `role when someone joins` the moderator got event signup. These are misleading alternatives even when the access check succeeds. Add negative relevance tests after permission filtering. If no good accessible match remains, explain the limit or ask for clarification without disclosing restricted resources. These fixtures do not establish actual delegated Discord rights.

**Next workday, 26 December.** Pair each investigation with a small fix and retest. Spend roughly half the time on each. Stop for any privacy or permission regression.

1. Member. Add paired phrases and unrelated negative controls in `tests/unit/services/test_task_finder.py` and permission-filtered cases in `tests/unit/views/test_finder.py`. Check for an existing curated destination before extending synonyms. A clear catch-history request should offer Fishing or the private log ahead of generic games. Never cast or disclose stats from search. For ambiguity offer choices. Retry D1–D5 with AI off. Compare Help, prefix, slash and AI-opened destinations separately with a stubbed tool call, denied channels and revoked access. Do not silently send Help text to a provider.
2. Moderator. Test a real limited role in QA, distinct from setup delegation. Locate a disabled command, compare private alternatives with public shortcuts, then revoke access while a panel remains open. Check refusal, recovery and no duplicate reply. Recheck restricted Help case H2 and expired buttons before adding templates.
3. Owner. Use existing channels and roles in a populated QA fixture. Compare the setup advisor and manual path. Preview reuse and move, cancel, repeat and verify unchanged resources. Test hierarchy and missing permissions. Defer real-server changes until agreed.
4. Across all three, check phone layouts, Guided and Compact, and a route to layout from Customize. Compare names and visibility with actual outcomes. Keep quiet XP transitions, weekly privacy, invitation and interrupted-activity checks from the first round open.

**Regression process.** Diff existing registry keys after each release. Mark changed routes and their consuming panels for retest. Retain the last verified SHA. Record role, channel rights, route, expected and actual outcome, evidence, completion versus open, and blocked reason. Run cheap permission, navigation and language fixtures first, then smoke-test changed paths after worker verification. Rotate a subsystem each time. Use seven complete UTC days of the existing meter, separating people from jobs. Compare opens, completions where instrumented, retries, denials, provider failures and repeat participation. Mark missing signals unknown. Keep private questions out of telemetry. Low use alone is no reason to remove anything.

### Cloud regression follow-up, 26 December 2026

These are synthetic checks and a local retest queue. Historical Discord observations above remain unchanged.

- Compare a member, the owner and Manage Roles alone on all five role searches. Test an old result, an open edit form and a confirmation after revocation. Check role hierarchy and the bot's own permissions separately. Only admins should see automation setup after creation. With Manage Channels alone, check discovery and refresh of giveaway and event signup panels without publishing.
- Open private Help in Guided and Compact. Compare a named command and alias with Send Messages denied, then repeat in a thread with Send Messages in Threads denied. Expect the appropriate permission name and a private search route. Check the banner disappears without Attach Files and normal examples return after restoration.
- Compare channel info against the category and bot-member overwrite. Inspect only. With AI still off, use a stub for AI suggestions in automated tests. Check a fresh Search again form and an expired one across a naturally occurring restart. Expect one private reopen hint for expired marked forms. Older unmarked modals may still require a fresh /help.

**Returning owners · 26 December.** Compare private channel reports by name and ID, check the other account's refusal, then compare effective access with the Help shortcuts. [Evidence and fixture limits](../audits/discovery-2026-12-26.md#cloud-follow-up--report-identity-and-delivery).

**26 December showcase.** [Observed journeys, ratings and outstanding checks](../audits/showcase-2026-12-26.md). Preserve this server. Retry setup with mixed channel access and compare retained settings, duplicate counts and permission coverage. Use only disposable resources for recovery tests.
