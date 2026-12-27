# Fewer settings (main 9aa8b706, counts from the backup of 2026-12-24 18:24 UTC, 18 servers)

> **Status:** `plan` — every setting with how many of 18 servers changed it (backup of 2026-12-24), and what may go. Read at main `629b44f5`, 2026-12-25. Source code and merged PRs win.

**Recommendation:** remove little. Fix the empty log channels first (2), then items 1, 3, 4. Most switches are either changed by a live server, protection, or too new to judge.
**Best argument against:** 0 changes mostly means nobody found the setting. Removing it saves one row on a screen and costs a choice later.
**If only half the time:** do 1 and 2.

## Table: scalar settings (all in `guild_settings`, so "0" is a real zero)
"servers stored" = servers with a stored value (a value equal to the default counts). Discord: `!settings` > feature (some also have own screens). Website: the control panel lists all of these ("panel"); "setup" = also a first-setup step (dashboard/plain.py:270-350). The control site is not switched on, so nobody uses it yet. Line = disbot/cogs/<feature>/schemas.py.

| feature.setting (stored key) | default | what it does | Discord | website | servers stored | verdict | schemas.py line |
|---|---|---|---|---|---|---|---|
| ai.ai_enabled | off | AI on at all | !settings | panel | 11 (false,true) | keep: changed | 126 |
| ai.ai_natural_language_enabled | off | bot answers ordinary messages | !settings | panel | 10 (false,true) | keep: changed | 140 |
| ai.ai_default_provider | unset (bot's choice) | which AI company answers | !settings | panel | 8 | keep: changed | 154 |
| ai.ai_default_model | empty | exact AI model | !settings | panel | 1 ((empty)) | keep: changed | 171 |
| ai.ai_minimum_level_default | 2 | XP level needed to talk to the bot | !settings | panel | 2 (1,2) | keep: changed | 183 |
| ai.ai_cooldown_seconds | 30 | wait between answers per member | !settings | panel | 1 (120) | keep: changed | 198 |
| ai.ai_fresh_user_mention_allowance | 1 | free tries below that level | !settings | panel | 2 (0,5) | keep: changed | 212 |
| ai.ai_guild_instruction_profile | empty | how the bot should behave, own words | !settings | panel | 1 | keep: changed | 226 |
| ai.ai_memory_window_minutes | 0 (last 10 msgs) | how far back it reads | !settings | panel | 3 (120,30) | keep: changed | 241 |
| ai.ai_memory_channel_scan_enabled | off | may re-read channel history | !settings | panel | 3 (true) | keep: changed | 260 |
| automod.enabled | off | filters on at all | !settings | panel+setup | 8 (true) | keep: protection | 135 |
| automod.spam_enabled | off | remove message bursts | !settings | panel+setup | 7 (false,true) | keep: protection | 148 |
| automod.invites_enabled | off | remove invite links | !settings | panel+setup | 7 (false,true) | keep: protection | 157 |
| automod.caps_enabled | off | remove shouting | !settings | panel+setup | 7 (false,true) | keep: protection | 166 |
| automod.mentions_enabled | off | remove mass pings | !settings | panel+setup | 6 (true) | keep: protection | 175 |
| automod.cross_channel_spam_enabled | off | bursts over several channels | !settings | panel | 1 (true) | keep: protection | 184 |
| automod.duplicate_enabled | off | repeated same message | !settings | panel | 0 | keep: protection | 197 |
| automod.spam_count | 5 | messages that count as a burst | !settings | panel | 1 (3) | keep: protection | 210 |
| automod.spam_window_seconds | 7 | burst window (s) | !settings | panel | 1 (10) | keep: protection | 224 |
| automod.caps_percent | 70 | % capitals | !settings | panel | 0 | keep: protection | 235 |
| automod.mentions_count | 4 | pings that are too many | !settings | panel | 0 | keep: protection | 249 |
| automod.cross_channel_spam_count | 4 | cross-channel burst size | !settings | panel | 0 | keep: protection | 260 |
| automod.duplicate_count | 3 | repeats allowed | !settings | panel | 0 | keep: protection | 274 |
| automod.exempt_roles | none | roles never filtered | !settings | panel | 0 | keep: protection | 288 |
| automod.exempt_channels | none | channels never filtered | !settings | panel | 0 | keep: protection | 300 |
| image_moderation.enabled | off | picture filter on | !settings | panel | 1 (true) | keep: protection | 96 |
| image_moderation.sexual_enabled | on | remove sexual pictures | !settings | panel | 1 (true) | keep: protection | 109 |
| image_moderation.violence_enabled | on | remove violent pictures | !settings | panel | 1 (true) | keep: protection | 118 |
| image_moderation.harassment_enabled | off | remove harassing pictures | !settings | panel | 2 (false,true) | keep: protection | 127 |
| image_moderation.hate_enabled | on | remove hateful pictures | !settings | panel | 1 (true) | keep: protection | 136 |
| image_moderation.threshold_percent | 80 | how sure it must be | !settings | panel | 0 | keep: protection | 145 |
| image_moderation.exempt_roles | none | roles not scanned | !settings | panel | 0 | keep: protection | 159 |
| image_moderation.exempt_channels | none | channels not scanned | !settings | panel | 0 | keep: protection | 171 |
| security.enabled | off | raid protection on | !settings | panel | 3 (true) | keep: protection | 95 |
| security.alert_channel | none | where staff get warned | !settings | panel | 2 | keep: protection | 109 |
| security.raid_enabled | off | watch for join floods | !settings | panel | 3 (true) | keep: protection | 123 |
| security.raid_join_count | 10 | joins that mean a raid | !settings | panel | 1 (5) | keep: protection | 132 |
| security.raid_window_seconds | 60 | in how many seconds | !settings | panel | 0 | keep: protection | 144 |
| security.raid_slowmode_channel | none | channel to slow down | !settings | panel | 1 | keep: protection | 156 |
| security.raid_slowmode_seconds | 10 | slowmode length | !settings | panel | 0 | keep: protection | 169 |
| security.raid_lockdown_seconds | 300 | how long it lasts | !settings | panel | 0 | keep: protection | 181 |
| security.age_enabled | off | check account age | !settings | panel | 2 (true) | keep: protection | 194 |
| security.age_min_days | 7 | minimum age (days) | !settings | panel | 0 | keep: protection | 203 |
| security.age_action | alert | warn staff or kick | !settings | panel | 0 | keep: protection | 215 |
| moderation.warn_threshold | 3 | warnings before punishment | !settings | panel+setup | 0 | keep: protection | 189 |
| moderation.warn_timeout_minutes | 10 | that timeout (min) | !settings | panel | 0 | keep: protection | 201 |
| moderation.warn_escalation_action | timeout | which punishment | !settings | panel | 0 | keep: protection | 213 |
| moderation.dm_on_action | off | DM the punished member | !settings | panel+setup | 7 (false,true) | keep: protection | 230 |
| moderation.dm_actions | all four | which actions DM | !settings | panel | 0 | keep: protection | 244 |
| moderation.dm_template | built-in | own DM text | !settings | panel | 0 | keep: protection | 259 |
| moderation.require_reason | off | reason required | !settings | panel | 2 (true) | keep: protection | 272 |
| moderation.ban_delete_message_days | 0 | delete messages on ban | !settings | panel | 0 | keep: protection | 285 |
| moderation.max_timeout_minutes | 40320 | longest timeout | !settings | panel | 0 | keep: protection | 299 |
| moderation.post_action_cleanup | none | sweep after kick/ban | !settings | panel | 0 | keep: protection | 316 |
| moderation.post_action_cleanup_limit | 100 | how many messages to sweep | !settings | panel | 0 | keep: protection | 331 |
| moderation.public_log_actions | none | announce punishments | !settings | panel | 1 | keep: protection | 348 |
| moderation.public_log_channel | none | where | !settings | panel | 1 | keep: protection | 363 |
| moderation.moderator_role (`moderator_tier_role_id`) | none | role that may moderate | !settings | panel+setup | 6 | keep: protection | 386 |
| moderation.trusted_role (`trusted_tier_role_id`) | none | "trusted" role (no effect found) | !settings | panel | 1 | keep: protection | 401 |
| logging.enabled | off (on for new servers) | log on | !settings | panel+setup | 8 (true) | keep: protection | 115 |
| logging.auto_create_channels | off | create missing log channel | !settings | panel | 2 (true) | keep: protection | 129 |
| logging.messages_enabled | off | log edits/deletes | !settings | panel+setup | 7 (false,true) | keep: protection | 148 |
| logging.members_enabled | off (on new) | log joins/leaves | !settings | panel+setup | 7 (true) | keep: protection | 161 |
| logging.roles_enabled | off (on new) | log role changes | !settings | panel+setup | 7 (true) | keep: protection | 170 |
| logging.moderation_enabled | off (on new) | log bans/kicks | !settings | panel+setup | 0 | keep: protection | 186 |
| logging.channels_enabled | off (on new) | log channel changes | !settings | panel | 0 | keep: protection | 201 |
| logging.server_enabled | off (on new) | log server changes | !settings | panel | 0 | keep: protection | 214 |
| logging.voice_enabled | off | log voice joins | !settings | panel | 0 | keep: protection | 228 |
| logging.event_routing | combined | one log channel or split | !settings | panel | 0 | keep: protection | 240 |
| logging.ignored_channels | none | channels not logged | !settings | panel | 0 | keep: protection | 259 |
| logging.ignored_users | none | members not logged | !settings | panel | 0 | keep: protection | 272 |
| cleanup.spam_window_seconds | 15 | duplicate window for !cleanuphistory | !settings | panel | 0 | keep: protection | 60 |
| welcome.enabled | on | welcome on at all | !settings | panel+setup | 7 (true) | keep: changed | 133 |
| welcome.join_enabled | on | greet joiners | !settings | panel+setup | 7 (true) | keep: changed | 146 |
| welcome.leave_enabled | off (on for new servers) | goodbye message | !settings | panel | 2 (false,true) | keep: changed | 155 |
| welcome.channel | none | where | !settings | panel+setup | 7 | keep: changed | 167 |
| welcome.join_message | built-in | greeting text | !settings | panel+setup | 0 | keep (content/own text) | 180 |
| welcome.leave_message | built-in | goodbye text | !settings | panel | 0 | keep (content/own text) | 193 |
| welcome.entry_role | none | role on join | !settings | panel | 4 | keep: changed | 206 |
| welcome.card_enabled | off | picture card | !settings | panel+setup | 1 (true) | keep: changed | 220 |
| welcome.dm_enabled | off | also greet by DM | !settings | panel | 0 | keep (off feature) | 233 |
| welcome.dm_message | built-in | DM text | !settings | panel | 0 | keep (content/own text) | 246 |
| welcome.min_account_age_days | 0 | skip brand-new accounts | !settings | panel | 1 (0) | keep: protection | 259 |
| welcome.delete_after_seconds | 0 (keep) | delete greeting later | !settings | panel | 0 | keep (off feature) | 274 |
| xp.xp_min | 15 | least XP per message | !settings | panel | 7 (15,20,9999) | keep: changed | 73 |
| xp.xp_max | 25 | most XP per message | !settings | panel | 7 (25,40,9999) | keep: changed | 82 |
| xp.xp_cooldown | 60 | wait between XP (s) | !settings | panel | 6 (30,35,60) | keep: changed | 91 |
| role.time_roles_stack | off | keep all time roles | !settings | panel | 4 (false,true) | keep: changed | 36 |
| role.xp_roles_stack | on | keep all level roles | !settings | panel | 1 (true) | keep: changed | 49 |
| role.reaction_roles_enabled | on | emoji reaction roles | !settings | panel | 1 (true) | keep: changed | 62 |
| counters.enabled | on | member counters on | !settings | panel | 2 (true) | keep: changed | 82 |
| counters.total_channel | none | channel showing total | !settings | panel | 2 | keep: changed | 95 |
| counters.humans_channel | none | channel showing people | !settings | panel | 1 | keep: changed | 108 |
| counters.bots_channel | none | channel showing bots | !settings | panel | 1 | keep: changed | 118 |
| counters.total_template | 👥 Members: {count} | name text | !settings | panel | 0 | keep (content/own text) | 128 |
| counters.humans_template | 🧑 Humans: {count} | name text | !settings | panel | 0 | keep (content/own text) | 137 |
| counters.bots_template | 🤖 Bots: {count} | name text | !settings | panel | 0 | keep (content/own text) | 146 |
| karma.enabled | on | thank-you points on | !settings | panel | 0 | CAN GO | 75 |
| karma.cooldown_seconds (`karma_cooldown`) | 3600 | wait before thanking same person | !settings | panel | 0 | CAN GO | 87 |
| karma.daily_cap | 10 | thanks per day | !settings | panel | 0 | CAN GO | 101 |
| karma.reaction_emoji | empty (off) | thank by reacting | !settings | panel | 0 | keep (off feature) | 112 |
| proof_channel.giveaways_enabled | on | staff can run giveaways | !settings | panel | 3 (false,true) | keep: changed | 119 |
| proof_channel.giveaway_grant_proof | on | winners get proof channel | !settings | panel | 0 | CAN GO (merge, new 12-21) | 134 |
| proof_channel.giveaway_proof_minutes | 60 | how long (0 = until staff end) | !settings | panel | 1 (60) | keep: changed | 146 |
| swearjar.enabled | off | count swearing | !settings | panel | 3 (false,true) | keep: changed | 47 |
| swearjar.use_default_words | on | built-in word list | !settings | panel | 0 | too new to judge (12-21) | 60 |
| swearjar.extra_words | none | own words | !settings | panel | 2 ((empty),(other)) | keep: changed | 72 |
| swearjar.fine | 0 | coins per word | !settings | panel | 0 | too new to judge | 85 |
| swearjar.react | on | react with a jar | !settings | panel | 1 (true) | keep: changed | 100 |
| uwulock.enabled | off | speech styles on | !settings | panel | 4 (false,true) | keep: changed | 86 |
| uwulock.default_minutes | 10 | usual length | !settings | panel | 0 | too new to judge (12-21) | 102 |
| uwulock.max_locked | 10 | members locked at once | !settings | panel | 0 | too new to judge | 116 |
| uwulock.default_style | uwu | usual style | !settings | panel | 0 | too new to judge | 130 |
| uwulock.strength | standard | how strong | !settings | panel | 0 | too new to judge (12-22) | 145 |
| quiz.members_can_host | on | members may start a quiz | !settings | panel | 1 (true) | keep: changed | 38 |
| quiz.question_seconds | 20 | answer time | !settings | panel | 0 | too new to judge (12-23) | 50 |
| quiz.topics_off | none | topics switched off | !settings | panel | 1 ((empty)) | keep: changed | 65 |
| adventure.members_can_start | on | members may start | !settings | panel | 0 | too new to judge (12-24) | 25 |
| adventure.ai_storyteller | on | AI tells the story | !settings | panel | 0 | too new to judge (12-24) | 37 |
| blackjack.default_entry_fee | 0 | tournament fee when none typed | !settings | panel | 0 | CAN GO | 29 |
| rps_tournament.default_entry_fee (`rps_default_entry_fee`) | 0 | tournament fee when none typed | !settings | panel | 0 | CAN GO | 34 |
| deathmatch.turn_timeout | 60 | seconds per duel move | !settings | panel | 0 | CAN GO | 33 |
| leaderboard.picture_style | auto | background of rankings | !settings | panel | 1 | keep: changed | 41 |

## Table: switches stored elsewhere

| switch | default | what it does | Discord | website | servers | verdict |
|---|---|---|---|---|---|---|
| ai_guild_policy.enabled / natural_language_enabled | off / off (039_ai_policy.sql:44-45) | stored copy of the two AI switches | !ai | via ai settings | 8 on, 3 off / 7 on, 4 off | keep |
| ai_guild_policy.mention_only | off (110_ai_mention_only.sql:13) | answer only when @mentioned | AI server page (views/ai/policy/server.py:112) | none found | 1 on (10 at default row) | keep |
| ai_guild_policy.see_images | off (111_ai_see_images.sql:9) | AI looks at pictures | AI pictures page (views/ai/policy/pictures.py:55) | none found | 0 on | keep: days-old feature, privacy choice |
| AI per channel mode; per role bypass cooldown | inherit; off (039:104) | where/who | AI pages | unknown | unknown | keep |
| AI ready answers enabled | on (102) | one saved answer | AI pages | unknown | unknown | keep |
| command access mode | all channels (utils/db/command_access.py:31) | where commands work | setup/access screens | panel | 3 selected, 4 all | keep |
| delete_blocked_commands | off (096) | delete blocked command messages | access screen | unknown | unknown | keep |
| command routing (feature on/off per server/category/channel) | on (services/command_routing.py) | turn a feature off | setup / features | panel | 3 | keep |
| subsystem_visibility | inherit (004:17) | older hide/show per place | governance | unknown | 1 | keep |
| cleanup policy: delete invalid / failed commands, after 5 s | on/on/5 (004:29-31) | tidy command mistakes | !cleanup | unknown | unknown | protection |
| word filter strict | off (097) | harder word matching | cleanup screen | unknown | unknown | protection |
| ticket enabled / ping staff / max open | on / on / 1 (098) | help desk | !ticketsetup | unknown | unknown | keep |
| starboard enabled / self-star | on once set up / off (083, 084) | hall of fame | !starboard panel | unknown | unknown | keep |
| counting: taking turns / reset on wrong | off / off (cogs/counting/_channel_manager.py:58,66) | per counting channel | counting panel | unknown | unknown | keep |
| role menu show counts; role exemptions xp/time | off (103, 052) | per menu/role | role screens | unknown | unknown | keep |
| automation rules enabled | off (032) | scheduled jobs | no owner screen | none | 0 rules | keep (wish 3 builds on it) |
| help overlay hidden entries; feature-flag and capability overrides | none | display / operator | help editor / operator | help: panel; others unknown | unknown | keep |

Personal preferences (help look, invites) are per member, not per server: left out.

Channel pickers (bindings table; not switches): economy log 14, mod 10, events 6, xp announce 5, cleanup 5, audit/debug/warning/error/info 4 each, weekly winners 1, member/message/role 1 each. ai.audit_log_channel, btd6 version/strategy and proof channel: 0.

## Recommended removals and merges

1. **Remove "AI audit log channel".** It promises posts that never come: declared at disbot/cogs/ai/schemas.py:105-118, and no code reads it (only comments; utils/db/ai.py:13). 0 servers bound. Also update parity/goldens/ai/sweep_ai_settings.json:247. Owner sees: one picker less under !settings > AI.
2. **Stop offering debug / info / warning / error log channels (a bug).** Nothing posts to them: `log_event` only picks "mod" or "cleanup" (services/server_logging.py:664 via `_channel_kind_for_action`), events use events/message/member/role (:1333), audit uses audit (:797). The slots exist (:176-181) and the setup preset creates channels for them (views/setup/sections/logging_presets.py:99-124). 4 servers have them bound, so keep the stored rows and delete no Discord channel; hide an empty slot and drop the four from the preset. No protection is lost. Screen: log channels = Staff log, Cleanup, Audit, Events (or Messages/Members/Roles). One line for the 4 servers: "Nothing is sent to #debug-logs. You can delete it."
3. **Remove the two "tournament entry fee" settings.** Fixed at 0; staff type a fee in the command (cogs/blackjack_cog.py:520-531, cogs/rps_tournament_cog.py:180). Blackjack schemas.py:29, RPS :34. 0 servers, there since May.
4. **Remove the duel "seconds per move" setting.** Fixed 60 (cogs/deathmatch_cog.py:403; schemas.py:33). 0 servers.
5. **Thank-you points: remove "wait time" and "daily limit".** Fixed 1 hour and 10 a day (services/karma_config.py:42; cogs/karma/schemas.py:87,101). 0 servers, since June. The limits stay, only the knobs go.
6. **Thank-you points on/off: use the Features switch instead (optional).** cogs/karma/schemas.py:75, 0 servers. Only after the reaction listener also obeys that switch: today it checks only `policy.enabled` and the emoji (cogs/karma_cog.py:136-137), and karma is not in STAGE_FEATURES (services/command_routing.py). Cut this first.
7. **Giveaways: one choice instead of two.** "Winners' proof channel: Off / 15 min / 1 hour / 1 day / until staff close it". Off = grant_proof false, others = proof_minutes (cogs/proof_channel/schemas.py:134,146). grant_proof 0 servers (new, 12-21); the 1 server with 60 keeps "1 hour". Keys stay.
8. **AI memory: one choice instead of two.** "Remembers: last 10 messages / 15 min / 30 min / 1 h / 2 h", looking back turned on with any time (cogs/ai/schemas.py:241,260; services/ai_memory_service.py:65-85). 3 servers stored each, scan only ever "true". First check they are the same 3: a server with a time but no scan choice would start reading history.
9. **Welcome: show "on" and "greet joiners" as one switch** (cogs/welcome/schemas.py:133,146). All 7 stored values are "true", so nothing can be removed; keep both keys and hide the main switch on screen, showing it only if it is off.

Protection (automod, pictures, raids, moderation, log, cleanup): no removals proposed.

## Belonging together (screen grouping only)
Level roles + time roles "keep old roles" (opposite defaults: xp keeps, time does not; 1 and 4 servers, do not align them); XP least/most/wait; three counter name texts behind one "Change names" button (keep: a Dutch server needs them).

## Outdated-looking defaults: change for new servers only
Never edit the SettingSpec default: every server without a stored value would change. Write new values once on join (services/new_server_defaults.py:18; today it only writes "on" switches, so it needs a value per entry).
- XP wait 60 s: 6 of 7 servers that saved it use values among 30/35/60 (how many per value: unknown). Lowering the default to 30 would speed up XP for up to 12 servers that never chose.
- AI level 2: 2 servers chose 1 or 2; how many moved off 2 is unclear. No change. (A changed default would also reach a server's stored AI row the next time any AI setting is saved, services/ai_policy_mutation.py:516-575.)
- Welcome picture card: off; only 1 server chose it. Turning it on for new servers is a taste choice, not evidence.
