# Message rules: ready-made sets, word lists by AI, translation and styles

> **Status:** `plan` · 27 December 2026 · Direction from the owner (Q-0290). Investigated the same evening: the map and
> the recommendation are below. He said yes to the picture and to steps 1 and 2
> on 27 December. Both are built, and step 3 on 28 December. Source code and merged PRs win.

## His words

"improving the customization of the automod, cleanup, message deletion/editing, possibly live transation. Think about all other
things that are related to this. I want the next session to find out what is possible, what we already have, how it's divided in
the code and how much of it we can further centralize and re-use across the bot."

- **Ready-made sets:** "We should offer multiple different presets for the automod and message delete features."
- **Word lists by AI:** "a function that lets AI create them based on a short prompt, like "german cursewords" or "Words that
  rhyme with "hair"". So the AI can come up with a list of words to use in the automod, making it easy to set these things for
  different channels."
- **For fun, without a warning:** "so people can also use it to play around and just let certain messages containing certain words
  or letters just not get send. but that doesn't mean it needs to count towards someones warning count etc."
- **Translation:** "through a cheap AI aswell, in a channel where it's enabled, we could set it so that someones message gets
  re-sent through the bot like we already do with the uwulock cog. so we could re-use that as well for the translations."
- **Uwulock:** "improve the uwu lock even more to include languages like pig latin."

## What is there (read in the code on 27 December, a start and not the whole list)

| What | Where | What is missing for these wishes |
|---|---|---|
| Order in which a message is looked at: automod 5, blocked words 10, counting 15, word chain 20, pictures 25, XP 30, swear jar 35, RPS 40, uwulock 45, 420 50, AI correction 55, AI answer 70, BTD6 80. Bots and webhooks are ignored, edits go through too | `disbot/core/runtime/message_pipeline.py` and each `*_STAGE_ORDER` | |
| Nine filters, on or off per channel and category | `disbot/services/message_filters.py` | A fixed list in code. A server can not add one |
| Own action and numbers per channel; removing without a warning exists (`remove`) | `disbot/services/filter_places.py`, `filter_actions.py` | |
| Blocked words | table `prohibited_words`, `disbot/services/prohibited_words_service.py` | **One list per server.** Several named lists, each with own channels and action, do not exist. Every word added is its own line in the log and history, so a list of 50 needs one write |
| Matching words, also when disguised | `disbot/utils/text_obfuscation.py` | Used by blocked words, history cleanup and the swear jar. 420 has its own pattern. Letters are refused on purpose when they match nearly everything (`WordTooBroadError`) |
| Ready-made sets, for cleanup of commands only | `disbot/services/cleanup_levels.py`, `cleanup_profiles.py` | None for the filters |
| Repost under the member's name | `disbot/cogs/uwulock/relay.py` | Lives in the uwulock cog and is tied to its service. `cogs/logging_cog.py` skips those deletes through `uwulock_service.was_relayed`. Not for attachments, stickers, polls and forwards |
| Speaking styles: UwU, Pirate, Gangster, three strengths | `disbot/utils/speech_styles.py`, `speech_engine.py` | One place to add a style. Pig Latin needs no AI |
| AI calls by task | `AITask` in `disbot/core/runtime/ai/contracts.py`, `services/ai_gateway.py` | No task for making a word list or translating |

"Cleanup" means three things in the code: blocked words, removing commands after a few seconds, and `!cleanuphistory`.
`core/runtime/cleanup_registry.py` is a fourth and has nothing to do with messages.

## Questions this started with (answered below)

1. **One system or two.** Q-0287 agreed reply packs: words, what the bot does, how often, where. These lists have the same shape.
   He also said there that removing stays with the filters, so nobody switches protection off with a fun pack. Propose how
   lists can be shared while that line stays.
2. **Editing a message.** A bot can not change someone else's message. It can remove it and repost it, as uwulock does. So "swap
   the word" would be an action next to warn, remove and staff.
3. **Discord's own AutoMod.** It can stop a message before it is sent, which a bot can not. The bot does not use it yet. Look up
   the present limits on rules and words, the permission it needs, and whether per channel fits.
4. **What a repost loses or breaks:** replies, attachments, editing and deleting afterwards, threads and forums, XP, the staff
   log, reactions, a filter that should see the new text, and uwulock and translation at once.
