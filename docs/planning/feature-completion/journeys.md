# Choose a SuperBot journey

> **Status:** `reference` · [Run and record one case](acceptance.md) · [Shared cases](shared-tests.md) · [Evidence to resume](#evidence-to-resume)

## Scope from source

At d5297e95 (28 December 2026) the first column below groups the [registry](../../../disbot/utils/subsystem_registry.py) keys once each. Claim one key plus a narrow outcome. Rows describe **test targets**, never blanket passes. A hub, an internal tool and a member feature have different audiences. Use the [existing unit](README.md#completion-ledger) when present and [folios](../../subsystems/README.md) for knowledge, hubs and shared services.

Before repeating a round compare the last tested revision with the candidate. In an equipped offline checkout use Python 3.10 from root.

- [Command scan](../../../scripts/scan_commands.py) emits JSON by default. Compare qualified names, aliases and parent routes with [Help map](../../help-command-surface-map.md), [descriptions](../../../disbot/data/json/command_texts.json), runtime cog load, actual registered slash options, context actions, persistent views and language routing. Metadata alone misses dynamic controls and disabled paths.
- [Key scan](../../../scripts/scan_settings.py) and [schema lanes](../../../scripts/settings_lane_matrix.py) both take `--json`. Compare keys, defaults, pointers and scopes with the [runtime registry](../../../disbot/core/runtime/settings_registry.py), writer, dashboard and History. [Dashboard export](../../../scripts/export_dashboard_data.py) describes a snapshot. Check active routes in [panel](../../../dashboard/app.py) and [site](../../../botsite/app.py).
- Preserve [CSV](../../audits/acceptance-2026-12-25.csv) surface + name + subsystem_or_target for matching. Use the [matrix key](../../audits/acceptance-2026-12-25.md#matrix-key-and-limits). A dash is no live case that round. Do not total overlapping rows. Diff additions, removals and changed guards or consumers even for unchanged names. Trace unmatched items through [ownership](../../ownership.md) and add a case here or in its unit. Retest affected neighbours, keep previous proof dated.

## Claimable routes

**Solo** means independent with reserved actor and allowed channel. **Guild** needs a configuration writer and restoration plan. **Pair** needs distinct actors. **Ops** needs operational authority or fixtures. **Held** means inspect or simulate only. Combine requirements as needed.

| Registry keys | Setup | Attempt and observable boundary |
|---|---|---|
| help general | Solo | Find a task in Guided and Compact, search in both languages, try a miss, recover to the same result. Compare direct info and Help under channel denial. |
| games community server_management | Solo | From each hub enter a child and return twice. Member sees viable actions, delegate sees only authorized tasks. Check hidden, disabled and restricted routes. |
| utility | Solo / Pair | Profile, avatar, server facts, poll and reminder. Check vote changes and one due delivery. Compare personal settings with what another member sees. |
| four_twenty ux_lab | Solo / Ops | Check novelty entry and intended gallery access separately. Verify visibility and distinguish a demonstration from a real saved change. |
| settings | Guild | Run setup and settings round trip below, including command access, exceptions, old bindings and missing targets. |
| role | Guild / Pair | Coordinate with [role owner](units/role.md). Follow self-pick, reaction context, temporary expiry, hierarchy and revoked delegation there. No parallel edits. |
| channel | Guild | Preview a disposable channel, change visibility and restore. Check lock, slow mode, absent target and authority loss across panel and Discord. |
| welcome | Guild / Pair | Compare actual join greeting and auto-role with optional [character entry](../../subsystems/new-member-start.md). Preview channel loss, test returning character and undo separately. Entry defaults off. |
| moderation security | Guild | Check warning and log against staff hierarchy. Simulate raid, new-account gate, kick and ban offline. Refusal must leave no sanction. |
| automod cleanup swearjar | Guild | Compare named words, masked text, invites, spam, edits and forwards across two channels. Verify one decision, correct counts, history, exclusions and safe cleanup preview. |
| uwulock | Guild / Pair | Compare context action and typed style, protected links and mentions, Pig Latin and denied repost. Preserve original when replacement fails. |
| image_moderation | Held | External review remains off. Test disabled path and failure fixtures. Distinguish from voluntary chat vision. |
| logging diagnostic admin | Ops | Trace a synthetic event to the intended restricted log, denied destination and recovery. Check health, errors, jobs, alerts and owner-only controls without exposing logs or restarting. |
| ticket | Guild / Pair | Configure launcher, open twice, check outsider denial and staff access, close and inspect transcript destination if offered. Try a missing category and old controls. |
| proof_channel | Guild / Pair | [Giveaway](../../subsystems/giveaways.md) entry, duplicate and ineligible join, end or cancel, reroll and timed prize. Verify exact proof overwrites restored. Use dummy rewards. |
| event_signup | Guild / Pair | [Sign up](../../subsystems/event-signups.md), change availability, compare forecast and counts, close. Names stay with staff and organiser. Natural-time reminders are unbuilt. |
| community_spotlight counters | Guild | Check leader and level notices, counter refresh after join and leave, missing channel and disabled delivery. Also test starboard threshold, ignored source and self-star policy. |
| economy inventory treasury | Solo / Pair | Empty wallet, daily, work, shop, item display, payment and shared pot. Compare before and after each side. Retry once in fixtures and reject overspend or stale selection. |
| xp karma leaderboard | Pair / Guild | Check thanks and cooldown, rank, level role, quiet announcement, titles and trophies where available. Compare earned coins with wallet. Test opt-out before weekly retry and absent channel. |
| mining fishing farm | Solo | Explore, dig, stash, craft, sell, cast, inspect history and favourites, collect eggs after idle. Compare gear, caps, bests and inventory after reopen. Retry collection once. |
| counting chain | Pair / Guild | Alternate players, wrong number, repeated turn, invalid word and corrected next entry. Check channel isolation, reset policy and saved position. |
| blackjack casino | Solo / Pair | Play a low-risk solo hand with agreed game funds, replay and compare settlement. Use [group poker](shared-tests.md) for private seats and pots. |
| creature deathmatch rps_tournament | Pair | Catch and browse dex, then challenge. Compare opt-out, duel actions, rematch, tournament entry, timeout and records per supported mode. |
| adventure quiz | Pair | [Cooperative scenarios](shared-tests.md) plus solo baseline, progression, replay, interrupted play and scheduled quiz. |
| btd6 project_moon | Solo | Compare Bloons tower, strategy, race, boss, profile and Limbus lookups with known data. Check empty events, ambiguity, freshness and private key recovery with fake data only. |
| ai | Ops / Pair | [Conversation matrix](shared-tests.md#ai-acceptance), configuration, personal memory, media, image generation, tools, review and usage. Paid and live cases need explicit scope. |

### Check the first column

Run this read-only check from root after a registry edit. It reports missing, duplicate and retired keys without importing the bot. Also compare the command and settings scans above for additions within a key.

```python
import ast
from collections import Counter
from pathlib import Path

tree = ast.parse(Path("disbot/utils/subsystem_registry.py").read_text(encoding="utf-8"))
manifest = next(n.value for n in tree.body if isinstance(n, (ast.Assign, ast.AnnAssign))
                and isinstance(n.value, ast.Dict) and any(
                    isinstance(k, ast.Constant) and k.value == "server_management" for k in n.value.keys))
keys = {ast.literal_eval(k) for k in manifest.keys}
page = Path("docs/planning/feature-completion/journeys.md").read_text(encoding="utf-8")
table = page.split("| Registry keys |", 1)[1].split("### Check", 1)[0]
seen = Counter(k for line in table.splitlines() if line.startswith("| ")
               for k in line.split("|")[1].split())
assert seen == Counter(keys), (keys - seen.keys(), seen.keys() - keys, seen - Counter(keys))
```

## Cross-feature walkthroughs

Take one numbered sequence at a time. Apply the [boundary and evidence checklist](acceptance.md#run-one-case).

1. **Install to real join.** Start on the public site, find the invite, review scopes, install in an approved empty guild without Administrator. Record boot greeting and Basic review before applying. Deny bot Send Messages in one fixture, compare private alternatives and rescan after restoration. Delegate then revoke setup on an open panel. Preview once, apply only agreed settings, verify saved versus effective state with a real join. Test partial failure offline. Leave Welcome draft #2729 held.
2. **Returning owner.** Snapshot custom channels, disabled choices, legacy values and an older History row. Ask the owner to change one option uncoached. Cancel and reopen first. Save through Discord, read on authenticated desktop, reverse on mobile, check Discord and History. Repeat in disposable data across migration and restart. Missing bindings must not silently replace chosen channels. Test a failed repair, then safe recovery.
3. **Web and History.** Separate public command catalogue, feedback and staff review, demos, signed-in overview, setup, settings, features, routing, Help customisation, channels, filters, role menus and History. Check sign-in, membership refresh and sign-out. For one supported setting open two editors on the same baseline. Save A then stale B, compare effective value and actor. Try revoked access and foreign guild with fixtures. Test valid Undo and conflicting Undo under [the transaction checks](../../audits/platform-2026-12-28.md). Keep AI place Undo off. Website copying and future stages are proposals.
4. **Member round trip.** Find My SuperBot, preferences, invitations, favourites, hidden games and privacy. Compare own public prefix Games → Farm → Shop → Back → Games → Fishing → Games → Mining with private slash navigation. Check the same message within each journey. Let a second actor try a protected control. Confirm public profile respects visibility and choices survive reopen without crossing guilds.
5. **Timed work.** For reminders, counters, weekly winners, role expiry, quizzes, giveaways and scheduled posts check configured versus running, time zone, due state, no early send, target loss and one visible result. In fixtures interrupt before claim and after uncertain delivery. Reconcile before retry. Post scheduler defaults off. Compare [usage](../../operations/usage-meter.md) commands, controls, jobs and provider attempts separately. Test alerts from existing records only.

## Evidence to resume

These are historical observations, not the current release. Missing SHA, cleanup or audience details remain unknown unless linked evidence supplies them.

| Observed | Scope and next comparison |
|---|---|
| [25 Dec S1–S4](../../audits/acceptance-2026-12-25.md) | Fresh QA 3c5b9019 reached review and refused revoked setup delegation. 1addab2f rescanned channel rights. Overrides restored. No preset applied. Test a returning server and actual join. |
| [25 Dec fresh cases](../test-round-plan-2026-12-24.md) | Race navigation passed on 3c5b9019, score contradiction fixed and checked on 1addab2f. Repeat empty and stale event paths after data changes. |
| [26 Dec H2 and privacy](../../audits/discovery-2026-12-26.md) | Member H2 initially partial on 1addab2f. After #2671 on 6715ca23 Guided Help suppressed five unusable shortcuts, private Fishdex worked and shortcuts returned after resync. Verified after fix within scope. Compact automated only. Older private inventory and wallet launchers predate [public prefix behaviour](../../operations/member-experience.md#december-27-game-panel-delivery). Repeat both audiences. [#2683](../../../.sessions/2026-12-26-discovery-parity.md) is synthetic delegation evidence. |
| [28 Dec role closeout through #2802](../../../.sessions/2026-12-28-harbor-refresh.md) | Signed-in owner mobile/Discord edits and stale refusal, conversational revision and posting observed. Restart gave private expiry, no saved draft. Help re-entry passed on 206cd4ea after #2801. Posts and roles removed. Rapid clicks, revoked reaction authority, emoji binding and owner verdict remain with role lead. |
| [28 Dec filters](../message-rules-words-and-styles-2026-12-27.md) | Two guilds, Discord and web list edits, scoped removal and delete Undo seen. [Cleanup recorded](../../../.sessions/2026-12-28-word-lists-seen-live.md). Repeat overlap, staff-only, history, forwarding and edit races against [BUG-0044/45](../../health/bug-book.md). |
| [24 Dec images](../../operations/ai-image-generation.md) and [28 Dec #2767](../../../.sessions/2026-12-28-vision-28.md) | Quick, refusal and some adventure images observed. Later three sources, cross-account isolation and one-use avatar grant passed. Tower screenshot routed incorrectly. [#2769](https://github.com/menno420/superbot/pull/2769) has regression evidence. Require later live receipt and reply before closing. Recheck effective model after [baseline change](../../../.sessions/2026-12-28-haiku-baseline.md). |
| [Adventure](../../subsystems/adventure.md), [quiz](../../subsystems/quiz.md), [rankings](../../subsystems/leaderboard.md) | 23–24 Dec live solo and paired play, selected interruption cases and board views. Simulated team balance cannot establish group enjoyment. Repeat three-player, reward, weekly retry and stale controls. |

## 30 December · Returning role manager

Guided on worker ddd3deb1. Follow [Roles](units/role.md) for the creation
retry, paused XP list, reaction binding and member count results.
Repeat Reaction Roles → Add → By ID with two eligible namesakes. Compare
visible IDs with Role Info before choosing. Verify only the selected ID
changes for an ordinary member and unlink the disposable binding.

## 30 December · QA31 follow-up

From Manage Roles select a disposable namesake, check the exact ID before confirmation and cancel. Check an empty published role in the dashboard list and Change after adding and removing a safe permission. Refresh each time. See [Roles](units/role.md).
