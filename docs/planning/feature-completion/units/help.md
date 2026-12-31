# Help — completion certificate

> **Status:** `living-ledger` — per-unit completion certificate; updated as the unit is assessed /
> certified. Source + merged PRs win. System: [`../README.md`](../README.md).

> **Unit:** `help` · **Type:** server-fn · **Family:** platform
> **State:** ◐ assessed · **Assessed:** 2026-06-29 · **Certified:** —
> Source: `disbot/cogs/help_cog.py` (`!help`/`/help` + category index) · `disbot/cogs/help/`
> (route · panels · schemas) · `disbot/services/help_catalogue.py` (HLP-2 inventory + drift checks) ·
> `disbot/services/help_projection.py` (the one reason-coded access seam, 5 render paths) ·
> `disbot/services/help_overlay.py` + `help_overlay_mutation.py` (HLP-3 guild overlay, audited write
> seam, migrations 064/067) · `disbot/views/help/editor.py` + `home_builder.py` (the editor UI) · folio

> Assessed during the completion-first arc (Q-0209). Help is the **discoverable, governance-aware help**
> surface: all five render paths (Home category index, typed hub/subsystem routes, typed command embed,
> dropdown, dedicated `build_help_menu_view` panels) compose **one** `HelpProjection` (reason-coded
> states; only display/governance-hidden states hide — lock states stay advertised), and a per-guild
> **overlay** (hide/rename/re-describe + Home message) writes through the **single audited**
> `help_overlay_mutation` seam (administrator re-checked at callback **and** in the mutation, stable-key
> validation, cache invalidation, audit). Presentation-only (Q-0055: never affects execution). Strong
> test suite (~2,200 lines, zero registry-drift pinned). The honest gaps are convenience deepening
> (full-text search across subsystems; subcommand-level help) and the live walkthrough.

## 30 December · Held candidate [#2882](https://github.com/menno420/superbot/pull/2882)

[Cloud evidence](../../../../.sessions/2026-12-30-qa30-recovery.md) for #2875. Live assessment remains open.

The Fishing and Creature panels were already playable. The two expected failures hid missing construction fixtures. Tests now exercise Cast and Catch through the real Help builders. Try both as an ordinary player in a restricted channel, then test Back, private delivery and the existing bilingual role searches.

## 29 December · Held [#2879](https://github.com/menno420/superbot/pull/2879) in review for #2875

