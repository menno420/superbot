# Community discovery and recovery · 26 December 2026

> **Status:** `reference` · owner-directed acceptance. Times are Amsterdam local. These are Discord message IDs, including private messages only the originating account could see.

[Baseline cases](acceptance-2026-12-25.md) · [original registry keys](acceptance-2026-12-25.csv) · [D1–D5](../planning/test-round-plan-2026-12-24.md#community-discovery-round)

Only SuperBot Acceptance 2026-12-25 #general. M is MennoTest420 in Chrome with inherited permissions. T is the same account with a temporary Discord role granting Timeout Members only. O is Menno420 on Desktop. No setup delegation. No real moderation, new casts, provider requests or automation changes.

## First worker 053efaac

| Key and actor | Expected | Observed |
|---|---|---|
| /help M expiry | Usable reopen advice | 00:22 old Search again gave generic reopen text 1586162176651960332 |
| /help M D1 and D2 | Find my catches | 00:22–23 both missed privately, 1586162365106360452 and 1586162417505800322 |
| /help M staff examples | No disclosure or game detour | 1586162461902512139 and 1586162506110603398 gave generic empty results. The false game matches were in registry fixtures. |
| /setup O | Return, inspect permissions and reuse, cancel without applying | 00:28–29 1586163858735890486 Basic, create channels and roles both unavailable. Review permissions explained View Channel, Back kept the selection. Use existing only showed Anywhere. Review access opened a separate private panel with Resume setup. Cancel said nothing changed and named /setup on 1586163963442372719. No Save. |
| /moderation M with Manage Messages only | Refuse privately | 00:32 1586164737907888129 named Timeout Members |
| /moderation T | Avoid asking for a target when the bot cannot ban | 1586164958700240908 listed missing bot permissions yet opened Ban Member. Dismissed empty. No execution tested or implied. |
| /moderation T → M | Reject stale access | Removed role. Mod Logs on open panel returned one private refusal 1586165128729198704. |

## Search release 9e8d13d2 · #2661 · Railway 769cff3b

| Key and actor | Result |
|---|---|
| /help M | 00:37 old Search again gave /help → Find something 1586166086347395115 |
| /help M D1–D3 | Same Dutch phrase 1586166219034333276, English phrase 1586166281089065072 and fishing 1586166393366118604 each gave only Fishing with Fishdex guidance. One modal submission per phrase. |
| panel build_help_menu_view fishing M D4 | 00:38 Fishing → Fishdex → Back on 1586166310725877803. Two clicks to private log with two Minnows, best 0.26 kg. Third click restored English results. |
| /help M | Block a word gave private retry and browse 1586166440573014109 |
| /help O | 00:40–41 disabled command → Choose where commands work 1586166873161081044 → 1586166908452085841. All channels, no selected channels, delete off. Back restored results. This is global mode, not a per-command diagnosis. Block a word 1586166974168301620 → private manager 1586167002014285925, empty and anti-evasion off. No edits. |
| /help T | 00:42–43 actual limited role. Private Help added Moderation & Safety 1586167375231979612. Disabled command 1586167427119456389, block a word 1586167475723178044 and role when someone joins 1586167538113454081 each gave retry and browse without naming staff resources, Word Chain or events. No read-only staff diagnosis available there. |

## Tool comparison

Windows Python 3.10 partial acceptance tree refreshed for changed files. Booted cogs offline, built the command ledger before the 520-entry description catalogue, called the user registry's find_bot_command handler directly. No model selection, live provider, quota or channel-level execution inferred. D1 previously returned no command, D2 led with !craftbait. Both and fishdex now return only !fishlog. Help uses the separate permission-projected finder and routes to panel:fishing. Generic fishing still lists !fish first in the tool. Staff wording in the user tool can still yield irrelevant suggestions such as !ticket new for role when someone joins. Keep channel checks at execution.

Registry comparison with the prior local probe matched after sorting prefix rows, including 434 prefix, 101 slash, 70 panel, 123 setting, 48 subsystem, 13 persistent and 2 context entries. No new registry. The 64-module local run passed 1182 with 39 skips. Focused formatted finder run passed 102. Moderation passed 188 excluding the separate web dashboard absent locally. Layout, finder and personal privacy passed 24. Runs overlap.

The additional 59-module pass (803 passed, one skipped after restoring missing simulation and report fixtures) covered setup draft idempotence, existing channels and roles, channel move selection, hierarchy diagnostics, advisor and recovery, XP and invitations. The live server has one text channel. No real move or populated-server apply was attempted.

## Moderation release 87d5dda5 · #2662 · Railway 4d8aa0ee

- /moderation T 00:46–47 1586168374893879459. Ban 1586168414660067410 and Timeout 1586168449195966625 each refused privately before any target form and named the missing bot permission. Shared controls remain visible. Per-action checks reuse command permissions or role capabilities and bot readiness.
- T → M with View Mod Logs open. Revoked the role on Desktop. Submission with a fictitious name refused access privately before lookup, 1586168559699234956. No records returned. Desktop confirmed zero role members. No staff action was executed.
- !fishlog M 00:48. Public launcher 1586168770609680555 contained no stats. One click gave private log 1586168793695129694 with both catches unchanged. O clicked the same launcher and was refused privately 1586168868869775472.

## Combined release 697be4ef · #2663 · Railway 3c717654

- /myprofile M D5 00:49–50. Customize → Help layout on 1586169128698519562 opened the existing preference privately on 1586169183861874691. The picker offered Guided and Short list (compact). Dismissed without selecting. The original card still showed Guided, zero pins and zero hidden entries. My adventures 1586169283421933739 showed no active games, with a way to start. Did not start one.
- /help name M 00:51. D1 returned only Fishing privately on 1586169433955766393. !help fishdex explained !fishlog publicly, with no records, 1586169480663277579. No paid AI chat test.
- CI Code Quality, CodeQL and conflict checks passed on all three runtime heads. The #2663 PR test run had 17925 passes, 230 skipped and two expected failures. Its base predated the moderation merge. Post-deployment Discord checks above identify the worker actually tested.

## Keep open

1. H2 under denied Send Messages. The private Help homepage still builds prefix suggestions without checking bot send rights. Test a usable private alternative, channel overrides, and per-command diagnosis with a real disabled rule. Never change active communities to obtain coverage.
2. Moderation shows unavailable buttons. Explain eligibility before selection while keeping shared panels safe across actors. Test configured-role grants separately. Compare the live permission label Timeout Members with the panel's Moderate Members wording.
3. On a populated fixture compare advisor and manual moves, hierarchy, cancellation, repeat and partial repair. Do not equate fixture coverage with a Discord apply. Check narrow phone rendering and keyboard recovery.
4. Keep quiet XP transitions, filtered weekly retries, invitation changes, missing adventure threads and interrupted progress open for live verification. Preserve both catches and the existing [privacy cases](../operations/member-experience.md). Rehearse OAK with synthetic data only.

## Bot-first role cleanup · 26 December

Menno420 on Desktop, same Acceptance #general. On worker 697be4ef the written `!ai` question 1586179495654723668 opened AI Platform status privately (1586179524780105738). No answer to the direct mention 1586179613820854427 was visible before the role command. Neither proves an AI tool ran. Left AI settings unchanged.

`!roles` (1586179653272469607) → Manage showed QA26 message moderator with zero members privately (1586179687703511263). Delete Role correctly refused without Manage Roles and pointed to Discord settings (1586179711271444611). `!roleinfo` confirmed ID 1586164353026101359, zero members and Timeout Members (1586180581899763713). This lookup was public. The written deletion shortcut in source skipped the panel's confirmation. See #2665.

Discord alone can bootstrap the bot's own access. The only existing custom role was the target. A temporary Manage Roles grant must sit above it. The owner needs both requirements before leaving the bot. Avoid asking for Administrator.

The private `!ai readiness` report (1586182232987672749) showed GUILD_NOT_CONFIGURED and no natural-language override. A denied mention is not a failed tool match. MennoTest420 saw the public launcher without the report. An ordinary member's **Find something** query “delete a role” offered no matching action (1586182973122678897). The owner's existing Manage button refused a different actor privately (1586183091506905128). The member's own `!roles` showed staff actions but Manage refused privately (1586183159005974702). Follow up on shared hub labels and the lack of a member recovery button.

The owner's `/help name:delete a role` suggested message logs, bans and welcome cleanup (1586183714096812073). #2667 adds a curated task for the existing role panel. Check both an authorized result and an unavailable target without fallback to message removal. The owner moved the temporary helper above the target in Discord. `!roleinfo` showed its position change from 1 to 2 with zero members (1586182269117403358, 1586184172081254705).

### Written command retest · #2665 · worker 2f902ab0 · Railway ede81b74

- Menno420 typed `!deleterole 1586164353026101359` (1586184922152960162). The channel saw only the owner's command and a generic launcher (1586184924979925055). The private response named both Manage Roles and the role order, then suggested retrying (1586184943313096889). MennoTest420 tried the same button and received a private refusal (1586184994160906341).
- Desktop control disconnected at the attempted temporary grant. Last confirmed state before the attempt was two empty roles. Recheck assignment of QA26 bot cleanup (1586180644197765120) to SuperBot before any retry. The owner checked Discord after the interrupted click and confirmed the helper was already unchecked for SuperBot. No grant remains on the bot. Neither role was deleted.
- Resume only in Acceptance #general. Verify the private preview and Cancel, then check the exact target again before confirmation. Verify absence via the bot and remove the temporary grant. Only Discord can remove the helper above the bot. Recheck its zero membership before cleanup.
- #2667 also covers H2. Verify private Help with Send Messages denied to the bot alone, confirm the category picker and search work, restore the original channel permissions and check that shortcuts return. Keep both catches, prior preferences, quiet XP, weekly retries and interrupted activities intact.

Railway worker 55b77e45 (b2f89551) reached SUCCESS after #2667. The live Discord retest of this build remains open. Focused local results were 115 role tests passed and 295 Help, picture and finder tests passed with two expected failures. Both runtime PRs passed GitHub checks before merge.

## Role cleanup, delegation and recovery · 26 December

Times below are CET. These are live observations in Acceptance #general unless explicitly labelled. No account keys, changes to AI policy, new automation defaults or game actions. No changes in community servers.

### Cleanup and access

- 02:07–09 O on 55b77e45. Both exact IDs returned zero members. Moderator 1586164353026101359 position 1 had Timeout Members. Helper 1586180644197765120 position 2 had Manage Roles. Discord was necessary to grant and revoke the helper on SuperBot alone. The bot cannot promote itself. The private preview named the moderator, ID, zero cached members, loss of assignments and irreversibility. Cancel reported no deletion and a new lookup proved it. Another preview expired with disabled controls and no obvious retry instruction.
- 02:22–24 O and M on 1bb8d10c (#2669). M clicked O’s new public launcher and got “This panel isn't yours” privately. O opened the preview, revoked the grant, verified helper membership zero, then pressed Confirm. The bot refused (1586192439343841282) with Manage Roles and hierarchy instructions. Fresh grant, fresh preview, zero members, then “Deleted 1: QA26 message moderator.” (1586192620491776080) O revoked the grant again. Discord and the bot agreed the helper was empty. Native deletion was necessary because the helper was above the bot. Both IDs returned role not found (requests 1586192847667859581 and 1586193059794649212). Discord listed zero custom roles. Public owner level announcements 1 and 2 occurred during command testing. These were not quiet-mode tests.
- 02:29–32 separate approved batch. Native setup was necessary with no bot grant. Only M received QA26 delegated roles (1586194193309507698), Manage Roles alone. M’s !roles (1586194601625260106) showed Create, Manage, Reaction Roles, Self-Roles and Temp Roles plus navigation. Manage opened privately and displayed “1 members”. After revocation, stale Edit pointed to the bot’s missing permission first. No picker or mutation. Stale Manage on the hub correctly refused and suggested reopening !roles. Native role list showed zero members before deletion and zero custom roles after. Reopening !roles (1586194885722120325) restored Help and Community alone with role lookup and self-selection instructions.

### Discovery

| Search via /help name | Owner | Ordinary member | Manage Roles alone |
|---|---|---|---|
| delete a role | Role task → Manage opened privately | No match | No match |
| rename a role | Wrong channel rename card on 55b77e45. Correct role task on 3a08d662 (#2670, 1586193648578592770) | No match | No match |
| manage roles | Role task | No match | No match |
| rol verwijderen | Role task | No match | No match |
| rol hernoemen | Role task | No match | No match |

Owner searches at 02:12–13 and 02:27, ordinary member 02:25–27, delegate 02:30–31. No unrelated deletion or destructive alternatives for M. The old Search again modal failed twice across a rollout. A private expiry hint and a fresh /help restored the journey. Source: discord.py returned a standalone command for the first word of a phrase. The shared resolver now requires a subcommand for a multiword command match. Delegated discovery remains different from direct use because the role subsystem is administrator-visible. Preserve scoped restrictions and presentation overrides before exposing a narrower task.

### Help, privacy and AI

- 02:15–18 H2 O on 55b77e45. !channelinfo privately showed @everyone with neither allow nor deny. Discord showed synchronization with Text Channels. The written permissions command accepts roles and allow/deny only, so native controls were required for bot-only Send Messages and restoring inheritance. Under denial, !help had no visible reply, /help showed seven unusable shortcuts and Games promised typed commands still worked. Category navigation and Find something → fishing history worked. Restored synchronization, verified @everyone only and a public !help reply. Rechecked through !channelinfo at 02:35 (1586195841323110511).
- 02:20 !ai plus a question opened technical status. !ai readiness reported GUILD_NOT_CONFIGURED, no typed row, baseline off and no scoped overrides. 02:34 on 47406977 (#2672, 1586195440628662354) the same question route explained settings, private Find something and channel readiness. This is administration UX, not a provider or tool-routing test.
- M opened My SuperBot → My adventures and Privacy & Data privately. No active games were listed. Leaderboard visibility, XP alerts and Wallet/challenges/layout were visible. No preference edit, adventure restart or OAK access. Owner did not see those results.

### Member H2 retest

02:39–41, worker 6715ca23 (#2671). Native bot-only denial, same category baseline. M’s private Guided /help removed all five shortcuts, explained that text commands could not get a reply and offered the picker and Find something. Games opened, qualified the shortcut advice and returned to restricted Help. Find something → fishing history → Fishing → Fishdex showed Minnow ×2 and best 0.26 kg privately. No cast. Restored Text Channels synchronization with only @everyone. Public !help 1586197154471481457 and fresh private /help both restored the five shortcuts. Compact was tested automatically, not live. The independent actor and bot permission checks are still needed even where a button is hidden.

### Release and test boundaries

Railway SUCCESS observations for #2669 1bb8d10c (8167a08d), #2670 3a08d662 (cfef4b1e), #2672 47406977 (116b0645), #2671 6715ca23 (5ba29f70). #2668 was documentation only.

Local Windows partial copy. Verified edited sources against GitHub and used full GitHub CI before merging. Local overlapping selections, not additive:

- Role tests 496 passed, 3 skipped after restoring the upstream role-menu simulation file. Resolver regression failed before the fix. Help and Games 282 passed, 2 expected failures. Navigation 44 passed after updating the check for the shared builder. AI panel 11 passed. Role management and hub 27 passed.
- Additional member, moderation, adventure, XP, RPS, privacy and recovery selection 1,046 passed, 39 skipped after fetching the repository’s existing deferred-recovery exceptions. Local dashboard collection lacked websession and was excluded from that selection. No new exceptions were introduced.
- Keep open: delegated task projection, stale panel retry copy, real quiet XP and due weekly retries, invitation changes, missing threads, selected-channel command diagnosis, personal inventory and progression, mobile layouts and synthetic-only OAK recovery. Preserve the current two catches. No actual provider routing or production guild setup was attempted.

### Final worker smoke test

#2673 a40e3684 reached Railway SUCCESS (bf5a44d7). At 02:42–43 O opened Manage (1586197586967138346), saw no roles, and Edit pointed to Create. The new revoked-actor check is covered by tests, not another live grant. The list now uses singular “member” for one assignment.

M’s !inventory showed only a public launcher (1586197528204935252). Even O received a private refusal (1586197552951468143). M opened the inventory privately. !balance also used a generic launcher (1586197680248463441) and the wallet appeared privately. !profile posted the expected public card (1586197748871331861) under the current visibility choice. My SuperBot opened privately from it. Image contents were not audited. No account preferences were changed.

## Cloud regression evidence · delegated tasks · #2675

All five phrases above failed through the slash callback before the change. With simulated Manage Roles, each now opens a private Role Hub with Manage and without XP automation. Prefix Help and direct panel controls agree in the synthetic matrix. A configured moderator tier alone does not grant Manage Roles. Tests also cover policy restrictions, hidden presentation and loss of permission before opening. Management still checks the bot and target hierarchy at preview and confirmation. No Discord acceptance or server changes in this run.

Recheck all five on both accounts and on a separately approved temporary grant. Revoke with both a result and nested Edit open. Verify private refusals before bot diagnostics and repeat Search again after a normal release.

The same mismatch reproduced for Manage Channels alone. “Run a giveaway” now reaches Start a giveaway and “See who is joining an event” reaches Another event using the same projected gate. Both tests revoke before reopening and refreshing. Verify privately without posting an event or starting a giveaway. Moderation is different. Its configured moderator grants and per-action policy need separate coverage before changing that task.

## Cloud regression evidence · access, recovery and privacy

No Discord account or server was used. These checks complement the historical acceptance observations above.

**Release check, 26 December.** #2678, #2675, #2676, #2679 and #2680 merged after Code Quality, CodeQL and conflict checks passed. The combined tree including #2677 matched GitHub main `ce39ddb2aeb6bc048090ae4de616c98e9d938be0`. Railway reported SUCCESS for that worker, deployment `1b76597c-3b1d-4831-8a24-350ca88c49dd`. The two earlier intermediate builds for #2675 and #2679 were superseded. See the later channel and role follow-up for the current acceptance baseline.

The clean Python 3.12 run on this tree had 18,014 passes, 230 skips and two expected failures. Ruff, mypy, docs, consistency, audit seam and deferred recovery checks passed. Architecture reported 35 warnings and no errors. GitHub also ran the scheduled-posts PostgreSQL job. No provider calls, user account actions or live configuration changes were part of the checks.

- #2678 rechecks role forms, temporary grants and administrator-only automation. Losing permission after opening a form must prevent a write. Railway reported success for worker d0df3c01. Retest with a temporary delegation only if approved.
- #2676 adds read-only channel sync and effective permission diagnosis, plus private recovery for expired marked searches. An unmarked form from an older release may need a fresh /help. AI menu fixtures use no provider. Unmatched text no longer implies a staff-only menu.
- #2679 covers private command details and aliases under channel and thread reply restrictions. Check both Help layouts and denied attachments separately. The four changes together passed 18,005 tests locally, with 230 skipped and two expected failures.
- #2680 reproduced public personal or staff result labels and query exposure on Back. For a sensitive or mixed result set, check the prefix reply shows a generic launcher and refuses a different account. Revoke before opening and expect fresh results. Open a public activity and return to results privately. Typed prefix requests themselves remain visible in the channel. Use /help for a private question.

Still open for separate testing are persistent controls across real releases, interrupted activities, quiet XP and invitation preferences, weekly winner retries under preference changes, and recovery of older server configurations. Do not exercise recovery with real OAK material. No overwrite mutation, AI enablement or migration was added.

### Cloud follow-up · report identity and delivery

Synthetic tests only. #2677 checks current guild authority after loading a gated report and between pages. It cannot retract earlier deliveries. Four more regressions reproduced on the integrated branch. A duplicate name picked the first channel, and an open launcher could follow a replacement by name, numeric name or mention fallback. The report now pins IDs, reloads the same channel on open and offers private exact-ID choices for ambiguous names. No channel mutation route changed.

On Acceptance, compare the owner's private `!channelinfo general` and `!channelinfo 1586133694912135333` reports. Check ID, category sync, explicit SuperBot overwrite and effective access. The ordinary account should see only a launcher and cannot open it. Keep deletion, duplicate names and revocation during loading in fixtures unless separately approved.

### Cloud follow-up · destructive role previews

Automated only. Both `!deleterole` and Manage → Delete now review current names, exact IDs and cached counts before confirmation. The count is incomplete evidence. An unchanged count cannot prove membership is unchanged. Oversized previews require a smaller selection. Each target is independent. A changed name or count skips that role until a fresh review. Loss of actor access stops the remaining batch. Completed deletions cannot be rolled back.

In Acceptance, only with separately approved disposable roles and permissions, compare the written and picker previews, then cancel. Test revocation before confirmation in fixtures unless an actual deletion is also authorized. Do not infer safety from a zero count.

### Cloud regression matrix · no Discord account used

Run `pytest tests/unit/views/test_finder.py`. The real slash Help handler and direct Role Hub agree on all five English and Dutch phrases for nine actor configurations. A configured moderator tier alone is insufficient for role management. The same moderator with Manage Roles can find it. Every task declaring a panel permission is also checked for private delivery and fresh guild, category and channel routing on search and open. This covers the task registry, not every command alias or persistent panel.

### Acceptance baseline after the channel and role follow-up

On 26 December, #2681 and #2682 landed together after their checks passed. Railway reported **SUCCESS** for production worker `3e61a4037a5a6cee9a79badb83ec790861438792`, deployment `a4aeb444-7220-4771-b9a6-8580427bff2d`. Use this worker or a verified successor for the checks above. The previous release is retained here as history.

#2683 added the permanent discovery matrix. GitHub main `ffcae1a525f919cb035612bf3b09da87489a98a4` had the same runtime files. Railway skipped it as expected. The final local suite passed 18,081 tests with 230 skipped and two expected failures. Code Quality, CodeQL and conflict checks passed for all three PRs. Local strict architecture reported 35 warnings and zero errors. No Discord acceptance or provider routing was performed. Check the five phrases and cross-account privacy first. Obtain separate permission for temporary grants and live changes.
