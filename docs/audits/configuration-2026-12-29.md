# What a server owner needs to configure · 29 December 2026

> **Status:** `reference` · Session 04, cloud source and synthetic tests against [main 1057a8a5](https://github.com/menno420/superbot/tree/1057a8a51f9b5979487528193581b06b6a073905). No server data, authenticated UI, production or acceptance claims.

**Yes, the experience asks owners to make too many related decisions separately.**
For five communities the best first screen is a short review. Show what runs automatically, where messages go, who can manage it, exceptions and recent changes. Keep a searchable list of features underneath. The largest concentration is automatic moderation, moderation, security and image moderation (65 of 144 scalar choices). These include legitimate thresholds and message text. Removing them would erase useful distinctions. Move the detailed controls behind the outcome.

## Decisions in order of risk

1. **High · know what a starter will send.** In [Essential Setup](../../disbot/views/setup/essential_setup.py), Gaming includes `dm_on_action=True`, absent from the picker blurb. The preview says “tell members why” without naming private messages. Community and Support also request DMs. [Moderation](../../disbot/services/moderation_config.py) defaults off for DMs, with warn, timeout, kick and ban selected once enabled. “Just exploring” actually requests automatic spam protection. Selecting previews, saving applies the displayed step. The code skips server choices and keeps the entire XP trio when any one was chosen. The concern is informed consent on **unset** fields. Coordinate with [#2729](https://github.com/menno420/superbot/pull/2729) on the shared file. Name DMs and automatic actions in the actual changes, distinguish suggestions from saving and keep Skip visible. Menno to decide whether Exploring should become preview-only and DMs a separate opt-in. No retrospective writes.
2. **High · a channel can change unexpectedly.** [Discord XP](../../disbot/views/xp/modals.py) clears the binding. [Dashboard channel selection](../../disbot/services/channel_slots.py) refuses emptying XP or economy when the older key still exists. [Arbitration](../../disbot/core/runtime/config_arbitration.py) can reveal that old channel again. Both Discord labels previously implied same-chat delivery. [Delivery](../../disbot/cogs/xp/listener.py) actually chooses one resolved level-up destination, else economy log, else original chat. A failed send is a separate failure. **Changed here** — show the resolved choice, indicate legacy or missing destinations and explain clearing in panel and form. No permissions check implied by a channel match. Next, reuse the existing checked channel choice for Discord after testing private targets, stale IDs and intentional clears. Do not delete rollback keys. Compare both surfaces with old-only and conflicting rows before changing the write contract.
3. **Medium · confirmed conditional disagreement.** The dashboard's [current settings](../../disbot/control_api.py) and generic Discord view use [resolution](../../disbot/services/settings_resolution.py). For XP cooldown a global-only 90 reads as 90 there, but [XP's loader](../../disbot/utils/guild_config_accessors.py) reads only the server and uses 60. A server value of 42 wins in both. The same read pattern covers minimum and maximum. Production incidence unknown. Before applying global overrides to existing communities, decide whether XP should inherit. The least disruptive first step is to show actual XP timing and flag the disagreement. If adopting inheritance, compare synthetic absent, explicit, equal-to-default, invalid and zero rows, test cache invalidation and roll back the reader independently of data.
4. **Medium · reset has different meanings.** [Reset](../../disbot/views/settings/reset_button.py) writes the schema default via set_value. It can pin 60 above a global 90 and count as a choice during setup. [History](../../disbot/services/change_history.py) can clear an absent previous value through clear_value. [Dashboard](../../dashboard/plain.py) marks non-default provenance as changed, including global values. Generic Discord marks default and invalid but does not label global separately. Show “Use built-in value (60)” separately from “Follow the global default” with the actual inherited value and scope. Offer inheritance only where the runtime supports it. Keep Undo for one recorded change. Current code has snapshot and conflict checks in _restore and undo, beyond the [previous audit](platform-2026-12-28.md). Test intervening edits again. No promise of a complete yesterday snapshot or universal undo.
5. **Medium · disabling commands can leave work running.** [Feature switch](../../disbot/services/feature_switch.py) maps 11 features to their own settings. Seven entries in RUNS_WITHOUT_COMMANDS include cleanup. The dashboard already warns that blocked words can still be removed. Show “Stop automatic actions” and “Limit commands here” with a summary of remaining work. An on switch may also need to restore routing. Keep partial-save warnings and re-read both values. Never expose a bulk off switch that silently drops protection.

## Inventory and how to repeat it

These are overlapping projections at this revision. A row is neither a separate screen nor evidence of use. No production override frequency, per-person visibility count or complete product-wide field total was measured.

| Population | Verified result |
|---|---|
| Product and schema registries | 48 subsystem keys, 29 loaded configuration schemas, 22 with scalars. 144 unique scalar keys, 54 strings, 37 integers and 53 booleans (20 true, 33 false). All 144 have a capability. This establishes declared ownership only. |
| Discord | 136 candidates for the generic edit picker after excluding 8 own-screen texts (six automod, words, pictures). [Picker](../../disbot/views/settings/subsystem_view.py) and reachability are structural checks. Native panels, paging and grants affect what a person sees. |
| Dashboard | Plain labels cover all 144 pairs, 8 popular shortcuts reuse those pairs, 42 pairs route to Filters by _FILTER_PAGE. 11 of 19 bindings are in the channel picker. Other bindings include technical logs, AI audit and BTD6. |
| Shared choices | All 11 main switches and all 8 [AI proposals](../../disbot/services/ai_setting_proposals.py) target existing pairs. Six proposals cover Welcome and Goodbye, one quiz and one karma. No new settings in those counts. |
| Resources and policies | 19 bindings, 15 resource declarations. 7 channel and 3 role hints remain scalar. The lane scanner classifies 2 deferred and 8 unmatched pointers. Unmatched means no mapped counterpart in this analysis. It says nothing about runtime use. |
| Exceptions | 9 built-in filters expose 11 distinct per-place action/number pairs, plus separate on/off routing and server-created word lists. 4 routing profiles. 8 preference declarations across Help and XP, 8 platform flags in this offline import. Separate from scalar totals. |
| Key scanner | 166 distinct constants across 26 domains. All 144 scalar keys are present. The remaining 22 include runtime state, special settings and historical names. The scanner omits literal keys and specialist tables. |

Run with repository requirements in a clean environment from root. Treat skipped imports as incomplete. This uses the shipped scanners and no connection.

```sh
python scripts/scan_settings.py --json > ../keys.json
python scripts/scan_setting_specs.py --json > ../specs.json
python scripts/settings_lane_matrix.py --json > ../lanes.json
python scripts/check_settings_reachability.py
python - <<'PY'
import json
from collections import Counter
from scripts.settings_lane_matrix import build_matrix
m = build_matrix()
from core.runtime import subsystem_schema, participation_schema, feature_flags
from utils.subsystem_registry import SUBSYSTEMS
from services import ai_setting_proposals, feature_switch, channel_slots, message_filters
from services.cog_routing_profiles import known_profile_slugs
from dashboard import plain
d = json.load(open('../keys.json'))
keys = {i['key'] for g in d for i in g['keys']}
s = [i for g in subsystem_schema.all_schemas().values() for i in g.settings]
pairs = {(r['subsystem'], r['name']) for r in m.settings}
typed = {i.settings_key for i in s}
static = json.load(open('../specs.json'))
print(len(static), sum(not i['settings_key'] for i in static), sum(not i['name'] for i in static), sum(i['default_known'] for i in static))
print(len(SUBSYSTEMS), m.counts, len(d), len(keys), len(typed), sorted(keys-typed))
print(Counter(r['subsystem'] for r in m.settings), Counter(i.input_hint for i in s))
print(Counter(i.value_type.__name__ for i in s), Counter(i.default for i in s if i.value_type is bool))
print(sum(i.own_screen for i in s), sum(not i.capability_required for i in s))
print(sum(n in plain.PLAIN.get(k,{}).get('settings',{}) for k,n in pairs))
print(sum(k in plain._FILTER_PAGE and (plain._FILTER_PAGE[k] is None or n in plain._FILTER_PAGE[k]) for k,n in pairs))
for group in [plain._POPULAR, feature_switch.OWN_SWITCH.items(),
              [(i.subsystem,i.name) for i in ai_setting_proposals.OFFERED.values()]]:
    print(len(group), len(pairs.intersection(group)))
print(len(feature_switch.RUNS_WITHOUT_COMMANDS), len(channel_slots.SLOTS), known_profile_slugs())
f = message_filters.FILTERS
print(len(f), len({(i.feature,n) for i in f for n in i.place_settings}))
print({k:len(v.preference_specs) for k,v in participation_schema.all_schemas().items()}, len(feature_flags.all_flags()))
PY
```

For the XP reproduction use the same schema bootstrap, stub only the raw database read and announcement lookup, and use fresh synthetic server IDs to avoid cache reuse.

```python
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from scripts.settings_lane_matrix import build_matrix
build_matrix()
from utils import guild_config_accessors as a
from core.runtime import config_arbitration as ca
from services.settings_resolution import resolve_setting

async def read(g, key, default=""):
    return {0:"90", 2:"42"}.get(g, default) if key == "xp_cooldown" else default

async def check():
    with patch.object(a.db, "get_setting", read), patch.object(
        ca, "get_xp_announce_channel", AsyncMock(return_value=SimpleNamespace(value=None))
    ):
        for g in (1, 2):
            r = await resolve_setting(g, "xp", "xp_cooldown")
            print(r.provenance, r.value, await a._xp_config_loader(g)())
asyncio.run(check())
```

**Scanner caveat.** The static spec scan has 144 declarations but 12 blank logging keys (qualified _log_keys references), one blank leaderboard name (SETTING) and 140 known defaults. Use the loaded matrix for identity. [Logging](../../disbot/cogs/logging/schemas.py) and [leaderboard](../../disbot/cogs/leaderboard/schemas.py) demonstrate why equal counts alone cannot certify parity. Correct the existing scanner separately with fixtures before refreshing exports.

## Which decisions belong where?

Paths below refer to [services](../../disbot/services/), [schemas by feature](../../disbot/cogs/) and [Discord settings](../../disbot/views/settings/). These are task recommendations based on code paths. Discoverability still needs uncoached use.

| Owner or member goal | Existing path and decision |
|---|---|
| Install and come back later | **Automatic** permission scan and status. **Everyday** Use as is, choose existing resources, preview only requested changes. Offer the four server types optionally. Keep channel creation, automation_templates and staged Final Review **advanced**. A starter fills local gaps instantly on Save, a template can create resources. Never ask for both up front. |
| Welcome people and give access | **Everyday** preview the greeting, audience, destination and whether a role changes. Use Welcome for text, not the separate character access flow. **Advanced** [adventurer entry](../subsystems/new-member-start.md), visibility overwrites, automatic roles, counters, goodbye and DM exceptions. Show unavailable access separately. Reaction roles and interactive menus have separate lifecycles. Preserve role hierarchy and grant checks with the supervised owner. |
| Let moderators do one job | **Everyday** show permitted tasks and who can do them. **Advanced** specific capability grants, setup delegation, trusted and moderator tiers. [ADR 005](../decisions/005-capability-native-authority-and-flag-semantics.md) protects mutation checks. [ADR 008](../decisions/008-moderator-role-capability-native-authority.md) raises tiers. Neither command visibility nor bot permissions grant user authority. Verify the governance role arbitration and moderation scalar together before retiring either. |
| Keep games in one place | **Everyday** select actual destinations. [Routing profiles](../../disbot/services/cog_routing_profiles.py) can stage a server-wide games denial then allow name matches. Check zero matches and prior exceptions before applying. **Advanced** channel then category then server routing. Guild command access is a separate gate (050 defaults to all channels on miss, 096 deletion defaults false). Show the blocking rule and leave protections intact. |
| Apply different rules here | **Everyday** show filter, action and source together. [Message filters](../../disbot/services/message_filters.py) apply channel, legacy skipped channel, category, server. Threads follow their parent. Named lists add dynamic filters. [Place values](../../disbot/services/filter_places.py) separately resolve numbers/actions by channel, category, server. **Advanced** thresholds, wording, moderation escalation, raid and account checks, speech restrictions and swear jar. Keep private word editing via !wordmenu. A channel type must never overwrite protection. |
| Keep a private staff record | **Everyday** show log destination, audience and enabled events before binding. **Advanced** ignored actors/channels, event routing, transcript targets and sensitive edit, delete or voice capture. Keep worker errors and debugging **platform owner**. Check destination again if visibility changes. |
| Receive a support request or report | **Everyday** private launcher and staff destination, who receives transcript and closing DM. ticket_service checks eligibility and ticket_mutation owns writes, including the AI route. **Advanced** limits, blacklist and participants. Distinguish member support, AI support diagnostics and Hermes bug dispatch. No general abuse-report equivalence inferred. |
| Invite friends to play | **Automatic** keep independently invoked games easy to find. **Advanced** quiz hosting/timers/topics, blackjack and tournament fees (both zero by default), deathmatch timeout and ongoing counting/chain rules. A member can hide a shortcut without stopping invitations. **Member preference** give RPS, duel and creature challenges one entry point retaining each value (member_menu). |
| Start an adventure or train | **Everyday** who can start and whether external storytelling is available. The storyteller spec defaults true behind AI eligibility. Verify processing separately. **Member preference** character build and play choices. adventure_service stores turns and character_service handles training. Never reset progression from settings. |
| Earn XP quietly | **Everyday** route announcements independently of XP or pick “Keep level-ups quiet” personally. member_menu and level_up_feed check visibility. **Advanced** range, wait and threshold roles. A dedicated channel can protect general chat. Menno to decide whether server-wide silence deserves its own choice. Never reinterpret an empty destination as silence. |
| Manage rewards and funds | **Everyday** where the economy log goes and whether thanks earn karma. **Advanced** reaction, caps, cooldown, proof window and grants. Giveaway off blocks new starts, existing events continue per proof_channel schema. Keep treasury_service transactions, caller grants and individual balances separate. **Member preference** wallet sharing stays private unless chosen. |
| Control posts and notifications | **Everyday** show active jobs, destination, next local delivery and pause. leaderboard winners are off without a channel. **Advanced** leaderboard picture style, scheduled_posts and server_time_zone, news and event rules. reminder_service handles personal reminders. Distinguish personal subscriptions from server sends. |
| Find Help and personalise | **Member preference** Help appearance, pins, hidden shortcuts and rank card. member_menu projects permitted destinations and limits pins to five. Offer a reset for the current person's presentation only. Show why a feature is inaccessible separately from hidden. |
| Ask AI or make a picture | **Everyday** whether available, allowed places, data leaving Discord and confirmation of an action. **Advanced** server policy, exceptions and opt-ins. Memory has an independent zero-window and scan-off fallback. [Image generation](../operations/ai-image-generation.md), portraits and automatic image moderation have different triggers. Keep provider, budget, kill switches and raw logs **platform owner**. Migration 039 and AI schema at this base show 30 seconds. [#2807](https://github.com/menno420/superbot/pull/2807) and [#2809](https://github.com/menno420/superbot/pull/2809) are separate work. |
| Look up BTD6 information | **Automatic** direct lookup with source and freshness. **Advanced** strategy submission and version announcement channels, team association. **Platform owner** ingestion, cache and circuit breakers. Keep [ADR 006](../decisions/006-btd6-data-provenance-ownership.md) fact ownership. |
| Diagnose or undo a change | **Everyday** Check again, missing target, required permission and History for eligible actions. **Advanced** setup_diagnostics repair preview and invalid values. Keep raw platform diagnostics private. Check History conflicts and read after saving. |

## Keep the existing authorities

- **Default policy.** Keep [Q-0278](../owner/maintainer-question-router.md#q-0278--which-features-are-on-by-default-2026-12-23). A true default for an invoked or destination-dependent feature does not imply sending. [New server defaults](../../disbot/services/new_server_defaults.py) attempts seven local writes on a fresh setup (goodbye, logging master and five event groups). It ignores global values for this check and preserves stored false. Label these as setup choices only with reliable provenance. Do not copy them to existing servers. Keep sensitive logging, raids, automatic moderation, role and channel changes, unsolicited messages and AI processing under explicit control. Distinguish the existing word filter and any enabled lists from the automod master.
- **Redundant presentation.** Replace repeated decisions with links into the same writer. Use Discord Help and !settings for guided tasks, the dashboard for review, comparisons and History, AI for permitted previews. Preserve direct commands. Use the existing 28 numeric preset hints and [Q-0070](../ideas/settings-presets-and-ai-template-advisor.md) for suggested values with manual edits. No second catalogue. A good row reads “Spam limit · 6 messages · from this category · override here · follow category again”. Show the resulting value before clearing. Distinguish never set, inherited, created by setup, explicit off, unavailable and missing permission. The [binding status](../../disbot/core/resources/status.py) alone cannot establish send access.
- **Specialist data.** Leave scalar settings, resource IDs, provisioning, governance, command routing, filter policy, schedules, ticket access, AI policy, personal preferences and transactional game state in their present services. In the 22-key difference, active_tournament is runtime state (tournament_state_service), server_time_zone belongs to posts, XP and economy have rollback reads, and old log channels have conditional reads. **Obsolete candidate** skip_roles is documented as retired by [role keys](../../disbot/utils/settings_keys/role.py) after migration 052. No live consumer identified by constant/literal search. Retain historical data until compatibility checks cover older versions, backup restore and export. No deletion list inferred from names.
- **Recovery.** For any later consolidation, compare old/new reads first on synthetic fresh, upgraded, explicit false, zero, invalid, missing-target and conflict fixtures. Keep existing writer, audit and invalidation. Roll back presentation or reader independently. A later data migration needs a per-row before image and a guarded reverse operation that refuses subsequent edits. Avoid bulk reset or cross-server copy. For this PR revert the XP presentation commit to undo it. There are no data changes.

## Owner walkthrough for the next authorised slot

Use the [existing reservation and recording process](../planning/feature-completion/acceptance.md), [journeys](../planning/feature-completion/journeys.md) and [paired checks](../planning/feature-completion/shared-tests.md). Reserve writer and actors, record worker and panel versions, snapshot only synthetic fixtures, start uncoached, compare natural language where authorised, Help, command, panel and dashboard. Count attempts, backtracks, surprises and what another person sees. Stop on unintended exposure or sends.

1. **Fresh owner.** Install without Administrator. Cancel a Gaming preview, inspect DM and spam changes, then Use as is. Verify no optional resources or changed choices. Compare the seven starter values separately. Preview Welcome with an existing channel and confirm the audience before a supervised join.
2. **Returning owner.** Keep explicit off, custom XP, old log and channel IDs. Open a starter and skip. Change only welcome text and compare readback. Test level-up with chosen channel, older fallback, missing channel, economy log and neither. Expect one eligible post, none for a quiet member, continued XP. Never clear a real destination as a test.
3. **Member pair.** Allow games in one channel, check outside and in a thread. Decline one type of invitation and keep another. Hide a shortcut and verify access is unchanged. Check wallet visibility, leaderboard, training and progress after settings changes.
4. **Reduced rights.** Remove Send Messages at the target, recheck, restore. Deny a public staff log and an outsider ticket read. Revoke a moderator grant between preview and Save. Expect private refusal, no mutation and a useful way back. Test category rule, channel exception and return to parent with harmless fixtures.
5. **Recovery.** Cancel first. Make one eligible edit in Discord, check dashboard History, interrupt Undo with a second edit and require fresh review. Exercise absent versus explicitly disabled and missing resource. Reopen both surfaces, restore fixtures and release reservations. No live paid calls, role writes or scheduled sends without their own scope.

**Handoffs.** Session 01 should route ordinary phrases to the existing permission-aware task and explain what remains active. Session 02 should re-read state when “undo that” could refer to another speaker or server. Session 03 should compare schema, SQL, projection, stored cooldown and fallback after unrelated edits, including explicitly disabled AI. Leave role and menu acceptance with the supervised session.