Source, automated fixtures and independent peer review on the [combined code](https://github.com/menno420/superbot/commit/20d343de8af288a56e94d1106129b69275113e69). See [handoff](../../../../.sessions/2026-12-29-qa29-deep.md) for evidence boundaries. No new live verdict.

English and Dutch requests for inventory, coins, jobs, games and personal roles returned no result in the real search index. Finder now recognizes bounded personal intents without bypassing its permission filter. Regression checks retain the staff setup meaning of bare “zelf rollen kiezen” and distinguish “Welke rollen mag ik zelf kiezen?”. Mixed requests may still need splitting.

- [ ] Compare the ordinary and delegated clients through Help and compact Finder. Try the two role phrases, “Hoeveel munten heb ik?” and “Mijn gegevens verwijderen”. Confirm the latter opens preferences without deleting data. Check Back, denial and the second viewer.

## Rubric (server function)

### A. Functional completeness
- [x] **Core promise delivered** — discoverable, governance-aware help for every subsystem (~40 cogs
      expose `build_help_menu_view`) + a guild overlay to hide/rename/re-describe; five render paths on
      one projection.
- [x] **Every best-in-class sub-option** — category index + typed routes (hub/subsystem/command) + guild
      overlay + Home customization; search/subcommand help are the deepening gaps → punch #1/#2.
- [x] **Failure modes honest** — overlay DB fault → registry defaults (logged); orphaned overlay rows
      preserved + reported; unknown tier → user-floor fallback.
- [x] **Idempotent** — all-None overlay row deleted (= default, byte-identical); absent row = default.

### B. Reachability & UI
- [x] **The help menu IS the panel** — `!help`/`/help` + the mother-hub category dropdown; every cog's
      `build_help_menu_view` hook routes to its panel.
- [x] **Reachable every natural way** — `!help` + typed routes + Settings "Help appearance" + staff-hub
      "✏️ Help editor" (Q-0032: no new command names).
- [N/A] **Integrated into Setup** — Help is always-on discovery; the overlay editor is the config surface.
- [x] **Return navigation** — "↩ Back to Help" on non-subsystem panels (re-resolves governance); editor
      picker→entity→modal flow.
- [x] **In-place, not spammy** — slash ephemeral; editor ephemeral; "👁 Help Preview" beside the editor.

### C. Convenience
- [x] **Categories + typed jump** — mother-hub category index + `!help <hub|subsystem|command>` resolve
      to one destination (route dedup).
- [ ] **Search across subsystems** — ⚠️ partial. **Find something** (`views/finder.py`,
      `services/task_finder.py`) searches registered features, setting groups and curated tasks in
      English and Dutch, filtered by access. It is not a search of every command name and
      description. → punch #1.
- [x] **Clear feedback** — editor shows override counts + orphan report + Q-0058 custom+default+key
      display; Home builder requires a preview before save (preview-is-exact).

### D. Authority & safety
- [x] **Authority re-checked at callback** — `_EditorViewBase.interaction_check` re-checks administrator
      at every callback **and** the mutation re-validates (`_check_admin`).
- [x] **All overlay writes through the audited seam** — `help_overlay_mutation` (`set_overlay_fields` /
      `set_home_message` / `reset_guild_overlay`) is the sole writer; emits `audit.action_recorded`;
      cache invalidated; views never touch the DB.
- [N/A] **Provisioning pipeline** — no resource creation.
- [x] **Reuses governance** — projection re-solves visibility per invocation; the overlay is
      presentation-only (Q-0055: admission paths never read it).

### E. Configuration
- [x] **Overlay via the audited seam** — per-guild hide/rename/re-describe + Home title/body/color
      (migrations 064/067), partial-edit UNSET/None merge semantics, bounds enforced.
- [x] **config-input widgets** — `HelpEditorHomeView` → `EntityPickerView` (paginated, Q-0058) →
      `HelpEntityEditorView`; `HomeMessageBuilderView` (draft→preview→save).
- [x] **Discovery** — SubsystemSchema "Help appearance" domain (capability `help.settings.configure`);
      Settings + staff-hub entry points.

### F. Wiring & discoverability
- [x] **Registry** — key `help`, capabilities `help.menu.view` + `help.settings.configure`, entry `help`,
      ui_priority 1, `supports_dm: True`.
- [x] **Discoverable in Help** — it IS Help; the customization catalogue picks up the help hooks.

### G. Tests & evidence (required for ✔)
- [x] **Behavior tests** — `test_help_catalogue.py` (identity + **zero drift** pinned),
      `test_help_projection.py` (state vocabulary, 5 paths, governance-as-hider, lock-advertised),
      `test_help_render_paths.py` (5 paths + overlay hide/rename byte-identical-absent).
- [x] **Authority tests** — `test_help_editor.py` (non-admin denied at callback; admin passes);
      `test_help_overlay_mutation.py` (actor required, non-admin rejected, bounds, validation).
- [x] **Mutation-seam tests** — `test_help_overlay_mutation.py` (writes/cache/audit) +
      `test_help_overlay.py` (cache, fault tolerance, orphan preservation).
- [ ] **Live walkthrough recorded** — pending → punch #3.
- [ ] **Owner ✔** — pending → punch #4.

## Punch-list (clear these to certify)
1. **Search every command** *(owner, deepening)* — Find something already covers features, settings
   and curated tasks; individual command names and descriptions are not indexed.
2. **Subcommand-level help** *(owner, deepening)* — expose per-command groups/subcommands (today:
   top-level commands per subsystem).
3. **Live walkthrough** *(owner / live-bot)* — `!help` across tiers → category → subsystem → back →
   typed routes; editor hide/rename → preview → user re-runs `!help`, confirms the live change; orphan
   survival + cache invalidation, with screenshots.
4. **Owner sign-off** — maintainer confirms "it does its job the most convenient way."

## Evidence
- **Tests:** `tests/unit/services/test_help_catalogue.py` · `…/test_help_projection.py` ·
  `…/test_help_overlay.py` · `…/test_help_overlay_mutation.py` · `tests/unit/views/test_help_editor.py` ·
  `tests/unit/cogs/test_help_render_paths.py` · `tests/unit/help/*` (~2,200 lines total)
- **Walkthrough:** pending (punch #3) · **Owner sign-off:** pending (punch #4)

## Verdict
Help is one of the **most mature** server-fns assessed — five render paths on a single reason-coded
governance-aware projection, a per-guild overlay through a single audited mutation seam (admin
re-checked + cache + audit, presentation-only), an editor UI + Home customization, zero registry-drift
pinned, and ~2,200 lines of tests. It is **not yet `✔ certified`** only because of convenience deepening
(**command-level search** #1, **subcommand help** #2) and the **live walkthrough/sign-off** (#3/#4). No safety/audit/
dead-end issues found.

## 29 December · [Cloud audit #2878](https://github.com/menno420/superbot/pull/2878)

9ecbfba4 and a50ace3b. Curated lookup missed “Laat leden zelf hun rollen kiezen” and “Hoe maak ik een rollenmenu?”. Check both and “Let members choose games” with delegated Manage Roles, then without it. Compound quiz requests must remain distinct. Shared Treasury and Inventory use the private menu policy, including Finder and Back. Try an expired button and both clients. Recheck private slash Help under channel denial.

Source and fixture evidence only. See the [session](../../../../.sessions/2026-12-29-qa29-cloud-audit.md) for review and the held candidate for exact CI. Live verification and owner assessment remain open.

## 30 December · Cloud regression checks

[Candidate evidence](../../../../.sessions/2026-12-30-qa30-probes.md) · No live acceptance or status change. Try Dutch personal role selection plus balance, balance plus fishing, and manual grants plus channel creation. Compare delegated and restricted accounts. Each action needs its own gate. Check Back and expired results.

## 30 December · Guided Help on 9b842ae9

Both Dutch self-selection and roles plus balance had returned no result on
0ada5dc2. Both now offered role discovery privately. Four correct links
appeared, including the voice-channel message. Balance plus fishing gave
two actions. Adding role selection yielded three. Balance opened the private
wallet via the economy panel. The second account saw no wallet or queries.

For the ordinary member, game choice plus quiz offered only the quiz.
Role assignment plus channel creation and temporary grant plus announcement
offered no privileged actions. Search again worked. The owner saw both
temporary grants and announcements through a locked launcher. The member
was privately refused. Posts explained the disabled clock. Back led to
the results and the role hub exposed Temp Roles. Verify an administrator
who is not the platform owner separately.

## 30 December · QA31 compound search

On 6fd874f5 an ordinary member asked Help for “Ik wil mijn saldo zien en mijn
inventaris bekijken”. The owner saw the public Nothing found reply. Verify
#2910 gives two relevant choices, then check private navigation, Search again,
guide discovery and restricted destinations after deployment.
