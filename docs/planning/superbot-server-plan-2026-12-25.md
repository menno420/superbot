# SuperBot's own server: plan

> **Status:** `plan` — owner-directed on 2026-12-25 (Q-0284). Nothing in it is built yet, except where a row says it
> exists. The order of work is only in [`NEXT-TASKS.md`](../NEXT-TASKS.md). Source code and merged PRs win.

## Goal

A real server run by SuperBot, **open for everyone**: "something like an in discord RPG world where people can grow and
compete with each other", special enough to show what the bot can do. It is a new server, next to SuperBot Test (friends)
and SuperBot Admin (monitoring). Why now: the games were built faster than they were used
([stock-take](../audits/stock-take-2026-12-24.md)), and no server is built around them.

## Chosen by the owner

1. One RPG world. A new member becomes an adventurer; there is no menu of interests.
2. Before choosing a character, a member sees only the rules, the tavern chat and the start button. The rest opens
   after choosing.
3. The start is built first.

## The first ten minutes

| Minute | What the new member sees | Today |
|---|---|---|
| 0–1 | A welcome picture with their name and one button: **Begin your adventure** | the picture exists, the button does not |
| 1–3 | All characters side by side; press one to see yourself as it, then choose. **Choosing gives the Adventurer role, which opens the server** | the choice exists (`disbot/views/mining/character_choice.py`), the role does not |
| 3–7 | A short story alone: 4 or 5 choices, one roll, one easy fight | adventures exist, a story this short does not |
| 7–8 | First reward: a few coins and a starter pickaxe | new |
| 8–10 | A short hello in the tavern and three first quests | new; the bot has no quests |

First quests: dig up a first ore, catch a first fish, do one thing with another player. The third stays open without a
time limit, because a quiet server may have nobody to play with. A weekly game night helps.

Rules for the start:

- Private to the member, so ten people at once do not fill a channel.
- It cannot be failed: who loses the first fight still gets the reward.
- The story is a written one. It costs nothing of the AI budget and is the same for everybody.
- Who stops halfway goes on from there, also after a restart of the bot.
- The reward is given once per member per server, also after leaving and coming back.
- Choosing to stay the Wanderer counts as choosing.
- The role opens the server, not the story: nobody has to finish the story to get in.

## Channels to open with

| Place | For | What the bot does there |
|---|---|---|
| **Before choosing** | | |
| Rules | rules, and how prizes work | nothing |
| Start here | the button | only the start |
| Tavern | chat | no game commands |
| **After choosing** | | |
| Quest board | news, contests, giveaways, weekly winners | the bot posts, members read |
| The mine | mining and crafting | mining |
| The wilds | fishing, creatures, farm | those three |
| The arena | duels, Rock Paper Scissors, tournaments | those games |
| Adventures | a thread per adventure | adventures |
| Monkey outpost | Bloons | Bloons and AI chat |
| Playground | playing around with the bot | nearly everything |

Plus private channels for staff and for logs. Start with these: many quiet channels make a server look empty.
Features can already be switched per channel and category (`disbot/services/command_routing.py`); a thread follows its
parent channel.

The tavern is the only place where a stranger can write before choosing. Spam protection, no links from newcomers and
slow mode belong there from the first day.

## The Channels page

In the control panel (`dashboard/`), chosen by the owner on 2026-12-25. **Built the same day**; how it works is in
[`dashboard/README.md`](../../dashboard/README.md#the-channels-page), the design below says why.

- See the channels of the server, click one, choose which features work there.
- Ready-made types such as mine, arena and Bloons fill it in with one click. Channels made by members could use the
  same types later.

### Design of the Channels page

**Where.** `/admin/{server}/channels` and `/demo/channels`, opened from the server page. Categories with their channels
on one side, the chosen one on the other; on a phone the choice replaces the list.

**What it says about a place.** One line with what works there. Then every feature with *On* or *Off* and where that
comes from: chosen here, its category, the server, or nobody (so it is on). A feature can also be off because one it
needs is off (mining needs coins). The page also says when the bot can not write in a channel, or when commands are not
allowed there by the older command access setting, because then nothing on this page helps.

**What can be chosen.** On, Off, or *same as* the level above. The third one removes the choice, which the bot could not
do before: `command_routing.set_place` does it for several features in one transaction, with one audit line instead of one
per feature. It returns what was chosen before.

**What can not be switched off here.** Help, Settings, Administration and AI (as before), and protection: moderation,
filters, cleanup, raid protection, picture filter and the log. The bot refuses it for a channel or a category; the page
does not offer it. A choice somebody already made in Discord stays, is shown, and can be removed. Things that work for
the server and not for a channel (welcome, roles, member counts, building tools) are left out.

**Types** live in the bot (`disbot/services/channel_types.py`), so channels made by members can use them later. A type
chooses on or off for every game, the coins, Bloons, Project Moon, the leaderboards and the fun commands. It leaves
levels, thank-you points, tickets, giveaways and sign-ups alone: those have buttons that must keep working.

| Type | On |
|---|---|
| Mine | mining and characters, coins, leaderboards |
| Wilds | fishing, creatures, farm, coins, leaderboards |
| Arena | duels, Rock Paper Scissors, card games, coins, leaderboards |
| Adventures | adventures, coins, leaderboards |
| Bloons | Bloons, leaderboards |
| Chat only | nothing from this list |
| Everything | all of it, also what is off for the whole server |

Characters are part of Mining in the bot, so `!character` works in the Mine and not in the Arena. Elsewhere the bot says
where it does work. A character's gear still counts in every fight.

Choosing a type first shows what turns on and off. Afterwards *Put back what was here before* returns the earlier
choices; the browser remembers them for that channel.

**AI answers** have their own choice per place (`ai_policy_mutation`). That path checks the administrator, so the page
offers it, apart from the features. A type never changes it.

**One decision.** The bot decides. The page works out the same answer in the browser to preview a type and to run the
demo; a test compares both on random choices.

Later for the websites: a place for the new giveaway options once they are built, and the new server on the front page
when there are real pictures and an invite link.

## Order

1. **The start:** button, character, role, channels opening. Try it in SuperBot Test, before the new server exists.
2. **Quests:** a general quest system, with the three first quests and the short story as its first use. Daily quests, a
   weekly boss and seasons can use it later.
3. **Roles** for mining rank and the other games. Roles for XP and time exist.
4. **Mining refresh:** the menu has the new picture, the screen where you dig is still a map in text
   (`disbot/views/mining/grid_mine_view.py`). Then look at the other games the same way.

Built at the same time in its own session: giveaway requirements, chances that remember earlier wins and losses, and
contests such as most battles won.

## Before the doors open to everyone

- Rules and a few trusted moderators.
- Raid protection, tried out: it was never seen in a real raid.
- Limits on what the AI and pictures may cost: on 2026-12-25 one test server used 1,459 of its 1,500 daily units for
  pictures.
- Something against second accounts and XP spam, because prizes attract both.
- Real prizes: free entry, never paid with coins.

## Not decided

- What the bot should do for Minecraft. It has no commands for it. A channel comes when people ask.
- The further ideas: [`superbot-server-ideas-2026-12-25.md`](../ideas/superbot-server-ideas-2026-12-25.md).
