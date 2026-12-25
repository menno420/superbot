# Ready-made servers (wish 6)

> **Status:** `plan` — design of the ready-made servers, not built. The [plan](../wishes-plan-2026-12-25.md) cuts parts of it and wins. Read at main `629b44f5`, 2026-12-25. Source code and merged PRs win.

> Design only. Code read at main 629b44f5. Paths are under `disbot/` unless they start with `dashboard/` or `tests/`.
> "Proved" = run on the real code with a script in `work\templates\` or `work\setup\`; the rest was read.

## 1. Recommendation
One button in `/setup`: **Ready-made server**. Pick one of **four** kinds, see the exact list, press **Make it**. That is
`/setup` plus three presses. It is a new small module next to the setup steps. It creates through the audited services that exist, keeps a small record for resuming and undoing, and needs **no migration**.  
**Best argument against it:** the bot is in about 18 servers that already have channels, so few will ever need new ones, and a wrong guess about an existing channel annoys more than an empty server helps. Answer: a guess is only ever a suggestion on the preview, an existing channel is never renamed, moved, restricted or opened, and what works in it changes only after an extra press.

**With time for half:** PR 1 without "Change a line" and without "My own channels". Keep the preview, the logs and Undo.

## 2. What exists and what it really does
| Piece | What it really does | Verdict |
|---|---|---|
| `SERVER_PRESETS` (`services/automation_templates.py:446`): 7 presets | They look like templates but **make nothing**. Proved: every channel line is staged without a channel; `rules_channel`, `welcome_channel`, `counting.channel`, `economy.announce_channel` and `moderation.bot_command_channel` are not declared anywhere; every rule has no trigger; "Turn logging on" loses its name (the payload says `name`, `setup_operations.py:965` reads `setting_name`). `custom` is empty | dead, replace |
| `preview_preset` (`:708`) reuse check | only looks at `create_channel`/`create_role` lines; no preset has one | dead |
| `TEMPLATES` (`:365`): 11 of 14 offered | single automation rules, made switched off, and the text names a command that does not exist | not server templates; belongs to the schedule work |
| `views/setup/template_picker.py` | the **Choose Preset** button (`launcher.py:348`) opens those 11 rules | point the button here |
| `sections/preset_select.py` | puts the broken presets in the advanced setup's list | remove in PR 2 |
| `setup_role_templates.py` | 6 sets of label roles, checks for existing names, works | leave; not part of this |
| `setup_operations.apply_operations` (`:828`) | writes settings and channel choices through the audited services, and is the only place that may act for a delegated setup admin (`:771`) | **reuse for all settings and channel choices** |
| `setup_draft` + `final_review.py` | list of changes, checked and applied later; the owner sees internal words | not used: one yes is enough |
| `resource_provisioning.py` + its overview doc | makes one channel and binds it, only for declared slots. A mine or an arena is no slot | not used here |
| `ChannelLifecycleService.create_channels` (`channel_lifecycle_service.py:260`) | audited, can create staff-only, returns the ids. Never reuses: a taken name becomes `-2` | **reuse, extend** |
| `ServerTypeStep` (`essential_setup.py:593`) | the real "what kind of server" question: 4 sets of settings, no channels. It **replaces** existing choices and also writes `False`, so "Gaming" switches off invite blocking a server had chosen | fix in PR 2 |
| how owners reach it | Proved: the main button **Set up privately** with its default ticks opens only "Where can people use commands?". The kind of server is asked only under **All steps** or in the workspace | so the new button goes on the first screen |
| `channel_recommender.py`, `utils/channel_classify.py` | guesses by loose words. Proved: `general-announcements`, `team-chat` count as general, `video-games-talk` as games; `bloons` is unknown | too loose to act on; exact names instead |
| Website `_SETUP` (`dashboard/plain.py:275`) | 4 steps that save settings: greeting, staff, spam, log. Makes no channels, knows no kinds | stays |
| `channel_types.TYPES` + `set_place` | works; used only by the website's Channels page today | **reuse** |

**One existing path to extend?** Not the presets: their shape has no channel names, privacy or types, and all their content is wrong. Extend the *services* (create, apply, set place) and replace the presets.

## 3. The four kinds
🆕 = made when the server has none. 🔒 = only staff can see it. 📢 = members read, only staff and the bot write. "Works there" is a type from `channel_types.py`; "all" means nothing is written, so the channel follows the server.

| Channel (also recognised as) | Works there | The bot uses it for | 💬 Community | 🎮 Games | 🎈 Bloons | 🏡 Friends |
|---|---|---|---|---|---|---|
| `general` (chat, general-chat, main, main-chat, lobby, algemeen) | 💬 Chat only | - | ✓ | ✓ | ✓ | ✓ |
| `welcome` (welkom, arrivals, new-members) 📢 | - | greeting (`welcome.channel`) | ✓ | ✓ | ✓ | |
| `games` (bot-games, bot-commands, bots, bot, spelletjes) | all | winners of the week¹ | ✓ | | ✓ | ✓ |
| `mine` (mining, mines) | ⛏️ Mine | - | | ✓ | | |
| `wilds` (fishing, farm) | 🌲 Wilds | - | | ✓ | | |
| `arena` (duels, casino) | ⚔️ Arena | - | | ✓ | | |
| `adventures` (adventure, stories) | 🏰 Adventures | - | | ✓ | | |
| `winners` (leaderboard, leaderboards) 📢 | - | winners of the week | | ✓ | | |
| `bloons` (btd6, bloons-td-6, btd) | 🎈 Bloons | - | | | ✓ | |
| `bloons-news` (btd6-news) 📢 | - | new game versions² | | | ✓ | |
| `mod-log` (modlog, mod-logs, moderation-log, staff-log) 🔒 | - | warnings, timeouts, bans | ✓ | ✓ | ✓ | ✓ |
| `server-log` (activity-log, serverlog) 🔒 | - | joins, leaves, role changes | ✓ | ✓ | ✓ | same as `mod-log` |
| **At most new** | | | **5** | **9** | **7** | **3** |

¹ `leaderboard.winners_channel`, every Monday. ² `btd6.version_announce_channel`; the Bloons events of wish 4 can later use the same channel. New channels go into a category: **Community**, **Games**, **Bloons** or **Bot**; logs into **Staff** 🔒. An existing category with that exact name is used, but **Staff** only when it is already private; otherwise the logs stand without a category. No channel for the debug, info, warning and error logs: nothing is ever sent there.

| Switched on, only when never chosen | Community | Games | Bloons | Friends |
|---|---|---|---|---|
| Spam filter: spam, mass pings | ✓ | ✓ | ✓ | ✓ |
| Spam filter: invite links to other servers | ✓ | | | |
| Tell members why staff acted | ✓ | ✓ | ✓ | ✓ |
| Log: moderation, joins and leaves, role changes | ✓ | ✓ | ✓ | ✓ |
| Levels go faster (20-40 XP, every 30 s) | | ✓ | | |

A template **never writes "off"** for a setting. Message logging stays off (privacy); the owner can tick it later. Left out: "Support" (the help desk step does that) and "Just exploring" (that is not pressing the button).

## 4. The rules
1. **Which channel a line uses**, first match wins: what the feature uses now → what this template made earlier → an existing text channel with exactly that name or a name in brackets (lower case, emoji and separators stripped) → a new one. Two matches: the top one.
2. **A saved choice stays.** A setting counts as never chosen only when `resolve_setting(...).provenance == "default"`. Groups go together: one stored XP value leaves all XP; a stored `automod.enabled` or `logging.enabled = false` leaves that whole group. A saved log channel that is gone or closed to the bot (`resolve_log_route` → `None, False`) is left and named on the preview.
3. **What works where** is written on channels the template makes. Existing channels get it only with "My own channels: on" and only when they have no choice of their own. Something the whole server switched off is **left out** of the write. Proved: writing the full Bloons type would turn Bloons back on in a server that has it off. The "on" values must be written too: with only the "off" values, mining does not work in the mine, because the group `games` is off there.
4. **Commands limited to chosen channels** (`selected_channels`): new game channels would be dead. They are added with `add_allowed_channel` and the preview says so. "Off for members" stays off, and the preview says so.
5. **Logs never open.** New: `log_channel_overwrites` at creation, so there is no public moment. Existing: only if `assess(Action.PRIVATE_LOG)` passes, checked again right before saving. A readable `#mod-log` is not used and not changed.
6. **Pressing twice:** `acquire_setup_apply_lock` (`setup_operations.py:79`); a second press answers "I'm already making it."
7. **Shown is made.** On **Make it** the plan is computed again. If it differs from the one shown, nothing happens and the new list appears.
8. **Restart halfway:** the record is saved after every channel. The name and line are saved just before making it, so a stop between making and saving is found by that name (also `mod-log-2`). `/setup` then says so, and **Make it** does only the rest. The bot never continues by itself.
9. **A channel the owner deleted later** is not made again unless they ask for it with "Change a line".
10. **One failure** does not stop the rest; it is listed at the end. Before starting: stop if the server would pass 500 channels.
11. **Who:** the server's owner or a delegated setup admin (`setup_access.can_apply_setup`), checked at every press.

