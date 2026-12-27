# SuperBot's own server: plan

> **Status:** `plan` — owner-directed on 2026-12-25 (Q-0284). Step 1, the start, is built
> ([how it works](../subsystems/new-member-start.md)); the rest is not, except where a row says it exists. The order of work is only in [`NEXT-TASKS.md`](../NEXT-TASKS.md). Source code and merged PRs win.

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
| 0–1 | A welcome picture with their name and one button: **Begin your adventure** | both exist |
| 1–3 | All characters side by side; press one to see yourself as it, then choose. **Choosing gives the Adventurer role, which opens the server** | exists |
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

## The start, in detail

Decided on 2026-12-25 by the session that builds it. Every choice can be changed later.

**Who sees what.** A newcomer sees the start channel and the channels that stay visible. Everything on the list
"opens after choosing" is closed to @everyone and open to the chosen role. All other channels are left alone, so
private staff channels stay private.

**What staff do** (administrators): `!startsetup`, or the button on `!welcome`.

1. Choose the start channel, the role (or let the bot make one), the channels that stay visible and what opens after
   choosing. A category stands for the channels in it; a button takes everything newcomers can see now. Choosing
   changes nothing on the server.
2. **Preview** lists each channel with what changes in it, what a newcomer will see, how many members and bots would lose
   channels, and what is wrong.
3. One button gives those members the role first and then changes the channels. The other changes the channels without
   it, and says how many lose them.
4. **Undo** shows what it restores and asks first.

**What changes in a channel.** Only *View Channel*: off for @everyone, on for the role, and on for the bot where it would
lock itself out. Categories are never changed, only the channels in them. A channel made later is therefore open to
newcomers until staff add it; the page names every channel a newcomer sees.

**What is stored** (migration 134):

| Table | One row per | Holds |
|---|---|---|
| `adventurer_start` | server | the choices, whether it is on, where the start message is |
| `adventurer_start_channels` | changed channel | its exact permissions before the first change |
| `adventurers` | member and server | that they chose, and when. A later reward is given on this row, so once |

**The order of a change**, chosen so that nobody is ever locked out halfway: check again that nothing changed since the
preview, give the role, post the start message, then the channels one by one. In each channel the role is let in before
@everyone is let out. The earlier permissions are saved before the first write to that channel.

**What a newcomer sees.** Press **Begin your adventure**: privately all characters, press one to look, **All characters**
goes back. The green button chooses it and gives the role. Staying the Wanderer, or the character somebody already had,
is free and counts.

| When | What happens |
|---|---|
| Pressed again | says who they are, and gives the role back if it was lost |
| Left and came back | the role returns on joining; nobody chooses twice |
| The role cannot be given | the choice is kept, the member hears that staff must look, and a new press tries again |
| The bot restarts | the button keeps working. A half-finished change goes on with a new preview |
| Some members do not get the role | no channel is changed, and staff see why |
| Discord refuses a channel | the others go on; staff see which, and can try again or undo |
| The start is off | the button says so |

**Undo** puts *View Channel* back to what it was, in the order that keeps people in. Other permissions changed by hand in
the meantime stay. A channel whose *View Channel* was changed by hand afterwards is left alone and named, because opening
it could show something staff had closed. The start message goes; the role and the choices stay, and open nothing.

**Checked beforehand:** the bot may manage roles and channels, its role is above the chosen one, it can see and edit every
channel on the list; the role gives no staff rights, is not managed by another bot, not the entry role, and not one that
time or level takes away; the start channel can be seen by newcomers.

**With the welcome messages.** Both keep working. The entry role comes on joining and opens nothing by itself; if it does
open a listed channel, the preview says so. The welcome message gets the same button when the start is on. The minimum
account age of the welcome settings does not apply to the button: pressing it is something a person does.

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

1. **The start:** button, character, role, channels opening. Built on 2026-12-25.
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
