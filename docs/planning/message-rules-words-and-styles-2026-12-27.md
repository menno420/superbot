# Message rules: ready-made sets, word lists by AI, translation and styles

> **Status:** `plan` · 27 December 2026 · Direction from the owner (Q-0290). Nothing here is built. The next session first
> finds out what is possible and shows a picture. Source code and merged PRs win.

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

## To find out first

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

AI costs and model choice: [AI routing and budget](ai-routing-and-budget-2026-12-27.md). Another session works on that code
(#2733, #2734, #2735, #2740), so agree on the seam and do not change it there.
