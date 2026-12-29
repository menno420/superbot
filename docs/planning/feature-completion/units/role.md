# Roles — completion certificate

> **Status:** `living-ledger` — per-unit completion certificate; updated as the unit is assessed /
> certified. Source + merged PRs win. System: [`../README.md`](../README.md).

## 29 December supervised checks (Q-0291)

**Assessed with two Discord accounts in one isolated guild. Owner sign-off remains open.**

- Earlier evidence on 84098b14 (#2805) supersedes the chat refusal below. Both a new
  title and a dropdown correction kept the same unpublished draft and its two-choice
  limit. The owner discarded it. On 1057a8a5 (#2806) a deleted target offered only
  the saved-mode reset. The owner cleared it and verified the empty list.
- On 1057a8a5, the same Help sentence offered the owner an action, withheld that
  action from an ordinary member and offered it to the same member with Manage
  Roles alone. Revoking that permission before New message submission produced
  a private refusal and no post. The owner published a five-choice menu. Profiles
  showed separate selections. A dashboard rename updated the same Discord post.
- On 32328d49 the original dropdown accepted another choice while keeping the
  previous one. An anchor reaction added a third role. Removing it kept both
  earlier choices. The other account checked the profile in both states.
- A temporary moderator made a separate wave binding. Both Remove and Mode
  were open when the grant was revoked. Trying Unique and unlinking each
  returned a private Manage Roles refusal. A fresh owner panel still showed
  Normal and the same binding. Both temporary bindings, posts and delegation
  roles were removed. The removal receipt correctly explained retained reactions.
- On ba7ad1b2 (#2840), an ordinary member used Roles → Choose roles. Only that
  account saw the link and following it opened the original post. The owner
  deleted the disposable menu on the website. The post disappeared and a fresh
  lookup offered guidance without the old link. The five disposable roles
  remained as advertised. The owner removed each by ID and verified the empty
  role list on the website. Earlier, Help → Choose my roles → Back had also
  restored the private search results.
- Remaining coverage includes loss of access during recent-message and ID
  selection, concurrent redraws, an externally deleted menu and uncoached use.

## 28 December verification (Q-0291)

- #2773 adds the continuous preview. #2778 removes the extra launcher. In isolated Discord QA on
  60b22cfb, the owner opened `!help`, `!roles`, `!rolemenu`, `!selfroles`, `!reactroles` and
  `!reactionroles`. The two menu commands agreed, as did the two emoji commands. New menu updated
  one message and offered Games first. No menu or binding existed at baseline.
- The owner published Games in four actions counting the command, New menu, template selection
  and Post. The other account received a private refusal on Change. Its profile showed Minecraft
  and Roblox after selecting both, then only Minecraft after deselecting Roblox. A separate emoji
  binding added and removed Roblox while keeping Minecraft. The binding was removed.
- The ordinary member saw guidance. With only Manage Roles added, the same member opened Role
  Menus. Revoking the permission blocked New menu on that open panel.
- #2775 merged and all three services reached 80bc66df. It supplies the administrator page and shared publisher. The website preview must describe
  multi-selection exactly as Discord does. No role-menu History or Undo guarantee.
- Recovered acceptance after #2775 and #2779. The original published post survived both
  worker releases. With Pick one, the member profile showed one choice at a time across
  dropdown and button changes. Guide retained five choices through Advanced and Done.
  Cancel then Discard left the saved list intact. Saving from Help updated the original
  post. A subsequent save from an older public draft was refused. This was sequential.
- Five English/Dutch Help searches returned actions after #2779. Welcome Entry and reaction
  actions opened. Help still opened a private editor. Test Back and Close for leftover panels.
  The previous run removed its menu, binding, target, five choices and delegation role.
  Member and empty menu/binding state were checked.
- The owner server list omitted a newer server even after reload. The list comes from Discord
  at sign-in. #2789 exposed Refresh my servers with Discord. Live refresh used the browser's
  active member account, replacing the older dashboard identity. The saved owner login had
  expired. Verify Discord web identity before refresh, then check the signed-in name again.
- In the 360px demo the existing editor fit horizontally but Make another silently replaced
  work. This was a demo layout check only. A deterministic overlap test at the shared publisher
  reproduced two accepted writes from the same version. The worker now refuses an overlapping
  edit until the first finishes. Cancellation releases the reservation. This test simulates
  an unreachable Discord message and checks stored edits, not actual delivery. It covers one
  worker loop, not competing workers, deletion, reposting or two independent new posts.
- #2790 live demo only. Before deployment, Copy replaced an unsaved title without a prompt.
  After deployment, dismissing the prompt preserved that title. Confirming Cancel editing
  reset the draft and preserved the listed post. At 360 CSS pixels, Games fit without
  horizontal overflow. One previewed a swap, five prospective roles and the chosen channel.
  Simulated Post returned to Finish editing, which cleared the destination. Desktop restored.
  Warnings are not persistent draft storage.
- After #2791 an ordinary member used `!roles` → Community → Help on one public reply
  without management buttons. Find something → “where can I pick my roles” → Choose my
  roles explained there was no usable menu. Back to results reused the single private
  search message. Dismiss cleared it. This does not cover the administrator Help editor.
- Authenticated follow-up after #2793. Owner sign-in for Discord and dashboard restored the
  missing server under You own it. The live AI created a two-button Pick one draft from one
  mention. Dashboard showed no new roles or menu before publication. Another account's Guide
  press was privately refused. Two follow-ups received the cooldown hourglass and one
  style-only edit produced a name error. No successful live revision in this run.
- Owner chose Channel and Post. Member added the first role. At 360 CSS pixels, the signed-in
  editor fit without horizontal overflow or clipped fields. Website changed title and style
  to dropdown on the original post. A stale Discord save was refused. Discard returned to
  the new title. The member's private receipt confirmed replacing the first role with the
  second. Discord restored buttons and a stale website save was refused. Change reopened
  the current version. The dashboard link and original member message ID agreed throughout.
- Member removed the second role. Keep it preserved the menu, then website deletion removed
  its message. Both test roles were removed by recorded ID. No choices left on the member,
  no test roles or menus on the refreshed website. Browser dimensions and AI settings restored.
- #2795 live, after cooldown. A single mention requested a two-choice button menu here.
  Both accounts saw one draft with the correct channel and Pick one. Asking to change the draft
  to a dropdown edited that same message, retaining both choices and linking to it. The website
  showed neither role before approval. Post created two roles and one member dropdown.
- Submitted a website title change and Discord button change together. Discord reported that
  someone was saving the menu. The website receipt linked to the original post, where the member
  saw the new title with the original dropdown. Cancel → Keep editing retained the unsaved buttons.
  Cancel → Discard draft returned to the winning title. This exercises the single-worker guard,
  not distributed locking or races with delete, repost or creation.
- Website deletion removed that post. Both roles were deleted through SuperBot by their recorded
  IDs. The refreshed site showed neither menu nor role. AI switches restored and checked on reload.
  Owner `!roles` → Role Menus → Back → Community stayed in one message.
- Idle RSVP preview controls were disabled after ten minutes. A separate fresh preview
  showed the #2797 recovery instructions. After the #2800 worker restart, Guide gave a private
  expiry notice. `!rolemenu` returned a new empty list. There is no unsaved draft restoration.
- Live emoji request without a target opened a private mixed search. Reaction setup → Add →
  Pick recent offered a private message picker. No target selected and no binding created.
  AI was restored and both switches were checked on reload.
- #2800 owner Role hub → Reaction Roles → Role Menus → Back to Reaction Roles → Back
  reused one message without a private duplicate. No bindings existed. Staff permission loss
  at removal, mode selection, refresh and menu open was exercised offline.
- #2798 offers retry when guild membership cannot be confirmed. Owner access recovered on
  reload during a rollout. The amended fallback was tested offline, not induced in production.
- #2799 owner `!help let members choose games` opened a public author-bound result. Another
  account was refused privately. Back led to an unregistered role hub that rejected re-entry.
  #2801 returned to the original result, with successful re-entry twice on one message,
  including after Cancel → Discard draft. On the final worker the reaction loop also completed,
  but two rapid transitions needed a retry after redraw. Cause unconfirmed.
- **Still to verify before certification.** Repeat delegated access and revocation on the
  latest reaction paths, check rapid transitions, and verify targeting and cleanup on a new
  message. No claim of automatic draft restoration or exhaustive coverage of every staff
  tool. See [the queue](../../../NEXT-TASKS.md).

> **Unit:** `role` · **Type:** server-fn · **Family:** management
> **State:** ◐ assessed · **Assessed:** 2026-06-28 · **Certified:** —
> Source: `disbot/cogs/role_cog.py` (`RoleHubPanelView` + commands + Help hook) ·
> `disbot/views/roles/` (`reaction_panel.py` · `role_menu_view.py` · `role_menu_builder.py` ·
> `_role_pack_flow.py` · `exemptions_panel.py`) ·
> `disbot/services/role_automation.py` (audited member-assignment seam) ·
> `disbot/services/role_lifecycle_service.py` (audited role create/edit/delete) ·
> `disbot/services/reaction_role_service.py` · `disbot/services/role_grants_service.py` (temp-roles) ·
> `disbot/services/role_exemption_service.py` · `disbot/cogs/role/schemas.py` ·
> `disbot/utils/settings_keys/role.py` · `disbot/utils/role_packs.py`

> Assessed during the completion-first arc (Q-0209). Roles is a **broad, mature** unit (the Carl-bot-
> mature reaction-roles arc #1234…#1279 plus admin role ops + temp-roles): self-assign via emoji
> reactions **and** button/dropdown menus (normal/unique/verify modes), admin create/grant/revoke, temp
> roles with expiry sweep, colour + gradient presets, and role packs. It is **architecturally clean** —
> every member mutation routes through the audited `role_automation` seam (perm + hierarchy preflight,
> classified per-member failures, dead-binding self-heal) and every role-object op through
> `role_lifecycle_service`, both pinned by AST invariants. The honest gaps are **best-in-class breadth**
> (the gated web builder, exclusive role groups / per-menu limits, emoji-triggered *temp* roles, bulk
> member grants) — feature scope, not defects.

- Delegated reaction roles, offline only. Inspection found that New message could post after
  Manage Roles was revoked while the form was open. All three forms and the recent-message
  selection now recheck access. Tests cover revoked and wrong-server forms, revoked removal
  and both mode steps, plus a permitted post with mentions disabled. The post still precedes
  role selection. Check the actual Discord picker and form after revocation before signing off.

- Offline chat checks cover removing a single named choice, English title and Dutch description,
  numeric limits, unchanged edits, unresolved channels and isolation between authors, channels
  and guilds. These are handler tests. Live tool selection and draft recovery are still open.
- Offline dashboard script with simulated form controls and confirmation responses. Copy had no
  destination, navigation raised the unsaved guard, rejecting discard kept the draft and accepting
  cleared it. Copying the original again worked. Real Chrome focus and closure remain unverified.

- Role forms now refuse stale submissions privately. [Guided checks and open live retest](../../../../.sessions/2026-12-28-harbor-guard.md)
  cover replacement, active saves, changed drafts and changed screens. The simulated dispatch
  window does not establish why the earlier live clicks needed a retry.

- Dashboard delegation, automated only. Manage Roles alone leaves the administrator editor
  inaccessible. The server list now points these moderators to the Discord hub. Verify with a
  real account after deployment. No access policy change.

- #2803 guided regression on ee23f79a, worker and panel successful. Owner server list showed
  the new Discord route. Reaction Add explained immediate posting privately. Most recent opened
  the emoji form and reached a role picker, but the only choice was managed by Discord. No binding.
  Live chat created an unpublished three-choice button draft limited to two. The model declined a
  title change and a dropdown change after an hourglass retry. In another owner tab, Look replaced
  the screen while Words was open. Submitting the older form gave a private refusal and retained
  the original title. Done → Cancel → Discard returned to the empty list in place.
  AI master restored off and ordinary messages on after reload. No roles created. Recheck chat
  after the routing change. Two owner tabs do not establish delegated access.

- Reaction walk on ee23f79a, owner only. New message posted before linking and explained
  that state. Anchor binding seeded one reaction. The member profile gained the role on
  reaction and lost it on removal. Unique saved with an explanation. Pick recent and Apps →
  SuperBot → Add reaction role reached the same target ID at role selection. Removing the
  binding left the seed visible. By ID added a wave binding. After deleting the role and
  post, Clean up removed one dead binding. Dashboard no longer offered the role. Mode still
  displayed Unique for the deleted post while refusing access without bindings. Reset pending.
  Verify two independent members and isolated message deletion separately.

## Rubric (server function)

### A. Functional completeness — "does its job, in every case"
- [x] **Core promise delivered** — emoji reaction-role bindings (`reaction_role_service.py`) +
      button/dropdown role menus (`role_menu_view.py`, restart-durable) with normal/unique/verify modes;
      admin role create/grant/revoke (`role_lifecycle_service` + `role_automation.apply`); temp-roles
      with expiry sweep (`role_grants_service.py`); time/XP auto-role thresholds.
- [ ] **Every best-in-class sub-option exists** — ❌ **partial.** Has: multi-emote per message,
      channel/message pickers, colour + gradient presets, role packs, verify/unique modes, exemptions.
      **Missing vs Carl-bot:** web builder (gated — Surface A) · mutually-exclusive role *groups* /
      per-menu max-N enforcement (the `max_roles` field exists; no group constraint) · emoji-triggered
      *temporary* role · in-place menu-message edit (Save posts a new message) · bulk multi-member grant ·
      menu-option reorder. → punch-list #2.
- [x] **Failure modes honest** — hierarchy/permission preflight via `check_preflight` +
      `_blocking_verdict`; classified per-member `ApplyError` codes surfaced via `summarize_failures`;
      dead reaction-role bindings self-heal (dropped + audited as `system`); per-member isolation (one
      failure never aborts the batch).
- [x] **Idempotent** — already-held roles are skipped (no-op emits nothing, `role_automation.apply`);
      unresolved tiers dropped rather than dangling.

### B. Reachability & UI — "the most convenient way"
- [x] **Command panel(s) exist** — `RoleHubPanelView` (persistent, 7 buttons: Create · Manage · Time ·
      XP · Reaction · Diagnostics · Exemptions), each rendering a sub-panel in place; the reaction
      builder (`reaction_panel.py`) and role-menu builder (`role_menu_builder.py`) are full CRUD flows.
- [x] **Reachable every natural way** — `!rolemenu` entry point + Help hook (`build_help_menu_view`) +
      Community-hub child (`parent_hub: community`); admin commands `!rolesettings`/`!rolecreator`.
- [x] **Integrated into the Setup wizard** — role-templates section (`views/setup/sections/`) +
      time/XP auto-role staging.
- [x] **Return navigation** — sub-panels use `.edit_message()` + `attach_back_button` to the parent; no
      dead-ends.
- [x] **In-place, not spammy** — panels edit in place; ephemeral pickers for the builder steps.

### C. Convenience
- [x] **Multi-emote + pickers** — multiple emotes per message (PK is per-emoji, #1234); channel +
      most-recent/pick/new/by-ID message pickers (#1243); bulk role-pack create (`_role_pack_flow.py`,
      #1300/#1302).
- [x] **Presets** — colour presets (`_helpers.py`), gradient presets (gated on
      `supports_role_gradients`), curated role packs (`utils/role_packs.py`).
- [x] **Clear feedback** — operator results show succeeded/failed + a classified failure summary
      (`role_cog.py` `_format_role_check_result`); member-facing menus show per-mode hints.

### D. Authority & safety
- [x] **Authority re-checked at callback** — cog decorators (`has_permissions(administrator/manage_roles)`)
      **and** per-button re-checks (`manage_roles`/`administrator`) **and** panel-level `_can_manage`
      re-checks at callback; settings specs require `role.settings.configure`.
- [x] **All mutations through audited seams** — member grants via `role_automation.apply` (perm +
      hierarchy preflight, `actor_type` threaded, `audit.action_recorded` per change); role-object ops
      via `role_lifecycle_service` (`role.lifecycle_changed` + audit). Pinned by
      `test_no_direct_role_mutations.py` (no direct create/edit/delete in the role surfaces) +
      `test_no_direct_role_threshold_writes.py`.
- [x] **Resource creation safe** — auto-created colour roles go through the audited
      `RoleLifecycleService.apply` (`ensure_role`), not raw `guild.create_role`.
- [x] **Reuses governance** — capability floor; exemptions via `role_exemption_service`; no second
      allowlist.

### E. Configuration
- [x] **Bindings + settings through the proper seam** — reaction-role binds/unbinds through the audited
      `reaction_role_service` (`_emit`); settings (`REACTION_ROLES_ENABLED`, `TIME_ROLES_STACK`,
      `XP_ROLES_STACK`) via `SettingSpec`s with `capability_required`; threshold writes through the
      audited `role_automation.set_{time,xp}_threshold`.
- [x] **`settings_keys` constants** — `utils/settings_keys/role.py` (no raw strings in the views).
- [x] **Typed widgets** — builder uses selects/pickers; settings are typed specs.

### F. Wiring & discoverability
- [x] **Registry** — key `role`, `category: management`, `visibility_tier: administrator`,
      `entry_points: [rolemenu]`, `parent_hub: community`, related `[xp]`, 4 capabilities
      (`subsystem_registry.py`).
- [x] **Discoverable in Help** — `build_help_menu_view` hook; Community-hub child.
- [x] **Homed in `ownership.md`** — role create/edit/delete via `role_lifecycle_service`; thresholds via
      `role_automation`; reads + `reaction_roles` via `utils/db/roles.py`.

### G. Tests & evidence (required for ✔)
- [x] **Behavior tests** — `test_role_automation.py` (compute_assignments / preflight / apply isolation /
      error classification), `test_role_automation_thresholds.py`, `test_role_lifecycle_service.py`,
      `test_role_grants_service.py` (grant + expiry sweep), `test_role_exemption_service.py`,
      `test_reaction_role_service.py`, `test_reaction_roles_refinement.py` (multi-emote / picker /
      self-heal), `test_role_menu_view.py`.
- [x] **Authority/seam tests** — `test_no_direct_role_mutations.py` +
      `test_no_direct_role_threshold_writes.py` (AST fences); callback re-checks in view tests.
- [x] **Mutation-seam tests** — audit emission asserted on grants/threshold writes.
- [ ] **Live walkthrough recorded** — pending. → punch-list #3.
- [ ] **Owner ✔** — pending. → punch-list #4.

## Punch-list (clear these to certify)

1. **Web builder (Surface A)** *(owner-paced / gated)* — the hosted reaction-role builder, the one
   remaining piece of the overhaul plan ([plan](../../../archive/planning/reaction-roles-overhaul-plan-2026-06-21.md)).
2. **Best-in-class breadth (rubric A)** *(owner-paced, deepening)* — mutually-exclusive role *groups* /
   enforced per-menu max-N · emoji-triggered temp-roles · in-place menu-message edit · bulk multi-member
   grant · menu-option reorder.
3. **Live walkthrough** *(owner / live-bot)* — `/verify-bot` boot + scripted click-through (reaction
   builder → bind multi-emote → self-assign → temp-role grant + expiry → admin create/revoke), with
   screenshots.
4. **Owner sign-off** — maintainer uses it and confirms "it does its job the most convenient way."

## Evidence
- **Tests:** `tests/unit/services/test_role_automation*.py` · `…/test_role_lifecycle_service.py` ·
  `…/test_role_grants_service.py` · `…/test_role_exemption_service.py` ·
  `tests/unit/.../test_reaction_role*.py` · `tests/unit/invariants/test_no_direct_role_mutations.py` ·
  `…/test_no_direct_role_threshold_writes.py`
- **Walkthrough:** pending (punch-list #3)
- **Owner sign-off:** pending (punch-list #4)

## Verdict
Roles is **broad and architecturally clean** — Carl-bot-mature reaction roles + role menus + admin ops +
temp-roles, every mutation through an audited seam (two AST invariants), classified failure handling,
dead-binding self-heal, presets and packs. It is **not yet `✔ certified`**: the gaps are the **gated web
builder** (#1) and **best-in-class breadth** (exclusive groups, emoji temp-roles, bulk grant, in-place
edit — #2), plus the owner walkthrough/sign-off (#3/#4). No safety/audit/dead-end issues found.
