# A SuperBot that shows what it does

> **Status:** `plan` — written 2026-12-26 from the owner's direction (Q-0285). Rows 1 to 7 are built. Row 8 is a trial everywhere, from level 5.
> He chose the [Decisions](#decisions) the same day.
> Source code and merged PRs win. Order of work: [`NEXT-TASKS.md`](../NEXT-TASKS.md).

**Follow-up.** [SuperBot Awareness](superbot-awareness-2026-12-26.md) connects Guides, My SuperBot, setup previews and health cards to shared action and destination checks.

**See it first:** [the mock-ups](assets/visual-experience-2026-12-26/index.html) (download and open in a browser). They
show today's screens beside the proposals. The charts in them come from the bot's own card engine
([script](assets/visual-experience-2026-12-26/charts.py)); the numbers are examples.

## In short

1. Most of what is needed exists. A tested before/after comparison for setup changes had **no caller in the bot**; row 2
   connected it.
2. Two proven bugs in applying a setup draft come first: [BUG-0037 and BUG-0038](../health/bug-book.md).
3. The design needs one small shared list of signs, one correct progress bar and the existing pattern library. It does
   not need a framework.
4. Saved, working, permitted and applied are four different facts. Never merge them into one percentage.

## The message that started this

`✅ Apply all recommended — 7 operations` is built in `views/setup/wizard.py`, `_on_apply_all_recommended`. It counts
rows per section slug and drops everything else. `stage_all_recommended` (`views/setup/section_card.py`) returns only
those counts. The operations themselves are already in the draft.

| What the owner needs | Exists today | Missing |
|---|---|---|
| What changes | operation kind, slot, target, value | a plain sentence. `set_cleanup_policy (cleanup)` is all that Final Review prints for one of the seven |
| Now → after | `preflight_operations` and `render_change_plan` | a caller. It also reads settings under the wrong key, and has no reader for `create_*`, cleanup policy or automation |
| Create or reuse | `ResourceProvisioningPipeline.preview` answers it per target | Final Review only says "create or reuse" |
| Why | `metadata["reason"]` | only the moderation recommendations fill it; logs, channels and cleanup give none |
| What a slot is for | `BindingSpec.hint`, `SettingSpec.hint`, `SetupSection.description_if_skipped` | a short plain label; several hints use internal words |
| Permissions | `setup_capabilities.assess` | not joined to the operation |
| Who can read a log | `log_channel_overwrites` (staff roles) | not shown |

**The words misled everybody.** `cleanup` here removes mistyped commands after ten seconds; without it they go after five. It has nothing to do with
spam. `moderation` here is a DM with the reason and a required reason, no protection. "Cleanup access in 1 of 28" in
Check my setup is a third thing: whether Automod may delete messages. Use "Mistyped commands" and "Spam filter".

## Review of #2690 to #2697

Read as merged code, with probes for the claims marked *proven*. Verdict: useful, careful work with good permission
rechecks. The weak side is presentation, and the older apply path underneath was not questioned.

**Good:** #2690 stops calling a saved rule "working" and names only channels the reader may see. #2691 checks category
identity by ID and has no gap between its double-press check and lock. #2692/#2696 recheck authority when a channel is
chosen. #2694 brings a returning owner to the check in one press instead of nine. #2695 goes straight to private settings.

| Finding | Kind |
|---|---|
| Applying a draft clears every staged row, also rows added after the review was opened. They are neither applied nor mentioned, and the title says "Setup complete" (BUG-0037) | defect, *proven*; older than these PRs |
| Retry runs every operation again, while its footer says only failed ones. Settings and bindings survive that. Role templates and automation rules have no duplicate check, so they are made twice (BUG-0038) | defect, repeat *proven*; the duplicate follows from the code; older |
| `_preflight_set_setting` looks up `moderation.dm_on_action`; the stored key is `moderation_dm_on_action`. A setting that is on reads as empty | defect, *proven*; hidden because nothing calls it |
| ✅ means both "recommended, only staged" and "applied". Skipping shows ⚠️. After a finished session every section shows ✅, touched or not (`setup_progress`) | defect in meaning, *proven* |
| `open_setup_workspace` and `_resume_one_launcher` edit the message without clearing `content`, so an old "Press Start Setup" or cancel line stays | defect, from the code; matches the note in #2697 |
| The coverage line leaves out threads, forums and the text chat of voice rooms, and does not say so on screen | limit; documented, not shown |
| `cleanup_summary` hides every exception without a log line, and packs seven facts into one paragraph | debt |
| The channel picker and preset confirm read the database before answering Discord, which allows three seconds | suspected |
| An unexpected exception in channel creation leaves the panel locked as "already submitted" | suspected |
| A name Discord rewrites (`q&a`) may not match on a second run | suspected |
| Two open panels can still create the same channels | known, in the audit |
| "No suggestion inbox" answers four exact phrases only; all new text is English inside code | improvement |
| Totals reveal how many channels exist, hidden ones included, to setup admins only | acceptable |

**Tests.** Full suite on a Windows laptop: 18,274 passed, 162 skipped, 2 expected failures, 33 failed and 54 errors.
Every one of those 87 needs PostgreSQL or time-zone data that the laptop lacks. With zone data the 29 zone failures pass.
Architecture, consistency and docs checks pass. The new tests use mocks; none applies a real draft from start to finish.

## What exists

| Need | Reuse | State |
|---|---|---|
| Shared patterns | `utils/ux_patterns/`, `!uxlab`, [pattern library](../ux/pattern-library.md) | 60+ named patterns, among them `before_after_diff`, `setup_summary`, `wizard_next_back`. Rarely named by real screens |
| Text progress bar | `core/runtime/component_registry.progress_bar` | shows `100%` for 999 of 1,000. About ten other copies, each with its own rounding |
| Drawn cards and bars | `utils/card_render.py` (themes, text fitting, bars) | good; used by the rank, profile, member, role, welcome and usage cards |
| Graphs | `utils/usage_card.py` (ring, trend, ranked bars) and `views/ai/usage_delivery.py` | good: at most two at once, off the main loop, alt text, falls back to text. Tied to usage |
| Permission facts | `services/setup_capabilities.py` | the only judge; keep it so |
| Missing or broken resources | `resource_health.py` → `readiness_repair.py` | finding and repair already pair up |
| "How set up am I" | `setup_essentials.py` | the one checklist. `setup_readiness`'s percentage counts how many settings differ from their default: never show it as progress |
| Finding things | `task_finder.py`, `views/settings/destinations.py` | shared by Help and the AI; the route for every "fix this" button |
| Back and Home | `views/navigation.py`, `BaseView`, `HubView` | keep |
| Personal choices | `PreferenceSpec`; `help.home_look` is guided or compact | extend, no second store |
| Translation | none; the finder knows Dutch search words | see [Not now](#not-now-and-not-at-all) |

708 embeds are built in 268 files, with 462 direct colours against 116 shared ones. Do not convert them in one go.

**Strengths today:** the basic setup has one action per step and saves at once; private replies and permission rechecks
are the norm; adventures recover well; the usage graph is clear. **Weak:** internal words in the advanced setup, a
success sign for unfinished work, three meanings of cleanup, and health screens that measure different things without
saying so.

## The design

### Signs

One small enum with sign and word in `utils/ux_patterns/`. Services decide the state; screens only draw it.

| State | Sign and word | Rule |
|---|---|---|
| working | ✅ Working | only after a check or a completed write |
| prepared | 📝 Prepared | says "Nothing has changed yet" |
| busy | ⏳ Busy | with counts when the total is known |
| partly | ⚠️ Partly works | always says what does not |
| needs you | 🔧 Needs you | always has a button or an instruction |
| blocked | ⛔ Can't | always has a reason |
| off | ➖ Off | never counted as a fault |
| unknown | ❔ Can't tell | never counted as zero |

The owner's example used eight coloured circles. Different shapes with a word work better for colour-blind people.

### Screens

Order: state, what it means, detail, one main button, other buttons, Back. A screen that prepares something is blue
with 📝, never green. Buttons say what happens: "Check changes", "Apply 6 changes". No *operation*, *stage*, *binding*,
*slug*, *pipeline*, *section(s)* or "see logs" for members and owners; error IDs may stay for staff.
Three levels: short by default, "Details" on request, and a **drawn card on main screens** (his choice, below).
**Cards.** Same recipe as the character and member card: a scene behind it, a dark panel, rounded bars, `CardCanvas`,
860 px wide with no text under 28 px. One card per screen, the finding in words above it, a "Text only" button beside
it, and the same numbers as text when the picture fails. Forms, confirmations and errors stay text.

Stay with embeds. Discord's newer layout cannot be mixed with embeds and needs its own view base, so try it on one
screen before deciding.

### Progress: seven counts, never one score

| Count | Shown as | What it is out of |
|---|---|---|
| Journey | `▰▰▰▱▱ Step 3 of 5` | the steps this person will see. If the total changes, say why |
| Saved settings | `6 of 6` | features the owner chose. Off and optional ones are listed apart |
| Working | `5 of 6` | saved features. "Can't tell" gets its own line |
| Permission | `1 of 28 channels` | channels where it should work, without exempt ones |
| Prepared changes | `7 ready` | no bar; it is a number, not progress |
| Applying | `4 of 6 done` | changes that would really alter something |
| Personal progress | `620 of 1,000 XP` | the game's own rule |

- Full only when it is full, and at least one cell once it has started. Always print both numbers. No bar without a
  known total, no guessed time, no weights.
- Skipped steps count as passed in the journey and as ➖ in the summary. Settings that exist count as done, "already set".
- Losing a permission moves a feature from Working to Partly or Can't. It never erases "saved".
- After a partial failure the finished part stays counted and only the rest is offered again.
- Results older than the last change say when they were checked.

### Explaining a change

Extend `ChangePlanEntry`, the object made from the operation that will run. Add `title`, `effect`, `why`, `needs` and
`audience`, filled from the specs' hints, the operation's own reason and `assess`. A builder that gives no reason shows
none; never write one afterwards. The apply path runs exactly the rows that were shown, by row ID.

### Graphs

Move the delivery part of the usage graph (two at once, off the main loop, alt text, text fallback) to a shared place
when the second user arrives, and pass it a function that draws. Keep `usage_card` for usage.

| Idea | Data today | Best form |
|---|---|---|
| Permission per category | live, no storage | **chart**, first new one |
| Server check | live | text bars; chart on request |
| Usage, workers, failures | `usage_events`, 30 days | exists |
| XP, collections, energy | yes | text bar; the cards already draw XP |
| Leaderboards | yes | exists |
| Shared weekly goal | needs a goal first | one bar in the public post |
| Personal activity over time | usage is anonymous on purpose | **no**; it would need new tracking of people |
| Community growth, channel activity | not kept | **no** until an owner asks and agrees to storage |
| Health over time | findings, 30 days | a "changed since last check" line |
| Wallet or inventory over time | not a graph question | number only |

## Your three new directions

### What's new in Discord

`docs/bot-changelog.md` is already written in user language and shown on the website, but the bot cannot show it. The
template `bot-update-changelog-post` has fixed text and nothing runs it. The Bloons version announcer
(`btd6_version_announce.py`) is the working example: a chosen channel, and remembering what was posted.

1. `/whatsnew` and a "What's new" entry in Help, read from the exported changelog. No setup.
2. A setting per server: **off** (default), **staff channel**, or **channel for everyone**. For everyone, only entries
   members can use; this needs an audience mark in the changelog format, checked by its exporter.
3. At most one post a day, bundling that day's entries; no pings; the first post never replays old entries. Remember
   the last posted entry per server so a restart does not post twice.

### Guides and a cheat sheet

`command_texts.json` has plain words for every command, `task_finder` finds tasks and `bot_guide` gives the AI its
facts on every turn. What lacks is something to read from start to finish.

1. Two short guides in one data file: **members** and **owners and staff**. Help, the finder, the website and the AI
   all read that file, so they cannot disagree.
2. A cheat sheet, "handy commands", made from commands that carry a new `handy` mark. 57 places in the code hide a
   command; many are old names or game shortcuts, so choose by hand. Start with `!channelinfo`, `!rename`,
   `/ai readiness` and `/setup-advanced` for staff, and a few such as `!gear` for members.
3. Show only what the reader may use here, checked again when opened. The AI opens the page rather than retelling it.

### Portraits made with AI

A bot **cannot change a member's Discord profile picture**. It can draw a portrait for SuperBot's own cards, which the
member may save and upload. Own card backgrounds already go through the same generator with prompt and result checks
and a size limit (`server_background_service.py`): copy that route.

Before anyone else can use it: a trial in one test server; text only, no uploaded photos and no real people; both
existing safety checks; a private preview first; the existing limit of 10 pictures per member per day and the shared
free budget; one kept picture per member per server; report, staff removal and deletion on leaving; off by default.
Test at least 50 prompts in Dutch and English, including attempts to get around the checks, and count wrong refusals
too. Raising a budget is the owner's decision.

## Privacy, access and speed

- Filter for the reader before drawing. The renderer gets finished rows, never a server or member object.
- A chart is private when its text is. Never cache one with server or personal data; only static artwork.
- Recheck rights at every press. Totals over hidden channels only for setup admins.
- A picture never carries the only copy of a fact: same numbers in text, plus alt text (at most 1,024 characters).
- Embeds: 25 fields, 1,024 characters a field, 6,000 in total. Buttons wrap on phones: at most four per screen part.
- Measured on the laptop: a simple 1000×420 card about 6 ms and 18 KB; the full usage card about 41 ms and 119 KB,
  first one 296 ms. Railway will differ; measure there. Text bars cost nothing. Animated bars would hit edit limits:
  update at most every two seconds, and at the end.
- `!rank`, the leaderboard, profile and welcome cards call their renderer without an obvious thread. Check this when
  the shared delivery is made.

## Order of work

Each row is one or two PRs, useful alone. Rows 5 to 8 do not depend on each other.

| # | Work | Size | Done when |
|---|---|---|---|
| 1 ✔ | **Repair applying.** Apply and clear by row ID; retry only what did not succeed; right key in the before-reader; clear old text above the setup card | M | both bug tests fail before and pass after; a late row survives and is named |
| 2 ✔ | **Readable changes.** Signs, one progress bar, and the short, detailed and Final Review screens for all seven real recommendations | M | none of the banned words on these screens; every change shows now → after or "can't tell"; unchanged ones are left out; ✅ appears only after applying |
| 3 ✔ | **Server check.** Compose the essentials, `assess`, `resource_health` and repairs; every problem has a button to its fix and a way to say "I want it this way" | M | 6 of 6 saved with 1 of 28 permitted reads as "one thing needs you"; optional and off features never look broken |
| 4 ✔ | **Coverage chart** and shared delivery | M | same numbers in text; hidden channel names never reach the renderer; 95% ready within a second on Railway |
| 5 ✔ | **What's new** | M | off by default; a restart or second deploy never repeats a post |
| 6 ✔ | **Guides and cheat sheet** | M | same page from Help and from a Dutch or English question; a member sees no staff command |
| 7 ✔ | **My SuperBot and one collection** with the shared bar | S | nothing new is public; hidden features stay hidden |
| 8 | **Portrait trial** in one test server | M | the safeguards above, then the owner decides |

**Checks for every row:** unit tests, a stored text snapshot of each screen in short and detailed form, limits of an
embed, a member and an admin account live, a phone, and permission removed while the screen is open.
**Keeping it consistent:** a test that rejects the banned words and private progress bars in *converted* files, with
the list growing per PR. New screens name their pattern in `adopted_by`. No rule for all 268 files.
**Measure before and after:** presses from `/setup` to a known problem, and whether a tester can say what has and has
not changed after one look. Use the Showcase server; leave its seven draft actions and ticket alone.

## Decisions

| # | Question | His choice | Other answers |
|---|---|---|---|
| 1 | How much at first | **A** short, details on request | B everything; C Discord's newer layout |
| 2 | When a chart | **B** a drawn card on main screens: "If we can get it like this, and sort of like how we already display character stats [...] that would really help to feel the bot more modern" | A only when it shows a pattern |
| 3 | Signs | **A** shapes with a word | B coloured dots with a word |
| 4 | What first | **A** repair and readable changes | B server check; C members |

Open, not blocking: which channel type he wants for What's new in his own servers; which commands he finds handy.

## Not now and not at all

**Not now:** a full translation (first gather the text of converted screens in one place each); more display
preferences than guided or compact, plus "text instead of pictures" if someone asks; a channel-by-permission grid (too
wide for a phone); history of the server check.
**Rejected:** one overall health score; achievements for doing setup; tracking members to draw graphs; animated bars;
a second menu, health or graph system; an image service for charts; converting every embed at once.

## As built (rows 1 and 2)

- **Words:** `services/setup_change_text.py`, from the comparison, the `label` and `hint` on the specs, and the
  suggestion's own reason. **Screens:** `views/setup/changes.py`. **Signs:** `utils/ux_patterns/states.py`.
  **Bars:** `utils/progress.py`. Use these for the next screens.
- "Final Review" is called **Check changes** on screen. Changes can be looked at one by one and left out.
- Found on the way: BUG-0039, the suggested plan could never finish. Results in the setup channel were edited through
  a route that does not reach ordinary messages; they use `safe_edit` now.
- **Server check** (Check my setup): `services/server_check.py` puts the existing checks together,
  `utils/check_card.py` draws it like the character and member card, `views/setup/server_check.py` has the buttons. It
  uses the background the server chose. Drawing goes through `score_picture_service.draw`, the shared way, so the usage
  graph kept its own delivery.
- **Seen live on 26 December** on the Showcase server, as owner: the setup steps, Check changes, one by one, back, the
  server check, its channels and the text version. Nothing was applied. A member is not offered `/setup-advanced`. The
  "channels: 1 op(s)" of that morning was level-up messages in #general. The check also found that SuperBot may not time
  out, kick or ban there; its button led to settings that cannot solve that, so it explains the Discord permission now.
  Not seen live: applying, a partial failure, a phone.
- **What's new:** `/whatsnew`, `!whatsnew` and Help. The exporter writes `disbot/data/json/whats_new.json` from
  `docs/bot-changelog.md`; an entry is for staff unless it says `> For everyone`. Admins choose everyone, staff or
  nowhere, and a channel. Posts come once a day after 17:00 on the server's clock (UTC without one), from the Utility
  cog, not from the switched-off posts clock. A test makes every new entry say who it is for.
- **Guides:** `/guide`, `!guide`, the **Guides** button on Help and Find something. All words are in
  `disbot/data/json/guides.json`; `services/guides.py` leaves out each line whose command the reader may not use, with
  rights read again at every press. The cheat sheet is a hand-picked list there, not a mark on commands. A test types
  every example against the real bot. The website does not show the guides yet.
- **My SuperBot:** `services/my_superbot.py` reads, `views/profile/home.py` draws. The picture is the member card; all
  it says is in the text too. Fish and creatures use `utils/progress.py`. Settings moved behind **My choices**.
- **Portraits:** [how it works](../operations/ai-image-generation.md#portraits-for-member-cards-trial). `!profile`
  shows it in place of the Discord picture. Measured and seen live. The owner opened it to every server as a trial, from level 5.
- **Left in the server check:** a way to say "I want it this way" needs storage; today a channel can only be left out
  in the spam filter's own settings. Server Management still shows its own list.
- **Left:** the texts inside the single setup sections still use builder words (82 of 133 left, see
  `test_setup_copy_jargon`). About eight game bars keep their own rounding.

## First session

This was rows 1 and 2. Rows 3 and 4 followed the same day; row 5 too; rows 6 and 7 as well. #2710 expanded the measured portrait trial to all servers from level 5.
Review [reports and refusals](../../.sessions/2026-12-26-portraits-everywhere.md). The prompt below is historical.

> Work on `menno420/superbot`. Read `.claude/CLAUDE.md`, `docs/planning/visual-experience-plan-2026-12-26.md` and
> BUG-0037 and BUG-0038 in `docs/health/bug-book.md`. Check open PRs and claims. Build row 1 of "Order of work" in one
> PR, then row 2 in a second.
>
> Row 1: Final Review must apply exactly the draft rows it showed and delete only rows that succeeded, by row ID. Rows
> staged later stay and are mentioned. Retry handles only rows that did not succeed; a role or automation rule is never
> made twice. `mark_complete` clears the draft too, so include it, and look at "Finish anyway". `_preflight_set_setting`
> must use the spec's `settings_key` and default. Setup messages edited with an embed must clear old `content`. Write
> each regression test first and see it fail.
>
> Row 2: call `preflight_operations` from Final Review and from "Apply all recommended", extend `ChangePlanEntry` as
> described, add readers for create and cleanup policy, and use the signs and progress rules. Copy the mock-ups' short
> version (A) unless the Decisions table says otherwise.
>
> Not in scope: other screens, the server check, charts, new settings, a new view base. Do not apply the Showcase
> server's seven draft actions, delete its ticket, or change permissions. Run `scripts/check_quality.py --full` and
> `scripts/check_architecture.py --mode strict`. Check live with an owner and a member account after the deploy.
