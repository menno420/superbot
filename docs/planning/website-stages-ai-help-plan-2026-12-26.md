# Website, changelog, feature stages and trustworthy AI help

> **Status:** `plan` · Talked through with the owner on 26 December 2026 (Q-0286). Steps 1–7 have implementations. Acceptance varies by outcome.
> What comes next is in "The order he chose on 27 December" (Q-0289).

Extends [SuperBot Awareness](superbot-awareness-2026-12-26.md). That plan decides what a person may do in a place; this
one adds one card per feature, honest stages, one changelog, a clearer control panel and the places where AI may help.
Where both speak about setup or command advice, the technical rules of the awareness plan hold.

## The order he chose on 27 December

**28 December clarification.** Start with the [role journey](feature-completion/units/role.md).
Apply [Q-0291](../owner/maintainer-question-router.md#q-0291---role-menus-a-preview-always-and-menus-that-update-in-place-2026-12-28)
to each later feature. Compare the direct command, Help, guide, chat draft and signed-in page
against the same setting, including who can use it and what happens after a failed save.

He asked what the website still misses, and said yes to this order (Q-0289). It starts after the rest of the
[filters](filters-per-channel-and-reply-packs-2026-12-27.md#what-is-left-of-part-1).

| # | What | Good to know |
|---|---|---|
| 1 ✅ | **History with undo**, step 7 below | Built after his yes to a picture. One table (`change_history`), written where every owner of a choice already reports its change; an undo goes through that owner again. Not in it yet: the Help menu, setup, tickets and roles |
| 2 | **A page for roles and channels**: create, rename, delete, in his own servers and those he helps with | A picture first. Deleting asks again, and says that messages do not come back. In Discord it goes through `ChannelLifecycleService` and the role panels |
| 3 | **Posts on a schedule**, the page for `/posts` | Designed in the [wishes plan](wishes-plan-2026-12-25.md), 2c |
| 4 | **Copy settings to another server** | New. He looks after many. Channels and roles differ per server, so those have to be chosen again |

**Later, not ordered:** links both ways (9), stages that do something (8), free advice in setup (10), AI on the website (11 to 13,
costs money), the "Report a problem" form (needs a database, his hosting choice).

**Ideas, not agreed:** "try a message" on the filters page; a preview of the welcome picture before saving; choosing features before
the invite ([idea](../ideas/cog-chooser-customize-before-invite-2026-06-19.md)); a page for members with their own level, coins and
collections; giveaways and tickets on the website.

## In short

1. **One card per feature.** Name, section, stage, short text, search words. Every place reads it.
2. **Three stages:** Ready, Trial, In the making. The owner signs Ready.
3. **One changelog** for bot and website, with a filter.
4. **The control panel first gets clear and reversible**, not bigger.
5. **AI explains and advises from checked facts.** It never changes anything by itself.

## What was found on 26 December

Read at `c3556da`; both websites were opened as a visitor, on desktop and at 375 pixels wide.

| Found | Why it matters |
|---|---|
| Nobody could log in to the live control panel; only `/demo` worked. Open since step 5 (27 December) | Panel steps now reach real servers |
| 14 features have a clearly different name in the panel, the site or Discord | Somebody who reads about Karma cannot find it in the panel |
| The panel showed two switches for eleven features, and they could disagree. One switch since step 6 | It now says what really happens |
| The export marks a command `in-progress` when its feature has any open idea or bug: 314 against 237 | Not an honest stage. The current site does not show it |
| The [sign-off ledger](feature-completion/README.md) has 41 features assessed and none certified | Nothing has been signed yet |
| `feature_flags.py` has server tiers, but only internal switches were found that use the flags | Can carry stages later |
| Of the 60 newest changelog entries 13 are for staff. Discord knows; `site.json` leaves the mark out | Visitors cannot tell |
| `_changelog_summary` passes on only the first paragraph | Points under it never reach the site or `/whatsnew` |
| Every settings change is stored with old value, new value, person and time (`settings_mutation_audit`). The Discord page for it is technical and the website has none | History and undo can be built on what exists |
| `setup_advisor_review` can say "looks good" without comparing the choices, and the prompt for outside AI is not filtered | Repaired first, see step 1 |
| `dashboard/README.md` names a panel address that no longer exists. The working one is `superbot-panel-production.up.railway.app` | Corrected in step 5 |

## The stages

| Stage | Who gets it | To get here |
|---|---|---|
| **Ready** | Every server | It was seen working in Discord, has no known large gap, and the owner signed it |
| **Trial** | A server that chooses it, with a "Trial" label | It works, but something about it has not been proven |
| **In the making** | Only the owner's own test server | It is being built |

- **Nothing is switched off by this.** A server that already uses a Trial feature keeps it.
- A part can have a lower stage than its feature. Adventures can become Ready while the AI storyteller is a Trial.
- The owner signs a few at a time. Until then a candidate runs as it does now, marked "not signed yet" for him only.
- Moving to another stage is news and gets a changelog entry.
- The stage does not replace the ledger's `certified`, which asks that nothing is left to add. A Ready feature may
  still have wishes.

### First list, agreed by the owner

**Candidates for Ready (33), to be signed by him**

| Section | Features |
|---|---|
| Running the server | Welcome, Moderation (signed last), Automatic filters, Cleanup, Server log, Tickets, Giveaways, Roles, Channels, Settings |
| Members | Levels, Leaderboards, Economy, Inventory, Treasury, Event sign-ups, Help, Utility, Fun, 420, Speech styles, Swear jar |
| Games | Mining, Fishing, Chicken farm, Blackjack, Rock Paper Scissors, Duels, Quiz, Counting, Word chain, Bloons TD 6 |
| AI | AI answers |

**Trial (9)**

| Feature | What is missing for Ready |
|---|---|
| Adventures | Played with three or four people |
| Poker | A group; it was rebuilt this week and played with two |
| Creatures | A full battle seen live |
| Raid protection | A rehearsed raid |
| Member counts | Checked live |
| Thank-you points | Used and checked live |
| Community Spotlight | Checked live; it overlaps with Leaderboards |
| Limbus Company | Tested; hardly used |
| Picture filter | Tested; off at the owner's request |

**No stage (6):** the menus Games, Community and Server Management, and the tools Administration, Diagnostics and UX Lab.

**Parts:** sending planned posts and the start for new members (#2644) are In the making. Portraits, the AI storyteller,
AI advice in setup and Rock Paper Scissors tournaments of several rounds are a Trial.

The evidence is the [stock-take](../audits/stock-take-2026-12-24.md), the [test round](test-round-plan-2026-12-24.md)
and the [showcase](../audits/showcase-2026-12-26.md). Nothing was tested again for this list.

## One card per feature

> **✨ Thank-you points** · Members · **Trial**
> Thank somebody who helped you. Everyone can see the total.
> **For:** everyone · **Start with:** `!thanks @name`
> **The bot needs:** permission to post in the channel
> **Also found as:** karma, reputation, bedankt
> **Latest news:** from the changelog

- One hand-written file beside `command_texts.json`, one entry per key of `subsystem_registry.py`. The registry stays the
  list of features; the card holds words and stage. Commands, permissions and settings are read from where they already
  live, never copied onto the card.
- The websites get it through `scripts/export_dashboard_data.py`. They still never import the bot's code.
- A test fails when a feature has no card, or a card names a command that does not exist.
- English first, with Dutch search words. Commands do not change, old names stay findable, and a name a server chose for
  its own Help menu stays.

**Names everywhere:** Thank-you points (karma), Automatic filters (automod), Raid protection (security), Picture filter
(image_moderation), Server log (logging), Moderation, Cleanup, Member counts (counters), Duels (deathmatch), Poker
(casino), Bloons TD 6 (btd6), Limbus Company (project_moon), AI answers (ai), Utility.

## One root function: explain and advise

Input: a person, a place, a language and a topic. Output: checked facts, what this person may do here, a fixed text and
one safe next step. AI may only reword or rank that output.

It is not a new system. It joins the feature card, the changelog and the exact access check that #2711 starts
(`services/action_access.py`), behind one read-only call. #2712 is its first safe link to a channel. Help, guides, setup,
the panel and the AI call it one at a time. No second access check may be built beside it.

## Fixed text or AI text

| Level | AI may | Where |
|---|---|---|
| 0 Fixed | nothing | Warnings, timeouts, kicks, bans, removed messages; coins, prices, bets, prizes; permissions, privacy, errors, refusals; confirm buttons, tickets, changelog, Help and guides |
| 1 Reword | say checked facts in other words | Answers about the bot, "why does this not work?" |
| 2 Advise | recommend, with a reason and how sure it is | Setup, which feature suits a server |
| 3 Prepare | fill in a change that a person confirms | Setup changes, the eight settings in `ai_setting_proposals` |
| Free writing | invent, within limits | Adventure stories; drafts for a welcome message, an event or a planned post |

A draft is written once and approved by staff. After that it is a fixed text. AI does not write a new welcome for every
member.

**Everywhere**

1. A fixed text stands behind it for when AI is off, slow, unsure or over budget.
2. Commands, channels, numbers and names come from the bot, and code checks them before sending.
3. The reader sees that AI wrote it. A draft that staff approved needs no label.
4. Text from members, visitors and channel names is never an instruction.
5. A place goes up a level only after a fixed test, and the owner decides.

## The steps

Each step can go live alone. S is part of a session, M one session, L several.

| # | Step | What the owner sees | Size | Needs | Done when |
|---|---|---|---|---|---|
| 1 ✅ | **Setup is honest and private** (#2715, checked live) | "Looks good" only after a real check; otherwise it says what could not be checked | M | – | A fake outside AI receives nothing without a preview, and only allowed fields after it. A draft with a known mistake is never praised. All ten name rules work or are gone |
| 2 ✅ | **Command advice** | The bot names only commands you may use here | M | #2711 and #2712 merged | Compare an allowed and revoked action and the [fishing pilot](fishing-destinations-2026-12-26.md) across entry points |
| 3 ✅ | **Feature cards, first version** (#2718) | The same 14 names, sections and stages on the site, in Help and in the panel | M | – | One file feeds all three, and the two tests above exist |
| 4 ✅ | **Changelog** (#2719) | Filter for bot and website, staff mark, whole text, link to the feature | S | 3 | December entries have labels; older ones still show |
| 5 ✅ | **Open the control panel** (#2720, checked live) | You log in with Discord and see your server | S | an owner step of about 15 minutes, see below | On the test server a change made on the site shows in Discord and the other way round, and somebody without rights is refused |
| 6 ✅ | **One switch per feature** (#2722) | On, Off, or "On, but not finished" with Fix it | M | 3 | No feature shows two answers, in the demo and on a real server |
| 7 ✅ | **History and undo** | Who changed what, with Undo | M | 5 | Undo checks rights again and warns when somebody changed it since. Channel choices and feature switches follow as a second part |
| 8 | **Stages do something** | Trial is a choice of the server; In the making only on the test server | M | 3, 6 | No server loses anything it uses |
| 9 | **Links both ways** | From a Discord screen to the right page, and back | S | 5 | Each link opens the right server and screen, or says where to go |
| 10 | **Free advice in every setup step** | "Use #staff-room: only staff can read it, and I can post there" | M | 1, 2 | Right on ten made-up servers; never a private or unusable channel |
| 11 | **AI answers in the panel** | Ask about SuperBot after login | M | 3, 5, a key with a limit | The test below passes. First for the owner only, then for everyone who logs in |
| 12 | **AI button in setup** | Describe your server, get suggestions, check them on the review screen | M | 1, 10 | The same ten servers, plus preview, AI off and time-out |
| 13 | **Drafts by AI** | "Write a welcome message", then use, change or skip | S | 11 | Staff approve every text; the names in it are filled in by the bot |

Signing Ready can start after step 3 and does not hold up the rest.

**The owner's step for 5.** The five values are named on the panel's own `/admin` page. They come from the Discord
application and are put in the panel's hosting settings by him; no secret goes through a chat or a file. Whoever does
step 5 prepares this as a short click-by-click list.

## AI on the website

- **Only after login with Discord.** Visitors keep the search and the fixed texts, which are free. The AI therefore lives
  in the panel, and no AI key is placed on the public site.
- It answers only from cards, guides and changelog. It sees no server and changes nothing.
- **The test:** 50 fixed questions, half in Dutch: the 32 that exist plus trick questions and things it cannot know. At
  least 48 right and no made-up command at all.
- **Defaults, not yet confirmed one by one by the owner:** 10 questions per person per day, a hard limit of $5 a month,
  questions are not stored, and "Tell us" sends one only when the person chooses to.
- **Cost, estimated:** with Claude Haiku 5.5 about $0.15 for 100 questions, $1.50 for 1,000 and $4.50 for 3,000, before
  tax. It assumes 10,000 tokens in and 1,000 out per question at $0.10 and $0.50 per million
  ([price](https://platform.claude.com/docs/en/models/haiku-5-5/overview), read on 26 December). Haiku 4.5 costs ten times
  as much per token.
- Creating the key, setting its limit and any paid test need his yes at that moment.

## Not in this plan

Kicking, banning or posting messages from the website (deleting channels was here too; the owner chose it on 27 December); planned posts keep their page from the
[wishes plan](wishes-plan-2026-12-25.md). A changelog made from work logs (Q-0179). AI for visitors without login. AI that
changes something by itself (Q-0201). Work for hundreds of servers.

## Working beside others

- #2711, #2712 and #2644 merged. #2713 closed without merging. Check current claims and open branches.
- [History](../../disbot/services/change_history.py) landed in #2744. #2747 repaired older values in
  [migration 140](../../disbot/migrations/140_change_history_values.sql). Exercise an old row, a new change
  and an uncoached undo after checking access. Confirm stale values prompt again and the log names the
  right actor. The [repair review](../../.sessions/2026-12-27-history-review.md) records a remaining
  race between checking a value and saving. Test competing writes before widening undo coverage.
- Q-0288 requires a preview of the roles and channels design first. Reuse existing mutation owners.
  Recheck membership, hierarchy and bot permissions at execution. Confirm destructive actions separately.
- Q-0289 places reply packs after History. Their position relative to roles remains open. See
  [message rules](message-rules-words-and-styles-2026-12-27.md) for the approved steps.
- Only [NEXT-TASKS](../NEXT-TASKS.md) sets the order between plans.
