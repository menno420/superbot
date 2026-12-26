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
