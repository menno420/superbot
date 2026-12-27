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
(#2732, #2736), links to the server itself (#2737). Built after his yes to a picture on the evening of 27 December:

1. **The staff log in plain words**, in seven colored categories (`disbot/services/change_words.py`). His words: "make the logs look
   better and easier to read", "divide certain log actions into colored categories". Names of settings come from the control panel
   through `scripts/export_dashboard_data.py`.
2. **One name for one filter:** Caps, on the website, in both setups and in the log.
3. **`!automod` changes what a filter does, its numbers and whether staff are left alone.** The `!cleanup` screen sends people there.
4. **Choices for a deleted channel go**, at once or at the next start of the bot. A server the bot can not see is left alone.

**His answers to the two open questions** (27 December):

- **Actions and numbers per channel: yes, both**, against the advice to wait. Built after his yes to a picture: a channel or category
  has its own action and numbers (`disbot/services/filter_places.py`, table `filter_place_values`). Spam across channels and Repeated
  messages look at all channels together, so they have only their own action there.
- **The line that tells a member why: a server may change it per filter, and switch it off** (`tell_member`, `*_text`). It is the same
  in the whole server.

**Seen live on 27 December, with the test account:** a link to the server itself stays where it is allowed and goes where it is not;
a link to another server goes, also next to an own link; in the chat of a voice channel too; nobody is warned for a message that
the bot could not remove; the words in `!automod`; the channel on the card in the staff log.

Later that evening also: a forum; "Channels the filters skip" turning into choices; the cards of the staff log; the choices of a
deleted channel going away. And from the last part: another percentage and another action for Caps in one channel, while the same
message stays in a channel that follows the server, without a warning; the own line for the member; the switch that turns that line
off; `!automod` naming the channel with own rules.

**Only tested, not seen live:** the line in the log of a server of others when the bot's owner changes something (#2738); the staff
default on a server that starts now; the page on a phone while signed in; the picture filter (only after his yes, it sends pictures
to OpenAI).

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
