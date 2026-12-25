# SuperBot acceptance · 25 December 2026

> **Status:** `audit` · Partial live acceptance. [Filter the coverage matrix](acceptance-2026-12-25.csv). [Test plan](../planning/test-round-plan-2026-12-24.md).

## Owner verdict

Keep the private setup review, permission recheck, personal tour and single-message game controls. A new owner could install with no extra grant, understand missing access and recover without a restart. The install screen itself requested Administrator alone. Change Discord's default install permissions after reviewing the separate application settings. The welcome card explains the smaller grant too late.

The clearest user problem was a saved catch with a screen still telling the player to reel. The post-release retry correctly displayed the catch and preserved the record. A second problem was ten scores presented as unavailable. New users also get five typed shortcuts from private Help even when the bot cannot answer any of them publicly. Show slash alternatives in that situation. Label public games before starting them. A public cast shows energy and a catch may expose progression. A private settings card still uses “default” without saying who can see a rank.

## Where and what

[New private general channel](https://discord.com/channels/1586133693661970485/1586133694912135333). O = Menno420 on Desktop, M = MennoTest420 in Chrome, D = that same member while delegated setup rights only. SuperBot was the only other member observed. Local times are CET. A = worker 3c5b9019 (Railway 71635e3b), B = 1addab2f (470a4493, successful 21:47 UTC). C = 053efaac (401ece53, startup healthy). All used the fresh server with inherited rights, no Administrator, except the overrides shown. Private response IDs aid correlation and cannot be reopened as public posts. No previous server was reconfigured.

| Case | Worker, actor and access | Expected | Observed and evidence | Result |
|---|---|---|---|---|
| S1 | A O inherited | Welcome, private guidance | 22:30 welcome 1586134063914156065. Start Setup showed Basic, no role or channel creation. Review permissions explained View Channel, impact and alternative. 1586134102178791566 | Pass through review |
| S2 | A M → D → M | Refuse, grant, then reject an open panel | 22:31 private refusal. /setup-delegate 1586136176333557920, same button opened private review. /setup-undelegate 1586136295510384762. Check again refused privately at 22:39. Owner warned channel access could not be confirmed | Pass, no Discord staff role tested |
| S3 | B O deny Send Messages → restore | /setup rescans the actual channel | 22:50 Limited communication, private setup suggested, Send Messages and Embed Links missing. After category resync, Check again returned Basic on 1586139048110723153 | Pass |
| S4 | B O inherited → allow Manage Messages here → restore | Separate rights and feature state | 22:52–54 spam cleanup selected, missing → filter off → missing on 1586139670243184741. Synced again. No messages removed | Pass |
| H1 | A M inherited | Discover personal help privately | 22:41 /help → My SuperBot → Quick tour. Two clicks after command. Private on Chrome, absent on Desktop. Pin limit, resume, privacy and account-key guidance. No edit | Pass for discovery |
| H2 | B M deny Send Messages → restore | Usable Help | 22:50 private /help worked but suggested prefix routes. !help 1586139071242182768 had no channel reply. Same command after restore produced public Help 1586139239521976373 | Partial |
| B1 | A M inherited | Race → event → Back → Boss | 22:31 !btd6 public 1586134385156034682, Live Events and Leaderboards private. 18 races, Moonvasion empty with staff hint. Back, 25 bosses, Lych63 showed ten rows plus “no data” | Navigation passed, copy failed |
| B2 | B M inherited | Retest #2657 after restart | 22:48 /btd6menu → Live Events → Leaderboards → Boss → Lych63. Ten rows and solo limitation, no contradiction. Back → Race → Moonvasion retained empty hint. Old control gave private expiry notice with no specific reopen command | Fixed. No independent score accuracy check |
| F1 | A M inherited | One result per cast | 22:42 !fish 1586136959804248135. First fish escaped, Cast again → Reel. Both accounts still saw BITE over a minute later | Failed display |
| F2 | A M and O inherited | Only caller sees log | 22:44 !fishing 1586137460948082772. O privately refused 1586137492648755401. M opened Fishing → Fishdex, one Minnow 0.26 kg, 1/32. This verifies a record, not every payout | Pass |
| F3 | C M inherited | #2658 updates the same public message once and preserves the private record | 22:56–57 !fish → escape → Cast again → Reel. Public 1586140717070426234 changed to Caught it, Minnow 0.12 kg on both clients. Fishing menu → private Fishdex 1 → 2 caught, best 0.26 kg preserved. An expired tap during the first attempt showed Discord’s generic interaction failure. No retroactive repair of old cards | Pass on fresh retry |
| X1 | C M default alerts | Standard level-up visible | 22:56 level 1 at 100 XP, 1586140719276367925. Quiet setting was not selected | Default pass only |
| U1 | A O inherited | Usage stays private and separates traffic | /ai usage → Text report 1586136423822659594, 22:39. Aggregate only | Pass |

## Matrix key and limits

The CSV is dated evidence, never runtime input. A dash in live_case means **untested live this round**. A dash for subsystem means unmapped. Cases describe the tested part only. Subsystem, setting, panel and persistent rows overlap. Do not sum them as unique features. A panel row named fish is catalogue metadata. The observed !fish action starts a cast, while !fishing opens the private menu.

| Offline check | Actor, profile and expected result | Actual result and evidence |
|---|---|---|
| deny / private | Non-owner without staff rights. Resolve each slash leaf once under disabled_except_bootstrap and once outside selected_channels. Reject both unless the second allows private routing | All 101 denied under global disable. 88 denied outside selected channels, 13 admitted by the private exception. Injected policy with test_slash_access_check helpers, command_reach.reach_of and command_access.from_interaction → resolve_command_access. No callback, Discord visibility or final privacy assertion |
| refused / injected | Fake member with no permissions, bot with all. Expect one reply from command and global error handlers together | test_member_refusals probe recorded 217 actual command or parent refusals. Injected a missing permission for the other 218. Exactly one reply each. No success path implied |
| resolved | Offline bot, no user. Expect alternate spelling to resolve to same object | All 236 paths resolved via bot.get_command, including parent aliases. 172 aliases declared directly. No execution |
| opened | Fake member and administrator with empty storage. Expect Help hook to open and visible controls to admit member | test_member_panels opened 24 subsystem hooks, no rejected controls or missing navigation flagged. Individual button outcomes untested |
| listed | Registry enumeration only | No behavioral claim |

Rebuild from the offline extension load used by test_cog_load_smoke plus bot1's !force. Use command_surface_ledger, bot.tree, customization_catalogue, panel_manifest, settings_registry and SUBSYSTEMS. Expand parent and child alias combinations, resolve each against the loaded bot, then compare qualified keys. Keep removed rows in history. Root inventory is 44 slash roots plus two context actions. There are 101 callable slash leaves, 435 prefix entries including groups, 70 catalogue panels (46 hooks and 24 command declarations), 13 persistent manifest entries, 48 subsystems and 123 settings. Railway worker B logged 435 / 101 and 48 / 70 at startup with healthy status. The sync diagnostic's 114 entries include non-leaf records and must not be used as callable coverage.

### Finding triage

- 12 cog names with unresolved ownership and one alias warning. !create and !ticket create resolve in separate scopes. No duplicate command names. Treat the mapping gaps as metadata until actual enforcement is checked. Review the intentional !force channel override against target-specific permission checks in synthetic tests before widening staff access.
- Catalogue reports 65 findings across overlapping categories. Help and rps_tournament lack detected panel and Help hooks, yet /help worked and the RPS hook opened in the member fixture. Trace discovery before adding anything. Check rps_tournament.default_entry_fee in staff settings. ai.aimenu and btd6.btd6menu rely on inference. The 20 missing schemas and 38 panels without settings include read-only and navigation surfaces. No undiscoverable surfaces flagged by this detector.
- Private channel exceptions are intentional. The 13 include profile, roll and leaderboard which must switch to private delivery outside selected channels. Staff permission checks still apply. The actual Discord Send Messages override is a different test.

### Test scope

Windows Python 3.10, partial working copy. Command sources and registries refreshed from A with both proposed fixes locally. This was not a byte-identical checkout. Initial dependency and wording mismatches were resolved by fetching the matching files. The combined run covered 83 modules, 1,389 passed and 16 skipped. One pytest fixture deprecation. [Module counts](acceptance-fixtures-2026-12-25.csv). No live credentials, paid generation, wagering, destructive migrations or real moderation. The separate synthetic setup check used real permission bits without Administrator, allowed command policy and full channel, role, message, thread and moderation permissions. Basic features plus files and workspace returned Full for selected checks. All features returned Automated where allowed with no missing permissions, hierarchy guidance and unverified configuration because storage was offline. This is not a full live grant.

## Maintenance and remaining work

From 00:02 to 21:39 UTC, partial, all servers including QA, 179 commands + 255 interactions + 5,113 jobs = 5,547 actions. Five denied and three degraded. Providers returned 1,958 successes, 55 timeouts and one cancellation in 2,014 attempts. BTD6 accounted for 1,726 attempts. No per-provider timeout attribution from this report. Role expiry (2,913), counter sync (1,589) and daily role work (512) dominate the chart. Measure changed rows, no-op runs, elapsed time and retries before changing job intervals. Compare seven complete UTC days with QA separated. Count opens, completed games and abandoned starts separately. No feature removal based on this sample.

1. P0 — Preserve private delivery on failures, old panels, AI routes, statistics, achievements, multiplayer results and weekly retries. Verify actual quiet level transition and naturally due weekly delivery. Keep OAK rehearsals synthetic and separate. No migration attempted.
2. P1 — Retest interruption during an adventure with inaccessible threads and a normal deployment. Verify transaction races in disposable Postgres, invitations after preference changes, stale pickers, repeated invitations, rematches, missing reply previews and configured ticket closure. Three-player cases blocked with two accounts. No deliberate outage.
3. P2 — Prefer usable shortcuts in restricted Help, add a direct reopen command to expired panels and reconcile the install prompt. Verify manual resource binding, role hierarchy, delegated moderation, selected-channel privacy and phone layouts in Discord. Complete ordinary progression across shop, mining, farm, creatures, quiz and adventure. Compare Project Moon and BTD6 freshness to source records. Exercise polls, reminders, giveaways and scheduled delivery only where enabled.
4. P3 — Keep balance stable pending real completion, return and failure rates. Fishing has quick feedback and a retry path, but one user cannot establish long-term enjoyment.

For each release compare registry keys and run admission, privacy, expiry, retry and affected workflow fixtures. After worker health and SHA match, smoke-test owner setup, member Help, one refusal and the changed workflow from both accounts. Rotate one additional subsystem per release. Record failures with sanitized UTC time, action, actor, permission profile and expected versus observed result. Recheck a revoked or expired control. Use a fresh guild for install changes, keep the current one for recovery. See [meter boundaries](../operations/usage-meter.md).