## 5. The screens (private message, works on a phone)
**First `/setup` screen** gets a green button, first in its second row: `🧩 Ready-made server`

**Screen 1**
> **🧩 What kind of server is this?**
> I make the channels, a private log for your staff, and switch on the right things. You see the full list first. Nothing happens until you say yes.
>
> 💬 **Community** · talking, a greeting and one place for games
> 🎮 **Games** · a mine, wilds, an arena and adventures, each in its own channel
> 🎈 **Bloons** · Bloons answers and news, and one place for the other games
> 🏡 **Small friends' server** · three channels, nothing more

`💬 Community` `🎮 Games` `🎈 Bloons` `🏡 Friends` / `Cancel`  
**Screen 2, Games in a server that already has #general and #mining**
> **🎮 Games · this is what I will do**
> **Use what you have (2)**
> #general · stays as it is
> #mining · stays as it is
> **Make new (7)**
> #welcome · greets new members · only staff can write
> #wilds · fishing, creatures and the farm
> #arena · duels and card games
> #adventures · stories to play together
> #winners · winners of the week, every Monday · only staff can write
> 🔒 #mod-log · warnings, timeouts and bans
> 🔒 #server-log · who joins, leaves or gets a role
> **Switch on**
> Spam and mass ping filter · tell members why staff acted · faster levels
> **Stays as you chose it**
> Invite links
>
> 🔒 Only you, administrators and @Moderator can see these. Nothing you have is renamed, moved or deleted. You can undo this later.

