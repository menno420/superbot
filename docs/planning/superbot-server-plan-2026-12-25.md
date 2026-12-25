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

In the control panel (`dashboard/`), chosen by the owner on 2026-12-25 as item 2 of the list.

- See the channels of the server, click one, choose which features work there.
- Ready-made types such as mine, arena and Bloons fill it in with one click. Channels made by members could use the
  same types later.
- The bot side exists: `/control/routing` in `disbot/control_api.py` takes a server, a category or a channel, and
  `disbot/services/cog_routing_profiles.py` has a few ready-made sets. The website only sends the whole server
  (`dashboard/app.py`). Show what a channel takes over from its category or the server.
- The AI has its own choice per channel and is not part of routing. Say so on the page, or offer it there too.
- The demo server needs the page as well.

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
