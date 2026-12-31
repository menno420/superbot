# XP & levels — completion certificate

> **Status:** `living-ledger` — per-unit completion certificate; updated as the unit is assessed /
> certified. Source + merged PRs win. System: [`../README.md`](../README.md).

> **Unit:** `xp` · **Type:** server-fn · **Family:** progression
> **State:** ◐ assessed · **Assessed:** 2026-06-28 · **Certified:** —
> Source: `disbot/cogs/xp_cog.py` (`!rank` · `!xpmenu` · admin `!givexp`/`!resetxp`/`!xpconfig` + Help
> hook) · `disbot/cogs/xp/listener.py` (message XP + level-up + threshold-role grants) ·
> `disbot/cogs/xp/stage.py` · `disbot/views/xp/` (`main_panel.py` `_XpHubView` · `config_panel.py` ·
> `modals.py`) · `disbot/services/xp_service.py` (audited XP seam) · `disbot/utils/db/xp.py` (curve +
> primitives) · `disbot/utils/rank_render.py` (H3 rank card) · `disbot/cogs/xp/schemas.py` ·
> `disbot/utils/settings_keys/xp.py` · setup: `disbot/views/setup/sections/roles.py`

> Assessed during the completion-first arc (Q-0209). XP is **functionally solid**: message XP with
> per-user cooldown, a quintic level curve, `!rank` with a themed H3 image card, level-up role rewards
> (XP-level + time-in-server, with a stacking/single-role toggle), level-up announcements, admin
> give/reset, and a persistent `!xpmenu` hub. **During this assessment a real audit gap was found and
> fixed at the root (BUG-0029):** the level-up role grants used a *direct* `member.add_roles`/
> `remove_roles` call that emitted **no audit event** — they now route through the audited
> `role_automation.apply` seam (audit + shared hierarchy preflight), pinned by a new AST invariant. The
> remaining gaps are **best-in-class breadth** (no no-XP channels, no per-channel/role XP multipliers, no
> voice XP, hardcoded curve) — feature scope, not defects.

## 30 December · Held candidate [#2882](https://github.com/menno420/superbot/pull/2882)

[Cloud evidence](../../../../.sessions/2026-12-30-qa30-recovery.md) for #2875. Live assessment remains open.

A standalone game award now uses the same transaction discipline as its callers. Offline faults cover cancellation and level transitions. Check a delayed announcement after an XP correction and a recently expired role. A decrease below the first threshold still needs an owner policy.

## 29 December · Held [#2879](https://github.com/menno420/superbot/pull/2879) in review for #2875