5. **Translation:** every message in such a channel goes to an AI company. Work out what members are told, who may switch it on,
   the cost per 1,000 messages, a daily limit, what happens when the limit or the AI is gone (the message stays as written), and
   whether the original stays readable.
6. **A list by AI:** the AI proposes, a person sees the words, changes them and saves. It never saves by itself. Also what it would
   have caught in a try-out, so "words that rhyme with hair" does not remove half a channel.
7. **Undo and history** (`change_history`) for lists and sets; Discord and website both; teardown when the bot leaves.

## The map (read in the code at `a380946ea`, 27 December, evening)

Corrections to the table above: `!cleanuphistory` in `prohibited` mode only did the exact pass (repaired in step 1), so it missed disguised words that the
live filter removes when strict matching is on. Counting, word chain and refused commands remove messages too.

**Who removes a message**

| Who | How | Shares |
|---|---|---|
| The message filters and blocked words | `filter_actions.act` | action per place, line for the member, staff note, history |
| Counting, word chain, refused commands | straight to `moderation_service.auto_delete` | history and log; each has its own line for the member, or none |
| Pictures | `cogs/image_moderation/listener.py`, also through `filter_actions.act` | the same, but always removes and warns; only on or off per place |
| `!cleanuphistory`, sweep after a kick or ban | `history_cleanup.apply_history_cleanup_plan`, one by one | the word pattern, exact pass only |
| `!clear` | `channel.purge` in `cogs/utility_cog.py` | nothing |
| Uwulock | `cogs/uwulock/relay.py`, repost first, delete second | nothing; the log skips it through `uwulock_service.was_relayed` |

**Built more than once**

| What | Where | Becomes |
|---|---|---|
| A list of words | `prohibited_words` (table), swear jar (built-in list plus a text setting of 50), 420 (a pattern in code) | named lists |
| Matching a list | three functions in `text_obfuscation.py`, a loop per word in each | one compiled matcher per list |
| "Is this a command?" | `is_bot_command`, `word_filter.text_to_check`, `Cleanup.command_pattern`, `_extract_command_name`, counting, chain, BTD6 | one function |
| Text to leave alone (links, code, mentions) | `speech_engine.PROTECTED`, `swearjar_service._IGNORED_SPANS` | one list of spans |
| "Not again within N seconds" | `filter_actions._Once`, 420 cooldown, `RelayBudget` | one small limiter |

**Speed comes first.** Matching runs in the same process as everything else, so the bot waits for it. Measured on the owner's laptop
(Python 3.13, one message of 24 words, made-up words):

| Words in the list | Exact, as now | Strict, as now | Swear jar | Exact, one pattern for the list |
|---|---|---|---|---|
| 20 | 0.04 ms | 0.7 ms | 0.6 ms | 0.02 ms |
| 100 | 0.3 ms | 2.7 ms | 2.2 ms | 0.06 ms |
| 300 | 0.8 ms | 10 ms | 6.6 ms | 0.15 ms |
| 1,000 | 3.1 ms | **290 ms** | **400 ms** | 0.56 ms |

Long lists overflow the pattern caches, so every pattern is built again for every message. One pattern per list, built when the list
changes, has to come before lists by AI.

**Built (step 1):** `text_obfuscation.WordMatcher` first looks, almost for free, which words can be in a message, and tries the exact
patterns only for those. With 1,000 words: exact 0.2 ms, strict 1.1 ms, swear jar 1.1 ms. Same answers as before in 18,124 random
cases. 
Reposting is `disbot/services/message_repost.py`; `is_bot_command` in the message pipeline is the one check for a command.

## What is possible