`✅ Make it` `Back` / `My own channels: stay as they are` / menu `Change a line…`

- Without a moderator role the lock line reads: "Only you and administrators can see these. Choose a staff role later with **All steps** in /setup."
- `My own channels` pressed: button "My own channels: set up too"; the lines become "#mining · only mining and crafting" and "#general · only talking, no games". It appears only when there is an existing channel it would change.
- Extra lines only when true: "⚠️ Everyone can read your #mod-log, so I don't use it. I make #mod-log-2 for staff." · "Commands work only in the channels you chose. I add the new game channels to that list." · "Bloons is switched off in this whole server. That stays so."

**Change a line…** (at most 11 options) opens: "**#arena** · duels and card games. Where should it be?" with a channel menu and `Make a new one` `Leave it out` `Back`. The choice shows on screen 2 and lasts until the message closes.  
**Few rights** (no Manage Channels): the "Make new" part is replaced by
> **I can't make channels here (7 left out)**
> Give SuperBot's role **Manage Channels** in Server Settings → Roles and press **Check again**, or go on with the channels you have.

`✅ Use what I have` `Check again` `Back`. Without Manage Messages the spam filter line reads "Spam filter: needs **Manage Messages**, left out". If nothing can be done, there is no green button.  
**Working:** "🧩 Making your server… 4 of 7" (buttons gone, updated after each channel).