Source, automated fixtures and independent peer review on the [combined code](https://github.com/menno420/superbot/commit/20d343de8af288a56e94d1106129b69275113e69). See [handoff](../../../../.sessions/2026-12-29-qa29-deep.md) for evidence boundaries. No new live verdict.

A failed message tally could leave XP and a level committed and announced. Standalone awards and resets now share the XP transaction with lifetime and daily tallies. The first reset locks an absent member via a zero row. Chat entries share one UTC day even at a week boundary. Injected exceptions, cancellation and competing writes are in the disposable database suite. Other game scores and post-commit notification retries are separate.

- [ ] Compare one threshold chat award, XP, leaderboard movement, role, cooldown and announcement. Verify a later Work action, reset only disposable progress. Decide what should happen to earned roles after administrative XP corrections.

## 29 December 2026 · Branch evidence and pending live checks

[Candidate #2875](https://github.com/menno420/superbot/pull/2875) tests a rank subject hiding while a public card renders and while another edit is pending. Recheck with a consenting second account and restore the original visibility. Check the image disappears and the second account cannot reopen hidden details. Verify the actual XP delta on an eligible Work claim. No progress reset.

Assessment remains open. See the [supervised handoff](../../../../.sessions/2026-12-29-qa29-cloud.md) and [live checklist](https://github.com/menno420/superbot/issues/2838).

## Rubric (server function)

### A. Functional completeness — "does its job, in every case"
- [x] **Core promise delivered** — message XP (15–25) with a configurable per-user cooldown
      (`listener.py`, `check_cooldown`), quintic level curve `5·L²+50·L+100` (`utils/db/xp.py`),
      `!rank` (stat views XP/coins/both + other providers), leaderboard (the separate Leaderboard unit),
      level-up role rewards (XP-level + time-in-server) with a stacking/single-role toggle, level-up
      announcements to a bound channel.
- [ ] **Every best-in-class sub-option exists** — ❌ **partial.** **Missing vs MEE6/Arcane:** no-XP
      channels · no-XP roles for *gain* (the exemption service only exempts role *grants*) ·
      per-channel/role XP multipliers · voice XP · admin-tunable level curve · mass-reset · rank-card
      style choice (the `rank_embed_style` schema field is unused). → punch-list #2.
- [x] **Failure modes honest** — cooldown is stateless/idempotent (re-checks `last_xp` each message);
      role-grant failures now classified by `role_automation` (perm/hierarchy preempted once per batch)
      instead of a bare per-call catch; the whole role-grant block is wrapped fail-safe.
- [x] **Idempotent** — re-earning a held role is a no-op; `xp_service` event subscribers are replay-safe.

### B. Reachability & UI — "the most convenient way"
- [x] **A command panel exists** — `_XpHubView` (`!xpmenu`): renders the H3 rank image card, stat-switch
      buttons (Both/XP/Coins), and admin Configure/Give/Reset buttons; degrades to an embed when Pillow
      is absent (`views/xp/main_panel.py`).
- [x] **Reachable every natural way** — `!xpmenu` + `!rank` entry points + Help hook
      (`build_help_menu_view`, which stashes the rank card for the help-nav attachment seam) +
      Community-hub child (`parent_hub: community`).
- [x] **Integrated into the Setup wizard** — the "Auto roles (time & XP)" section
      (`views/setup/sections/roles.py`) stages both time and XP role tiers; the Essential Setup "reward
      active members" step sets XP rate + level/time role rewards (#1434).
- [x] **Return navigation** — the hub→Config panel has a Back button; the `!rank` stat-switch is an
      in-place ephemeral toggle; no dead-ends.
- [x] **In-place, not spammy** — `!xpmenu` persists; `!rank` toggles in place; config modals edit in
      place.

### C. Convenience
- [x] **Admin XP ops** — `!givexp`/`!resetxp` commands + hub Give/Reset modals (member picker + a
      typed "CONFIRM" guard on reset), routed through `xp_service.award`/`reset` (audited).
- [x] **Sensible defaults** — XP 15–25, cooldown 60s (preset picker 0/15/30/60/120/300), in-place
      announcement channel by default.
- [x] **Clear feedback** — the rank image card (900px, stat grid + level progress bar, H3 engine
      parity with profile/leaderboard); admin actions confirm.

### D. Authority & safety
- [x] **Authority re-checked at callback** — admin commands `has_permissions(administrator=True)`; the
      hub's Configure/Give/Reset buttons re-check `guild_permissions.administrator` at callback entry.
- [x] **All mutations through audited seams** — XP grants/resets via `xp_service` (single authority;
      emits `EVT_XP_AWARDED`/`EVT_LEVEL_UP`/`EVT_XP_RESET`; reset fires `audit.action_recorded`), pinned
      by INV-G (`test_inv_g_xp_service.py`). **Level-up role grants now route through the audited
      `role_automation.apply` seam (BUG-0029 fix, this PR)** — `audit.action_recorded` per role change +
      shared hierarchy preflight, replacing the prior direct `member.add_roles`; pinned by
      `test_no_direct_xp_role_mutations.py`.
- [x] **Settings/binding writes audited** — XP range/cooldown via `SettingsMutationPipeline`; the
      announce channel via `BindingMutationPipeline`.
- [x] **Reuses governance** — capability floor (`xp.*`); exemption service for no-grant roles.

### E. Configuration
- [x] **Settings route through the pipeline** — `XP_SETTINGS` (xp_min/xp_max/xp_cooldown) +
      `XP_BINDINGS` (announce_channel) via `SubsystemSchema`, registered at cog load (`schemas.py`).
- [x] **`settings_keys` constants** — `utils/settings_keys/xp.py` (modals write through the pipeline,
      not raw KV).
- [x] **Typed widgets / config-input-standard** — range modal (min/max with max≥min validation),
      cooldown (free-form + preset hint), optional channel id.
- [ ] **Every option configurable** — ⚠️ the level **curve** is hardcoded (no admin override) and the
      `rank_embed_style` preference is defined but unwired. → punch-list #2.

### F. Wiring & discoverability
- [x] **Registry** — key `xp`, `category: progression`, `visibility_tier: user`,
      `entry_points: [xpmenu, rank]`, `parent_hub: community`, related `[role]`, capabilities
      `xp.rank.view`/`xp.leaderboard.view`/`xp.settings.configure` (`subsystem_registry.py`).
- [x] **Discoverable in Help** — `build_help_menu_view` hook (with the rank card via `help_nav_card`).
- [x] **Homed in `ownership.md`** — `services/xp_service.py` owns XP mutations (INV-G); role grants now
      homed under `role_automation`.

### G. Tests & evidence (required for ✔)
- [x] **Behavior tests** — `test_xp_service.py` (event emission, reset audit), `test_xp_helpers_rank.py`
      (rank fetch-once, card attach, Pillow fallback, off-board member), `test_rank_render.py` (card
      geometry), `test_xp_hub_panel.py`, `test_xp_cog_admin_routes.py`, `test_xp_cog_rank_provider.py`,
      `test_xp_participation_gate.py`, `test_xp_listener_roles.py`.
- [x] **Authority/seam tests** — INV-G (`test_inv_g_xp_service.py`) + the **new**
      `test_no_direct_xp_role_mutations.py` (role grants route through `role_automation`); modal
      pipeline tests.
- [x] **Mutation-seam tests** — XP via `xp_service` (audited); role grants via `role_automation` (audit
      asserted in `test_xp_listener_roles.py`).
- [ ] **Live walkthrough recorded** — pending. → punch-list #3.
- [ ] **Owner ✔** — pending. → punch-list #4.

## Punch-list (clear these to certify)

1. ~~**Level-role grants bypass the audited seam**~~ — ✅ **FIXED 2026-06-28 (BUG-0029, this PR):**
   `_apply_xp_threshold_roles` now routes through `role_automation.apply` (audit + hierarchy preflight),
   guarded by `test_no_direct_xp_role_mutations.py`.
2. **Best-in-class breadth (rubric A/E)** *(owner-paced, deepening)* — no-XP channels · no-XP roles for
   *gain* · per-channel/role XP multipliers · voice XP · admin-tunable level curve · mass-reset ·
   wire the `rank_embed_style` card-style choice.
3. **Live walkthrough** *(owner / live-bot)* — `/verify-bot` boot + scripted click-through (`!xpmenu`
   card → chat to level up → see announcement + role reward → admin give/reset → setup reward step),
   with screenshots; include confirming the role-reward grant now lands on the audit channel.
4. **Owner sign-off** — maintainer uses it and confirms "it does its job the most convenient way."

## Evidence
- **Tests:** `tests/unit/services/test_xp_service.py` · `…/test_xp_helpers_rank.py` ·
  `tests/unit/utils/test_rank_render.py` · `tests/unit/views/xp/test_xp_hub_panel.py` ·
  `tests/unit/cogs/test_xp_listener_roles.py` · `tests/unit/invariants/test_inv_g_xp_service.py` ·
  `tests/unit/invariants/test_no_direct_xp_role_mutations.py`
- **Walkthrough:** pending (punch-list #3)
- **Owner sign-off:** pending (punch-list #4)

## Verdict
XP is **functionally solid and now fully audited** — message XP, a quintic curve, an H3 rank card,
level-up role rewards with a stacking toggle, admin give/reset, and a persistent hub. This assessment
**closed a real audit gap at the root (BUG-0029)**: level-up role grants now go through the audited
`role_automation` seam. It is **not yet `✔ certified`**: the remaining gaps are **best-in-class breadth**
(no-XP channels, XP multipliers, voice XP, tunable curve — #2) plus the owner walkthrough/sign-off
(#3/#4). No remaining safety/audit/dead-end issues.

## 29 December · [Cloud audit #2878](https://github.com/menno420/superbot/pull/2878)

9ecbfba4. Fault injection reproduced an XP increment left behind by a failed level write. Overlapping messages passed the same cooldown. Standalone awards now transact the increment and level together. Existing callers retain their transaction. The member turn covers chat eligibility through award. Standalone score tallies remain best effort after commit. Confirm two messages inside a positive cooldown yield one grant, and one threshold crossing gives one announcement and the intended role. Check rank sharing from both accounts.

Source and fixture evidence only. See the [session](../../../../.sessions/2026-12-29-qa29-cloud-audit.md) for review and the held candidate for exact CI. Live verification and owner assessment remain open.

## 30 December · Cloud regression checks

[Candidate evidence](../../../../.sessions/2026-12-30-qa30-probes.md) · No live acceptance or status change. Recheck queued rewards after departure, a fresh join and an unchanged membership with refreshed cache. Confirm active timers and the lower tier on failure. No demotion policy change.

## 30 December · QA33 supervised results

On c490e6b6 the self-rank card showed the previous level before the same
message announced the next level. A repeat showed the correct result.
#2926 covers both listener orders, filtered messages, cancellation, timeout
and a blocked announcement. The card waits for the award decision only.

On b45144f1 the first post-restart self rank and the immediate cooldown
repeat showed identical XP, level, message count and coins on both clients.
The first card included two more awarded messages than the pre-release card.
The cards alone cannot attribute individual awards. No threshold was forced.
A live level-up on the same command still needs a natural crossing.

## 31 December · QA35 supervised results

[Discord check on worker d5f16a87](https://github.com/menno420/superbot/issues/2838#issuecomment-8257483930)

A player checked rank, sent ordinary chat and checked rank immediately.
XP and Messages stayed unchanged within the observed cooldown. This did
not test its exact boundary, an opted-out account or a level increase.
Public self-rank included coin statistics.

### QA35 game XP

One character gained 21 game XP after mining. The total agrees with
fishing (+5), creature catching (+4), the two quizzes (+4 and +5) and
the farm (+3). The [game observations](https://github.com/menno420/superbot/issues/2838#issuecomment-8257949722)
support this total only. Individual awards and the other player's XP
were not independently measured.
