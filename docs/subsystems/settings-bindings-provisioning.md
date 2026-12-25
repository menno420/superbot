# Settings / bindings / provisioning subsystem — folio

> **Status:** `living-ledger` (area index). Source + binding contracts win.
> **Last updated:** 2026-06-10 (Phase 2 #654 + Help-overlay shipped-state corrections).

## Private administration panels

For **!automod**, **!imagemod**, **!security**, **!welcome**, **!counters** and
other protected configuration panels, the prefix command and a generic button
are visible in the channel. The caller has three minutes to press **Open privately**.
SuperBot checks the caller, server and current permission before building the
panel. If the button expires, run the command again. Existing slash commands
with private replies still open directly.

The same delivery rule covers privileged destinations reached from Help,
Finder and shared hubs. Member-facing entry points can remain shared.
Role configuration and server management open separately from the shared
message. The launcher's permission check does not replace checks on edits.
Old posts remain visible until a server operator removes them. Inspect old
policy summaries separately. Avoid entering sensitive arguments into chat.

The raw worker log buffer spans servers. Only the configured platform owner
can use **!query_logs**, **!recent_errors** or the **Recent Errors** button
to read it. Those responses are private. A server administrator cannot grant
this access. Use **!wordmenu** to edit the prohibited list without putting the
words in a public command. Channel inventories and overwrite details, AI policy
reports, and platform management panels also open privately.

For regression testing, compare the caller's view with an ordinary member's
view in the same channel, including Back, refresh and timeout. Verify a
different member cannot reuse a launcher and a revoked permission blocks a
new read. Never grant Administrator for this check.

## Private setup and permission checks

In the adaptive setup change (#2618), start with **/setup**. The public welcome and
**!setup** are generic launchers. Press **Start Setup** for a private review.
An ordinary member gets a private denial. Administrators can inspect the review.
The server owner, an explicitly delegated setup admin or the platform owner can
save changes. A bot permission never grants its caller permission to use a feature.

Choose features first. **Review permissions** explains the purpose, exposure,
scope and alternative for each permission. **Check again** reads the latest
Discord cache and the relevant services. **Use as is** and **Cancel** make no
changes. **Set up privately** opens the matching Essential Setup steps.
**Use existing only** avoids automatic resource creation. **All steps** opens the
longer wizard and skips unavailable operations. On a server that never finished
setup **All steps** is the highlighted button, and **Set up privately** also asks
what kind of server it is when the bot may clean up messages. A starter set only
fills in what the server never chose; it never writes "off". Only request a separate workspace
if the server wants a shared private setup channel. Saving applies one displayed
step at a time. Skipping leaves its settings alone. The advanced wizard retains
its separate staged review and confirmation.

| Access shown | What to do |
|---|---|
| Limited communication | Try another channel. If Discord delivers the interaction, continue privately. A fully inaccessible installation may require the owner to restore access in Discord. |
| Basic setup | Use existing channels. Check the individual results for cards, reminders, pictures and reaction polls. |
| Assisted setup | Pick an existing welcome channel, a private log channel or an existing staff role. |
| Automated where allowed | Confirm only the resource creation offered. Channel and role creation are independent. |
| Full for selected checks | Current checks passed for those choices. Quotas, command access, individual targets and feature settings still apply. |

### Choosing access

- Give **View Channel** and **Send Messages** in the intended channel. **Embed Links**
  supports cards and **Attach Files** supports uploads. Use text where available.
  **Read Message History** and **Add Reactions** support starting poll reactions.
  Buttons can work independently. Threads have separate send, creation and management rights.
- Keep **Manage Channels** off for private interaction setup and existing logs.
  A new workspace needs it plus view, send, embeds and history. New log and ticket
  channels also use attachment access in their initial overwrites. Each future ticket
  opens a private channel, so keep tickets off if creation is unavailable. Use an
  existing staff role. No bot role management is needed just to reference that role.
- For automatic role assignment, grant **Manage Roles** and put the bot above the
  chosen ordinary role. Otherwise assign it by hand. **Manage Messages** is for cleanup.
  **Manage Webhooks** is for optional webhook features. **View Audit Log** supports
  attribution. Staff can do these jobs directly. Timeout, kick and ban each have their
  own permission and target checks. Leave **Manage Server**, **Manage Expressions**
  and **Administrator** off for setup. Application intents are separate developer settings.
- For an existing private log or transcript destination, explicitly deny View Channel
  to everyone and grant access only to the intended staff and the bot. Remove other
  viewer grants. Staff delivery pauses if privacy or posting access cannot be proved.
  Check the configured destination and press **Check again** after a repair.
  Future eligible deliveries can resume. There is no replay of missed actions.
  See [logging](../server-logging.md) for the separate public moderation route.

The evaluator in `disbot/services/setup_capabilities.py` checks guild creation
permissions separately from a channel's effective permissions and target hierarchy.
`setup_review.py` combines these with feature settings and command policy. The labels
describe choices and never authorize mutations. Use-time checks and resource health
read current state on demand. This needs no polling loop. Migration 132 adds a nullable JSONB field to the existing
setup session. It holds ordered step indices, explicit skips and existing-only mode.
A single write saves this alongside the migration 099 cursor. It excludes permission
snapshots, free text and draft selections. **Resume setup** rechecks current access
and keeps automatic resource creation off. Older rows continue from the stored
index with the original eligible steps. Restart setup to choose a narrower scope.
A fresh private flow detaches any workspace message. Finishing clears quick
progress while preserving the advanced wizard draft.

## What & where

This area has three distinct mutation lanes: scalar/enum **settings**, Discord
resource-pointer **bindings**, and confirmed **resource provisioning**. Start in
`disbot/core/runtime/settings_registry.py`, `disbot/core/runtime/bindings.py`,
`disbot/services/settings_mutation.py`, `disbot/services/binding_mutation.py`,
`disbot/services/resource_provisioning.py`, `disbot/core/resources/`,
`disbot/services/governance_service.py`, `disbot/core/runtime/subsystem_capabilities.py`,
`disbot/views/settings/`, and `disbot/views/setup/provisioning/`.

## Rules & approved structures (binding — link, don't restate)

- `docs/setup-platform/settings-customization-roadmap.md` owns the three-lane model and ownership
  invariants; `docs/setup-platform/settings-customization-command-map.md` records live surfaces.
- A Discord resource ID is a binding, not a setting. Provisioning creates/reuses a
  resource only through preview + confirmation + audit; it is not an implicit
  binding mutation.
- `docs/capability-authority.md` owns the capability resolver and operator
  kill-switch rules. Every panel callback must re-check authority/capability at
  execution time; opening a panel is not authorization for later callbacks.
- Use `docs/health/platform-consistency-ledger.md` before adding another surface or write
  path. Ownership and allowed write paths remain in `docs/ownership.md` and
  `docs/runtime_contracts.md`.
- **Direct vs. draft lane choice** is canonical in `docs/ownership.md` §
  "Direct vs. draft mutation lanes": focused/reversible single-domain edits write
  directly through their audited service; compound/multi-setting/generated changes
  stage `SetupOperation` rows and apply through Final Review. Pick the lane by the
  *shape* of the change, not the panel you're in.

## Current state

- Settings registry/resolution/mutation, binding mutation/backfill, resource
  provisioning catalogue/pipeline, setup flows, governance/capability resolution,
  audits, and operator preset documentation are present.
- Settings UI includes typed editors, invalid-setting and missing-binding surfaces;
  setup includes scan/draft/review/provisioning flows. Source remains authoritative
  on which entries are actually registered and exposed.
- **Hub discovery is actionable-groups-only (audit Phases 0+1, shipped #640,
  2026-06-09):** `services/customization_catalogue.actionable_settings_groups()` is
  the one inclusion rule (editable scalar · binding · provisionable resource ·
  declared domain panel — real `DomainPanelSpec` registrations since **Phase 2,
  #654 2026-06-10**; the Phase 1 `DOMAIN_CONFIG_SUBSYSTEMS` frozenset is retired,
  pinned gone by `test_domain_panel_declarations.py`); the hub select paginates past Discord's 25-option cap and
  `SettingsHubView.create(author, guild_id)` marks routed-off groups via per-guild
  cog routing while keeping them reachable. Audit + phase queue:
  [settings audit §11](../archive/planning/settings-cog-centralization-audit-2026-06-09.md).
- Platform consistency remains a useful contract/reference inventory, but its
  Phase-2 implementation-status cells are stale as of the 2026-06-06 readiness review.
  Verify a cell against source before treating it as pending work. The settings
  roadmap's S7–S12 milestone labels likewise need reconciliation before use as current
  sequencing.

## Plans / pending approval

`docs/setup-platform/settings-customization-roadmap.md` and its command map are the starting plans
for coverage work. The comprehensive [Adaptive Setup, Access, Profile, and Routine Platform plan](../planning/adaptive-setup-access-routine-platform-2026-06-08.md) maps the longer-lived read-model, profile, routine, and Personal Setup sequence; it is planning, not implemented. Future changes must identify the lane and owner first, then state
migration/backfill needs, cache invalidation, audit behavior, tests, and rollback or
safe-disable behavior before implementation.

- **`docs/planning/ai-btd6-answerability-roadmap-2026-06-09.md`** (`plan`) — conditionally plans one AI-settings vertical slice after a centralized effective-settings introspection read model exists; it does not approve a broad Settings Manager rewrite.
- **[`docs/archive/planning/settings-cog-centralization-audit-2026-06-09.md`](../archive/planning/settings-cog-centralization-audit-2026-06-09.md)** (`plan`) — source-verified audit of scalar settings, settings-adjacent domains, UI discovery/editability gaps, and the phased convergence roadmap.

- **[Help cog customization audit and roadmap](../archive/planning/help-cog-customization-audit-2026-06-09.md)** (`plan`) — maps Help/hub/access/customization ownership; its catalogue + projection + audited presentation-overlay sequence **shipped 2026-06-10** (Q-0055–Q-0059 answered; seam #657, overlay store #659) — the overlay **editor UI** (audit Phase 5) is the open tail.

## Ideas (not approved)

Do not create a generic "configuration" write path that collapses the three lanes.
New preset or setup conveniences are candidates only when they reuse the canonical
mutation/provisioning services and preserve operator confirmation.

- [`docs/ideas/settings-presets-and-ai-template-advisor.md`](../ideas/settings-presets-and-ai-template-advisor.md) —
  the AI template/preset advisor (captured only, gated). Note: its §1 — the
  **presets + preset-then-edit + manual-entry everywhere** posture — is a
  *decided* owner posture (**Q-0070**, 2026-06-10), routed into the settings
  audit's Phase 4 row; only the advisor itself is an idea.

## Next candidates

1. Select an inconsistency from `docs/health/platform-consistency-ledger.md`; verify the
   live registry, command/panel surface, and canonical mutation path before fixing it.
2. For a new setting/binding, plan additive migration/backfill (if needed), cache
   invalidation, audit, callback re-check, tests, and rollback together.
3. Extend provisioning only through catalogue → preview → confirmed apply → audit,
   with partial-failure and retry behavior documented.

## Production-readiness reviews

- [`docs/planning/production-readiness/settings-bindings-provisioning-production-readiness-map-2026-06-12.md`](../planning/production-readiness/settings-bindings-provisioning-production-readiness-map-2026-06-12.md) — source-verified Done / Partial / Not Done inventory and production blockers (2026-06-12).

## Related docs

`docs/setup-platform/settings-customization-roadmap.md`, `docs/setup-platform/settings-customization-command-map.md`,
`docs/planning/adaptive-setup-access-routine-platform-2026-06-08.md`,
`docs/setup-platform/resource-provisioning-overview.md`, `docs/capability-authority.md`,
`docs/health/platform-consistency-ledger.md`, `docs/setup-platform/operator-settings-presets.md`,
`docs/ownership.md`, `docs/runtime_contracts.md`.

## Cross-area extension routing (not approved)

The [server-management/setup/access/routine extension routing draft](../archive/planning/server-management-extension-routing-2026-06-08.md) preserves this folio's three mutation lanes while routing announcement/routine and guidance ideas. The [UX/mobile-first roadmap draft](../archive/planning/ux-discoverability-mobile-roadmap-2026-06-08.md) routes presentation work through existing panels and standards rather than a new UI framework.