**Done**
> **✅ Your Games server is ready**
> Made: #welcome #wilds #arena #adventures #winners 🔒 #mod-log 🔒 #server-log
> Switched on: spam and mass ping filter, reasons for members, staff log, faster levels
> Try it: go to #arena and type `!rps`
> **Next:** choose who your staff is and set up a help desk with **All steps** in /setup.

`Undo` `Close`. When something failed: title "🧩 Almost ready", plus "Not made: #arena (Discord said no). Press **Try again**." and `Try again`.  
**Later, `Ready-made server` again**
> **🎮 This is a Games server** · made by @Menno on 25 December
> Made here: #welcome #wilds #arena … You can add another kind; what you have stays.

`Undo` `Another kind` `Close`. After a restart halfway: "**⏸️ I stopped halfway: 4 of 7 are made.** Press **Go on** to see what is left." `Go on` `Undo` `Close`  
**Undo**
> **Undo the Games server?**
> I delete these empty channels: #wilds #arena #winners. **This cannot be taken back.**
> I keep these, because something was written there: #welcome #adventures 🔒 #mod-log 🔒 #server-log. Delete them yourself if you don't want them.
> The bot stops using all of them, so the greeting and the staff log stop. Your spam filter stays on. Channels you already had are not deleted.

`Delete and undo` (red) `Keep everything`

Undo deletes a channel only when it made it **and** `last_message_id is None` at that moment, so a log with history is never lost. It puts back "what works where", the command list and channel choices only where they are still what the template set. A category goes only when it made it and it is empty. Spam filter, reasons and levels stay.

## 6. Website, first version
It makes nothing. One line in the finish list of `dashboard/templates/setup.html:60`: "**Want ready-made channels?** Type `/setup` in Discord and press Ready-made server." The Channels page shows the result by itself, because it reads the same choices. Making channels from the website would be a new power in `control_api.py`; later it can call the same `plan` and `make`, with the person checked there.

## 7. Code
**New `services/server_templates.py`** (about 380 lines, no import from `views`)
- `Slot(key, name, also, about, type, staff_only, read_only, uses, category)`, `Kind(slug, emoji, name, about, slots, turn_on)`, `KINDS`
- `Line(slot, action, channel_id, name, note)` with action `use | make | leave | cannot`; `Plan(kind, lines, turn_on, stays, notes)`; a frozen `Plan` compares with `==` (rule 7)
- `async plan(guild, kind, *, changes=None, own_channels=False) -> Plan`: reads only
- `async make(guild, member, plan, *, progress) -> Result`: lock → plan again → for each line: create, **save record**, `set_place`, use → settings
- `async undo_plan(guild) -> UndoPlan`, `async undo(guild, member, undo_plan) -> Result`: same lock; deletes with `ChannelLifecycleService.apply("delete", confirmed=True)`
- `async record(guild_id) -> Record | None`
- Settings and channel choices go as `SetupOperation`s through `apply_operations`: it decides about delegated admins, and a test forbids doing that elsewhere. Types go through `command_routing.set_place` (`command_routing.py:462`), minus `off_for_server` (`:525`).
- Older choices that must count as chosen: `btd6_version_announce.get_channel_id`, `server_logging.resolve_log_route` (`:277`).

**New `views/setup/server_template.py`** (about 280 lines): `KindView`, `PreviewView`, `ChangeLineView`, `DoneView`, `UndoView`, all `BaseView`, owner check on every press. No service that writes is imported at the top (existing test).

