# Stock-take of the live bot — 2026-12-24

> **Status:** `audit` — a dated snapshot. Source code and merged PRs win. What comes next:
> [`NEXT-TASKS.md`](../NEXT-TASKS.md).

## Where the numbers come from

The database backup of 2026-12-24 18:24 UTC, restored in a throwaway database; only counts were read.
"People" are different accounts, so the owner's own accounts and the test servers are in every number.
**The bot keeps no record of which commands are used.** A feature that stores nothing (Help, Utility,
Project Moon's menus, poker) therefore has no usage number, and that is written as "not measured".

- 16 servers have counted messages. In the last 30 days the bot saw 47 people, 20 of them in one server and 16
  in another. Several of the 16 are test servers.
- **18 people ever** played a game or used coins. Coins were used 100 times in May, 38 times in December.
- The AI has answered 24 people, ever. In December: 14 people in 6 servers. From July to November it answered
  almost nobody, because it was switched off for the whole bot.
- The staff features are switched on in the most servers: logging and automod in 8, welcome in 7.

"Tried live" means a session card or a stored result shows it worked in Discord in December 2026.

## The 48 features

| Feature | What it does | Used | Tried live | Unfinished | Verdict |
|---|---|---|---|---|---|
| AI Platform | Answers in chat, staff switch and rules | 24 people answered, 14 in December | yes | policy screens per channel and role are partly old | **keep** |
| Administration | Staff menu for the bot itself | not measured | partly | – | **merge** with Diagnostics |
| Diagnostics | Bot health and latency | not measured | partly | – | **merge** into Administration |
| Server Logging | Posts what happens in the server | 8 servers on | yes | label for automod deletions (`OQ-SUPERBOT-LIVE-PICKS` B) | **keep** |
| Server Management | Front door for staff tools | not measured | yes | – | **keep** |
| Settings Manager | Change every setting | 17 servers, 404 changes | yes | no search | **keep** |
| UX Lab | Gallery of screen examples | not measured | no | – | **hide**: for builders only |
| Community | Front door for community features | not measured | yes | – | **keep** |
| Community Spotlight | Shows leaders and level-ups | not measured | opened | shows what Leaderboard shows | **merge** into Leaderboard |
| Event sign-ups | Who joins an event | 2 posts, test server | yes | reminders | **keep** |
| Server Counters | Channels that show the member count | 2 servers | no | – | **keep** |
| Support Tickets | Private help channels | 6 servers set up, 4 tickets | yes | several kinds of ticket | **keep** |
| Welcome | Greets members, gives a first role | 7 servers on | no | never seen with a real joiner | **keep**, test |
| Economy | Daily coins, work, shop | 14 people ever, 3 in 90 days on daily | yes | few things worth buying | **keep** |
| Inventory | Shows items, nothing else | 2 people | opened | cannot use, sell or give an item | **merge** into the character and mining bag |
| Mining | Dig, craft, gear, market | 6 people, 4 in 30 days | yes | balance never tested by a group | **keep** |
| Treasury | Shared pot of coins | 1 server, 1 payment in 90 days | opened | – | **merge** into Economy |
| Adventures | Stories to play together | 7 played, test server, 2 people | yes | one story; pictures; AI storyteller (Q-0279) | **finish** |
| BTD6 Assistant | Bloons facts and answers | 43 people asked; 97 answers to 6 people in December | yes | parts of the data not decoded | **keep** |
| Blackjack | Card game for coins | at least 3 people in 90 days | played | split and insurance | **merge** into Casino's menu |
| Casino | Poker with a group | not measured | no | custom raise; never seen with a group | **merge** with Blackjack, test |
| Chicken Farm | Eggs that grow while you are away | 2 people | played | double click can count twice | **finish**: fix that |
| Counting | Count together in a channel | 4 servers | yes | – | **keep** |
| Creatures | Catch and battle | 3 people | played | – | **keep** |
| Deathmatch | Duels, same fight engine as adventures | 6 people | yes | balance only simulated | **finish**: staffs, bows, robes |
| Fishing | Catch fish, gear, places | 3 people | played | – | **keep** |
| Games | Front door for games | not measured | yes | – | **keep** |
| Project Moon | Limbus Company facts | 3 AI answers or refusals, 2 people | no | two of three games missing | **hide** from the front page, build no more |
| Quiz | Alone, duel, group, planned | 4 people, 36 group quizzes | yes | a server's own questions | **keep** |
| Rock Paper Scissors | Quick play and tournaments | 2 people in 90 days | played | tournament never seen with a group | **keep** |
| Word Chain | Limits a channel to a chain of words | 2 servers | yes | – | **keep** |
| Channels | Make, remove and restrict channels | not measured | no | slowmode, topic | **keep** |
| Roles | Role menus and automatic roles | 12 menus in 6 servers, 35 picks | yes | web page to build menus, not built | **keep** |
| Automod | Spam, links, capitals, mentions | 8 servers on | yes | – | **keep** |
| Cleanup | Banned words, tidy a channel | rules in 8 servers | yes | – | **keep** |
| Giveaways & Prizes | Giveaways and proof of a win | 7 giveaways in 3 servers | yes | – | **keep** |
| Image moderation | Scans pictures | 1 server on | no | left off at the owner's request | **hide** until asked for |
| Moderation | Warn, time out, ban | 207 log lines in 6 servers | yes | temporary ban | **keep** |
| Server Security | Raid and new-account check | 3 servers on | no | never seen in a real raid | **keep**, test |
| Karma | Thank a member | 2 people | opened | – | **keep** |
| Leaderboard | All rankings in one screen | scores of 182 people | yes | steps 2 to 4 of its plan | **finish** one step at a time |
| XP & Levels | Points for talking, levels | 182 people, 16 servers | yes | no-XP channels | **keep** |
| 420 | Small joke panel | not measured | opened | – | **merge** into Utility |
| General | General commands | not measured | opened | overlaps Utility | **merge** into Utility |
| Help | Finds every command | not measured | yes | – | **keep** |
| Speech styles | Pirate, gangster, uwu | 4 servers changed it | yes | pause or end when switched off (`LIVE-PICKS` F) | **keep** |
| Swear jar | Counts swearing | 3 people, 2 servers | yes | – | **keep** |
| Utility | Poll, reminder, avatar, server info | not measured | partly | – | **keep** |

**Count:** 32 keep, 4 finish, 9 merge, 3 hide. "Merge" and "hide" are proposals: nothing was changed.

## What the table says

1. **Building went faster than using.** The games got most of the December work and reach a handful of people.
2. **Nobody new has tested it.** Welcome, security, poker, tournaments and a brand-new server were never seen live.
3. **We cannot see what people use.** Without counting commands, the next stock-take has the same gaps.

## Code that makes work slow or risky

`disbot/` is 285,000 lines in 1,051 files; the tests are another 270,000. 37 files are over 800 lines. Nothing was
changed. Size: S is part of a session, M one session, L several.

| # | Part | Why it hurts | Proposal | Size | Payoff |
|---|---|---|---|---|---|
| 1 | `core/runtime/ai/natural_language_stage.py`, one function of 1,030 lines | Every AI message passes through it, and it changed most of all files since 16 December (16 times) | Cut `process` into named steps, behaviour unchanged, tests first | M | high |
| 2 | `services/btd6_context_service.py`, 6,052 lines | Changed 82 times since June; hard to read in one go | Split per kind of question behind the same entry point | L | high |
| 3 | The test run, 6 to 7.5 minutes of every check | Every merge waits for it, and there were about 80 in four days | Split them over several machines; they already use every core of one. The tests with a real database stay together | S | high |
| 4 | `utils/db/__init__.py`, `settings_keys/__init__.py`, `subsystem_registry.py` | Every new feature edits these same files, so two sessions collide | One small file per feature, collected automatically | M | medium |
| 5 | `services/btd6_data_service.py` (3,498) and `ai_tools.py` (2,796) | Second and third most changed | Split after number 2, the same way | M | medium |
| 6 | `bot1.py`, `main` of 474 lines | A mistake there stops the whole bot | Move the start-up steps into named functions | S | medium |
| 7 | `views/setup/essential_setup.py` (3,255) beside the older `wizard.py` and `final_review.py` | Two set-up routes to keep alive | Remove the old route after the new-server test | M | medium |
| 8 | `services/diagnostic_embeds.py` (2,581), `server_logging.py` (2,094) | Large but calm | Leave alone | – | low |

## The paper

- **Plans:** 219 files in `docs/planning/`, 104 marked `plan`. 94 were moved to
  [`docs/archive/planning/`](../archive/planning/README.md) and marked historical; 19 plans are left.
- **Finished but not moved:** the files the bot or the websites name in their source, because editing that source
  restarts them. They are listed in [`planning/README.md`](../planning/README.md).
- **Ideas:** 226 files are marked open. About 40 are about the reconciliation routine, which last ran on
  2026-08-10. They were counted, not judged one by one.
- **Library updates:** 13 dependabot pull requests are open, the oldest from 2026-08-10. #2469 fails its checks.
