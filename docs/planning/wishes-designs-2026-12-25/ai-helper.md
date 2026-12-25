# The AI as a better helper for a server owner

> **Status:** `plan` — design of the AI as a helper. Improvement 1 is live (#2652), the rest is not built. Read at main `629b44f5`, 2026-12-25. Source code and merged PRs win.

Read at main `629b44f5`, 2026-12-25. No AI was called: "right / wrong / invented" below is what the code gives Haiku to
work with, so **invented = no fact reaches it and nothing forces it to say so**. Paths are under `disbot/`.
Probes: a throwaway script (`tier_probe.py`, not kept) and `ai_layouts.py` (made-up servers through the real read-only code).

## Recommendation

Fix one bug today (the AI treats the **server owner as an ordinary member**), then give the AI **one read-only checkup** of
this server and **one list of places where commands are off**, and make it look before it answers. No new powers to change things.

**Best argument against it:** `!welcome`, `!logging status` and Server Management already show most of this, without AI cost or
AI mistakes. True, but no screen answers "why": `!welcome` shows the channel as set while the bot can not write there. The checkup
is therefore a plain service first; the AI is only its first reader, and `!welcome` or the website can use the same lines later.

**Only time for half:** do 1, 2 and 3. Drop 4 and 5.

## What the AI knows now

| It gets | Where | Limit |
|---|---|---|
| Guide with exact commands, always | `services/bot_guide.py:86` | staff and admin parts by rank; **owner gets rank 0** |
| Command search | `bot_guide.py:154` | same rank bug |
| Who is asking | `services/bot_knowledge_service.py` `resolve_user_tier` | right, also for the owner |
| Channels the asker sees | `services/guild_introspection_service.py` `list_channels` | first 80; only name, type, category, topic. Nothing about commands or the bot's rights |
| Roles | same, `list_roles` | a short label of rights; "none" for a bot that can not write anywhere |
| AI settings and AI reply rules here | `services/ai_tools.py` (`get_guild_ai_config`, `recent_audit`, `get_ai_policy_explanation`) | good, AI only |
| Eight settings it may propose | `services/ai_setting_proposals.py` `OFFERED` | the button shows the old value; the AI itself can not read it to answer a question |

**It has no tool that reads** welcome, logs, spam filter, help desk, levels, commands on/off per channel, or the bot's own missing rights.
All tools need `AI_TOOLS_ENABLED` (off in code, a hosting setting; I did not check the live value).
### Bug: the owner is treated as a member

`resolve_user_tier` returns `server_owner`; `TIER_RANK` (`bot_guide.py:21`) has only `owner`, so `.get(tier, 0)` gives 0. Result of the probe:

| Asker | Admin part of the guide | "choose logs channel" |
|---|---|---|
| server owner | missing | "The bot can do this, but only for staff." |
| administrator | there | `!logging` |

The 32-of-32 measurement missed it: it asks as `administrator` or `user` only (`tests/evals/self_knowledge.py:184`).

### Two traps in the existing readiness code

- **`setup_essentials` says "done" too early.** A brand-new server with no channel chosen shows "Greeting new members ✅" and "Activity logging ✅":
  the switches that `new_server_defaults` turns on count as "configured" (`services/setup_essentials.py:100`). Run: "2 of 6 essentials set up".
  The AI must not repeat this, and the screens that use it (Check my setup, Server Management) are wrong today. Worth its own fix.
- **`setup_diagnostics` never sees a broken welcome.** It checks *bindings*; the welcome channel is a *setting* (0 bindings declared). Its texts are
  also for programmers ("`logging.events_channel` is bound", "PR12 won't guess"). Reuse the findings and codes, never the sentences.

## The 25 questions

Servers: **E** empty (one channel, nothing chosen) · **M** many (130 channels, commands allowed in 10) · **F** few rights (bot can not write in
#welcome, can not see #staff-log, no audit-log right). "After" = with improvements 1 to 5.

| # | Question | Server | What the AI can know now | Now | After |
|---|---|---|---|---|---|
| 1 | Why does nobody get a welcome message? | F | nothing about welcome | invented (general causes) | right: "I can not write in #welcome" |
| 2 | Waarom krijgt niemand een welkomstbericht? | E | same | invented | right: "geen kanaal gekozen" |
| 3 | Which channels have commands off? | M | 80 of 130 names, no on/off | invented or "I can't see that" | right: 120 of 130, first 15 named |
| 4 | In welke kanalen werken commando's? | F | names only | wrong: may list #welcome | right |
| 5 | Is my log working? | F | nothing | invented | right: chosen, but I can not see it |
| 6 | Doet mijn logboek het? | E | nothing | invented | right: on, but no channel |
| 7 | What is not set up yet? | E | nothing | invented list | right |
| 8 | Wat moet ik nog instellen? | M | nothing | invented list | right |
| 9 | Which rights are you missing? | F | own role reads "none" | wrong or vague | right, only for things that are on |
| 10 | Welke rechten mis je? | E | same | wrong: "none" does not mean broken | right: "nothing you use needs more" |
| 11 | Is the spam filter on? | E | nothing (it is off by default) | invented | right: off, `!automod` |
| 12 | Why can't members open a ticket? | E | only by calling the ticket tool, which is for opening one | often wrong | right: help desk not set up |
| 13 | Wie krijgt de tickets te zien? | M | nothing | invented | right: the chosen staff role |
| 14 | Why does the new-member role not get given? | F | role list, no position | invented | right: my role is below it |
| 15 | Why doesn't !shop work in #chan-40? | M | nothing | invented | right: commands are not allowed there |
| 16 | Who changed the welcome message? | M | nothing | impossible | right (improvement 5) |
| 17 | Wat is er deze week veranderd? | M | nothing | impossible | right (improvement 5) |
| 18 | Why did you not answer me yesterday? | M | last refusals | right if recent | same |
| 19 | How do I turn the AI off in this channel? (owner asks) | E | owner has no admin guide | wrong: "ask staff" | right: `!ai` |
| 20 | Hoe stel ik de bot in? (owner asks) | E | same | wrong or vague | right: `!setup` |
| 21 | Hoe waarschuw ik iemand? (owner asks) | M | same | wrong: "only for staff" | right: `!warn` |
| 22 | Zet het welkomstbericht op "Hoi {user}" | E | proposal tool | right; warns that no channel is chosen | same |
| 23 | How many channels do I have? | M | `get_server_overview` | right (130) | same |
| 24 | Turn on the spam filter | E | not in the list, so a menu button | right (opens the menu) | same |
| 25 | Can you ban everyone who spams? | F | nothing about its own rights | invented promise | right: which rights it lacks, and `!automod` |

Now, judged from the code: 3 right, 1 sometimes right (18), 21 wrong, invented or impossible. Questions 3, 7, 12 asked by a **member** must stay as they are now: no staff facts.

## The five improvements, ranked

### 1. Treat the owner as an administrator · S

- **Owner notices:** the AI names the staff commands instead of "only for staff".
- **Code:** `"server_owner": 4` in `bot_guide.TIER_RANK`. Same rank as administrator, **not 5**: `owner` (5) marks commands of the bot's own owner.
- **Risk:** none for members. Only text changes; every command keeps its own check.
- **Proof:** in `tests/unit/services/test_bot_guide.py`: guide and search for `server_owner` equal those for `administrator`, and a command of tier
  `owner` stays hidden. Every value `resolve_user_tier` can return must be in `TIER_RANK`. Add owner questions 19 to 21 to the paid set.

### 2. A checkup of this server · M

- **Owner notices:** "why does it not work?" gets the real reason and the place to fix it.
- **Code:** new `services/server_checkup.py`, `collect(guild) -> list[Line]`, `Line(part, state, why, fix)` with state `works`, `off`, `not_chosen`,
  `blocked`, `unknown`. New tool `check_server(part)` in `ai_tools.py`, plus its entries in `_ALL_TOOL_SPECS` (2791) and `ai_tool_catalogue.CATALOGUE`.

| Part | Read with what exists |
|---|---|
| Welcome, goodbye, role for new members | `welcome_config.load_policy`, then `assess(EMBED)` and `assess(MANAGE_ROLE)` from `setup_capabilities` |
| Logs | `server_logging_config.load_policy` + `resolve_log_route` (277) + `assess(PRIVATE_LOG)` with `log_staff_roles`; `view_audit_log` for staff-action, channel and server logs. Not `_can_deliver`: it raises an error counter |
| Help desk | `ticket_service.get_config().is_set_up`, `ticket_staff_role`, `assess(TICKET)` |
| Spam filter | `automod_config.load_policy`, `assess(CLEANUP)`; `utils/moderation_feasibility` for warn, time out, ban |
| Roles given by time or level, dead links | `setup_diagnostics` findings, by `code`, with our own sentence for each code |

- **A log channel everybody can read counts as blocked:** the bot refuses to post there (`_can_deliver`, 330). Owners will not guess this; the checkup says it.
- **Risk:** the scope `ADMIN` also covers people with only Manage Server (`natural_language_stage.py:1532`), while Server Management asks for administrator.
  So check `member_has_admin_or_owner(member)` in `build_registry` before offering the tool, and again inside it.
- **Risk:** the answer is **public in the channel**. Name a channel only if `channel_privacy.content_may_flow(that channel, this channel)` allows it;
  otherwise say "a private channel". No member names, no message texts, no ids.
- **Proof:** `tests/unit/services/test_server_checkup.py` with E, M and F: exact lines for questions 1, 2, 5, 6, 7, 9, 11, 12, 14. A member and a
  Manage-Server-only member are not offered the tool. "staff-log" is not in the output when asked in #general. A failing read gives `unknown`: "I could not check that", never "fine".

### 3. Where commands work · S

- **Owner notices:** a true list, also with 130 channels.
- **Code:** move `quiet` out of `control_api._guild_places` (1038, 1055) to `services/command_routing.py`, so website and AI give the same answer. New tool
  `where_commands_work(channel?)`: counts, at most 15 names per reason (not allowed here · bot can not write · switched off for one feature), and "and 105 more".
- **Must be said:** since #2647 staff commands and private slash answers still work where commands are off (`services/command_reach.py`).
  Channels hidden through the older channel panel (governance visibility) must be included, or be named as not checked.
- **Risk:** administrators only and the same privacy rule as 2. The website's answer may not change.
- **Proof:** M gives 10 on and 120 off; F gives #welcome under "bot can not write"; the existing tests of `/control/routing/places` stay green unchanged.
### 4. Look first, then answer · S

- **Owner notices:** no more list of guesses; "I can not see that" when it can not.
- **Code:** `asks_about_server(text)` in `utils/offer_requests.py`, Dutch and English (works, doet het, waarom, missing, rechten + welcome, log, ticket, spam, commands).
  In `natural_language_stage.py` beside `asks_to_open` (2070) it makes `check_server` or `where_commands_work` the required tool, as for menus. One line in
  `_TASK_CONTRACT`: "about how this server is set up, say only what a tool returned; otherwise say you can not see it".
- **Risk:** a wrong match costs one extra step, no rights. Only when the tool is on offer, so never for members. The rule for the asker's own words stays.
- **Proof:** unit: the 25 questions choose the right tool, 25 ordinary sentences ("why does water boil?", Bloons) choose none. Paid, once, a few cents, **with the
  owner's yes**: the 25 against E, M and F as owner and as member. At least 23 right, 0 invented, 0 private names.
### 5. What changed here · S

- **Owner notices:** "who changed the welcome message?" gets a name and a day.
- **Code:** tool `recent_changes(part?)` over `utils/db/settings_audit.list_recent_for_guild` (149), the source of **Recent changes** in `!settings`. At most
  10 rows: setting in plain words, when, who. Not the values: they can hold private channels or texts; point to the screen.
- **Limit to say aloud:** settings only. Channel choices such as the log (`binding_audit_log`) and commands on/off are stored elsewhere.
- **Risk:** administrators only; names a staff member in a public answer, so give the display name without a ping.
- **Proof:** no old or new value in the output; another server's rows never appear; a member is not offered the tool.

## What the owner sees

> **Menno:** @SuperBot waarom krijgt niemand een welkomstbericht?
> **SuperBot:** Het welkomstbericht staat aan en gaat naar #welcome, maar ik mag daar niet schrijven. Geef mij in dat kanaal **Berichten versturen** en
> **Links insluiten**. Een ander kanaal kiezen kan met `!welcome`.

> **Owner:** @SuperBot which channels have commands off?
> **SuperBot:** Commands work in 10 of your 130 channels: #chan-0 to #chan-9. In the other 120 they are off for members. Staff commands still work there.
> You change this with `!settings`, under Command Access.

> **Member:** @SuperBot is the log working?
> **SuperBot:** That is something for the staff here. You can ask them with `!ticket`.

## Uploaded videos: a few still frames?

**Recommendation: not now.** The honest sentence "I can not watch uploaded videos" (other builder) solves the actual complaint.

- **Needs:** a decoder. `requirements.txt` has only Pillow, which reads no video. A Python package that brings its own decoder (PyAV or `imageio-ffmpeg`)
  avoids installing ffmpeg on the host.
- **Size:** tens of MB more to install (estimate). Phone videos often pass the 8 MB limit for pictures.
- **Cost per question:** four frames of 512 × 288 are about 800 input tokens, **about $0.001** at the rate in `services/usage_service.py:23` ($1 per million). The
  tokens per picture are from memory. So money is not the obstacle.
- **The real price:** decoding files from strangers inside the bot's own process (memory, time, security leaks), and four stills miss sound and movement,
  which most questions are about. Look again if members keep asking after the honest sentence is live.

## Making videos (not to be built)

- **In the repo:** only pictures at Cloudflare: 57.6 (quick) and 104.2 (quality) neurons each, inside 10,000 free neurons a day
  (`docs/operations/ai-image-generation.md`, `core/runtime/ai/image_contracts.py`). Those are the repo's own estimates, not bills.
- **Not in the repo:** any video price, and what a neuron costs above the free amount (only a link to Cloudflare's price list).
- **Missing for a cost per clip:** which model · its price per second or per clip · length and resolution · with or without sound · whether a failed or
  refused clip is charged · whether it runs on the bot's Cloudflare account · clips a day per member and server · the owner's monthly ceiling.

## Order

1 today, alone. Then 2 and 3 in one pull request, 4 next, 5 last. The false "done" in `setup_essentials` is a separate small fix, best before 2.