**Record, no migration:** one row in `guild_settings` (key `SERVER_TEMPLATE_RECORD`, new file `utils/settings_keys/server_template.py`), written only by the service, as `tournament_state_service.py:79` does for its state. It is not a setting, so it has no `SettingSpec` and shows on no page:
`{"v":1,"kind":"games","state":"making|done","by":1,"at":"…","making":{"line":"arena","name":"arena"},"made":{"arena":123},"categories":[9],"places":{"123":{"before":{},"after":{}}},"uses":[["welcome","channel",77]],"allowed":[123]}`

| Changed file | What |
|---|---|
| `services/channel_lifecycle_service.py:260, 444, 495` | `create_channels` gets optional `topic` and `category_overwrites` (a new **Staff** category is private too); old callers unchanged |
| `views/setup/access.py:128, 170, 258` | the new button and its action, behind the same check as the others |
| `views/setup/launcher.py:353` | **Choose Preset** opens screen 1; its `custom_id` stays, because old messages still have the button |
| `tests/unit/invariants/test_no_direct_settings_keys_writes.py:51` | allow the new service, with the reason |
| `dashboard/templates/setup.html:60` | the one line (website) |
| PR 2: `views/setup/essential_setup.py:487, 593` | `ServerTypeStep` writes only what was never chosen and never writes `False`. **Another builder is in this file now: start after that merge** |
| PR 2: `views/setup/template_picker.py`, `sections/preset_select.py`, `sections/__init__.py:30, 43`, `automation_templates.py:371-773`, `setup_operations.py:866-998` | remove the dead presets and their tests, after checking that no saved draft or the "Quick" depth (`depth_panel.py:48`) still needs the section |

## 8. Tests
1. Every kind: names valid and unique, types exist in `TYPES`, every use is a declared binding or setting, at most 11 lines, preview under 4096 characters.
2. `plan` writes nothing and creates nothing (services mocked, no call).
3. Full server: every line reuses, 0 made. `general-announcements` and `video-games-talk` are not taken; `💬・general` is.
4. Public `#mod-log`: not used, not changed, `#mod-log-2` shown and made. Every new log and the Staff category deny `@everyone` in the create call itself.
5. An existing log that becomes public between preview and press: not used.
6. Stored `automod.enabled=false`, one stored XP value, saved greeting or log channel: nothing written there. No template ever writes `False` to a setting.
7. Bloons off for the server: no write turns it on. `#mine`: mining works, fishing does not.
8. `selected_channels`: new game channels added, the old list kept. "Off for members": unchanged.
9. Two presses at once: one set of channels. Make it again after done: nothing made, nothing written.
10. Stop after channel 3, new process: the rest is made, no doubles; also when the stop falls between creating and saving.
11. Plan changed since shown: nothing made, new preview. Owner-deleted channel is not made again.
12. No Manage Channels, no Manage Messages, one refusal by Discord, 500 channels: the texts above and a correct record.
13. Undo: only empty, own channels deleted; a log with one message kept; a choice changed since stays; spam filter still on; pressing twice is safe.
14. An administrator who is no delegate, and one who lost it after opening: refused. A delegated admin works.
15. Existing setup wording test covers the new view file. Afterwards one live run on Menno's own test server: empty, full, and with few rights.

## 9. PRs
- **PR 1, the feature:** service, view, record, button, launcher, website line, tests 1-15. Useful alone.
- **PR 2, clean up:** `ServerTypeStep` stops replacing choices, dead presets go. Only after the other builder's merge.

**Owner choice (default A):** A = `general` in a new server stays open for games until the owner presses "My own channels". B = in a server with three text channels or fewer that button starts on. A keeps the rule "your own channels stay as they are" without exceptions.

**Not checked:** how long seven new channels take in Discord, and whether a hosting restart overlaps two running bots (the lock is per process; the exact-name rule limits the damage).