- **Removing without a warning, per channel:** exists (`remove`). Only named lists are missing.
- **Letters:** refused today because they match nearly everything. Allowed only in a list that works in chosen channels.
- **Stopping a message before it is sent:** only Discord's AutoMod. From [its documentation](https://docs.discord.com/developers/resources/auto-moderation)
  on 27 December 2026: 6 keyword rules per server, for all bots and staff together; 1,000 words of 60 characters per rule; at most 50
  skipped channels and 20 skipped roles; no "only in these channels" and no categories. The bot needs Manage Server. Blocking can
  go without a timeout or a mark. Members with Administrator or Manage Server
  [are never filtered](https://support.discord.com/hc/articles/4421269296535). So it fits a list for the whole server, not a
  fun list in one channel. An extra per list, later.
- **Editing somebody's message:** impossible. Remove and repost is possible, so "swap the word" can become an action.

**What a repost loses:** the member can not edit or delete it; no attachments, stickers, polls or forwards (those stay as written);
a reply becomes a link; reactions on the original go. The filters looked at the original, not at the new text. XP is given already.

## Recommendation

**One system for the words, two for what happens.** A named list holds only a name and words. Automatic filters use a list to remove;
reply packs, the swear jar and 420 use a list to react or count, and never remove. So a list is shared, and nobody switches
protection off with a fun pack. A list says where it is used, and warns before a change that makes a filter weaker.

- Every list is one line on the filters page and in `!automod`, next to the other filters, with the same Filter / Allow / Same as
  server, action and line for the member. Today's list becomes the first one, "Blocked words", and keeps every choice.
- A new list starts off for the server, with "only removes".
- A whole list is one write, and one line in the log and history with Undo.
- **Ready-made sets:** Relaxed, Normal, Strict. They set the server's filters, actions and numbers; never lists, channels or
  pictures. The page shows what changes before saving.
- **A list by AI:** at most 100 words come back; a person removes, adds and saves. The try-out reads recent messages in one channel
  that the person can read, shows counts, and keeps nothing.
- **Repost** moves out of uwulock into one service, with the mark for the log. Uwulock keeps its rules. A lock wins from translation.
- **Translation:** an administrator switches it on per channel. The bot posts and pins what happens to messages. The repost has the
  translation, with the original small below it. 500 messages per server per day to start. Limit reached, AI gone, too long, or
  already in that language: the message stays as written. The translated text goes through the word filters before it is posted.
  A member can remove their own repost and can opt out.

**Cost, estimated and not measured.** 200 tokens in and 30 out per message, 300 in and 500 out per list. Prices from the
[AI plan](ai-routing-and-budget-2026-12-27.md) for `gpt-6-luna` ($0.10 / $0.50 per million): about **$0.035 per 1,000 messages** and
$0.0003 per list. The full limit every day is about $0.50 per server per month. On `claude-haiku-4-5` ($1 / $5) it is ten times
that. Do not build on `gpt-4o-mini`: it stops on 14 January 2027. The AI steps use the routing of #2740 once it is merged.

## Order, each step its own small pull request

1. Shared parts, nothing visible: one matcher per list, repost out of uwulock, one command check. `!cleanuphistory` also finds disguised words.
2. Pig Latin. Steps 1 and 2 were merged on 2026-12-27 and seen live on the test server: a disguised blocked word removed (also from a
   locked member), a normal message left alone, a lock of 2 minutes that ended by itself, link and code kept, `!cleanuphistory`
   finding only the disguised word, no reposts in the server log. The speed was only measured. On 2026-12-28 the command became
   `speechlock`; `uwulock` stays as typed alias and as the inner name (settings, table, stage).
3. **Built on 2026-12-28.** Named lists with own channels and action, letters, history and undo, teardown: `services/word_lists.py`,
   table `word_lists`. A list is a filter with the key `list:<id>`. At most 10 lists of 500 words. A spaced-out word next to
   other words ("such a b a d") was closed separately, as BUG-0042 (#2762). Seen live the same day on two test servers: made,
   changed, switched on in one channel and deleted, from Discord and from the website; listed words removed there and left alone
   in another channel; the list's own line for the member; Undo of a delete with its words and channel. Only tests show: two
   lists that catch the same message, warn and staff only for a list, single letters, the limits, `!cleanuphistory` with a list.
4. **Lists built on 2026-12-28** after his yes: `services/ready_word_lists.py`, copied into a list of the server's own, so nothing new
   is stored. Seen live the same day on two test servers, from the website and Discord: a list added, off at first, on, a swear word
   removed, "Ik ga even douchen, Dick komt ook" left alone, deleted. The sets for the filters (Relaxed, Normal, Strict) are not built and wait for a yes.
5. Lists by AI, with the try-out. Stand-in answer until the owner agrees to the cost.
6. Translation. The same.
7. Reply packs on the same lists (Q-0287), "swap the word", and Discord's own block as an extra.

AI costs and model choice: [AI routing and budget](ai-routing-and-budget-2026-12-27.md). Another session works on that code
(#2733, #2734, #2735, #2740), so agree on the seam and do not change it there.
