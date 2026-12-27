# Filters per channel, then reply packs

> **Status:** `plan` · 27 December 2026 · Direction from the owner (Q-0287). Part 1 is built (#2728);
> part 2 is agreed and comes next. Source code and merged PRs win.

## Part 1: automatic moderation that is easy to set, per channel

**His words.** "The current settings for the automod are not very intuitive, for example it's not that easy to select which
types of moderation you want enabled per channel, ie. Different overrides over server policy." The next session works on it
"and test it untill it's perfect". Earlier the same day: "People should not have to look in multiple places to enable or
change something."

**What it is today** (read in the code at `640df1c2`)

| Found | Where |
|---|---|
| One policy for the whole server: six filters, six numbers | `services/automod_config.py` |
| A channel is filtered completely or skipped completely. No choice per filter, none for a category | `exempt_channel_ids`, `_is_exempt` in `services/automod_service.py` |
| A thread in a skipped channel is still filtered: the check compares the id of the thread | the same `_is_exempt`; the picture filter does the same |
| Staff are filtered and warned like everybody, unless their role is on the skip list | the same |
| An edited message is not looked at again by these filters; the word filter does do that | `cogs/automod/listener.py`, `cogs/cleanup_cog.py` |
| Every hit does the same: delete and warn, and warnings lead to a timeout | `_act` in `cogs/automod/listener.py` |
| Blocked words live in another feature (Cleanup), pictures in a third, each with its own way to skip a channel or none. Blocked words can't be set on the website | `cogs/cleanup/word_filter.py`, `services/image_moderation_config.py` |
| The Channels page leaves protection out and says that it is always on in every channel | `PROTECTION` in `services/command_routing.py`, `dashboard/templates/channels.html` |

**A rule that needs a careful reading.** On 25 December he set: "Protection stays on everywhere, and nobody can switch it off
for one channel by accident." An override on purpose fits that; a silent one does not. So a choice for one channel says what
it switches off, stays visible in the overview of the server, and never comes along with a channel type.

**What was chosen** (he said yes to the picture of the page on 27 December). Words and pictures are on the same page. A
filter removes and warns, only removes, or only tells staff, for the whole server. The filters that look across channels do
not count a channel where they are off. Staff are left alone on servers that start now; others keep what they had.

**Links to the server itself.** Asked whether they may stay, he said: "I think you should be able to make that decision as
server owner, so you can choose to have your own link allowed in a channel so people can share it from there." So there is a
line "Links to this server" (`own_invites`) under Invite links, for each channel. It stays filtered until somebody allows it.
The bot asks Discord where a link leads (`disbot/services/own_invites.py`); in doubt it counts as another server's.

How it works: `disbot/services/message_filters.py` and "The filters page" in [`dashboard/README.md`](../../dashboard/README.md).

## What is left of part 1

The owner tried the page on 27 December. Built from it: Filter, Allow and Same as server (#2732), clearer sentences and search
(#2732, #2736), links to the server itself (#2737). Not done yet:

1. **The staff log shows builder's words**, such as "auto_delete:automod.invite_link" and a mutation id. The member's history has
   plain words already (`moderation_helpers.py`).
2. **One filter has three names:** "Caps" on the page, "Stop shouting" in the website's setup, "ALL-CAPS shouting" in Discord's setup
   (`essential_setup.py`, which PR #2729 of another session changes too).
3. **`!automod` changes only where a filter works.** What it does, the numbers and staff are behind "Change settings". The text on the
   `!cleanup` screen is from before the filters page.
4. **A choice for a deleted channel stays in the database**, unseen. The test server has one: invite links allowed for channel
   1586722515324112978.
5. **Two questions for him**, one at a time. Should actions or numbers differ per channel? Advice: not yet, ask what he misses first.
   May a server change or switch off the line that tells a member why? Advice: wait until somebody asks.

**Only tested, not seen live:** links to the server itself in a real channel; nobody warned for a message that the bot could not remove;
the new words in `!automod`; the line in a server's log when the bot's owner changes something (#2738); the picture filter (only
after his yes, it sends pictures to OpenAI); "Channels the filters skip" turning into choices; a forum and a voice channel; the
staff default on a server that starts now; the channel in the staff log's card; the page on a phone while signed in.

## Part 2: reply packs (agreed, after part 1)

**His words.** "The swear jar and the 420 cog have too much in common. I think we should follow our rule, if more than one
thing uses something we turn it into a system." And: "people can have multiple presets enabled as to what the bot can reply to
and with what kind of reply. And the severity. Like some words may even trigger an AI response etc. And the emount of image
moderation and reviewability etc."

He said yes to this shape:

1. One system. A pack is a set of words, what the bot does, how often, and in which channels. Several can be on at once:
   Swear jar, 420, My own words. Counts and choices that exist stay.
2. Per pack: an emoji, a short line, an AI reply with a daily limit, or counting with a fine.
3. Removing messages stays with Automatic filters, so nobody switches protection off with a fun pack.
4. The picture filter gets levels: off, only tell staff, hide until staff decide, remove at once.
5. Setup gets an optional step, "Games, fun and quirks": choose packs, then where.
