# 2026-12-21 — re-test B1: a new server owner can manage roles

> **Status:** `complete`
> **Run type:** owner-directed fix (continuation)

- **📊 Model:** opus-5 · high · runtime bugfix
- **📍 Venue:** cloud-container
- **🔗 Session:** [session_01QRypXVZLProfiQaEN9LmEQ](https://claude.ai/code/session_01QRypXVZLProfiQaEN9LmEQ) · "SuperBot Retest 2026-12-21 findings fixes"

## Order

Fix the role findings from ChatGPT's 2026-12-21 re-test in the new server "SuperBot Test
2026-12-21" (14 of 15 re-checks passed, logging Partly). Owner: *"it will be very easy and
intuitive to create and manage roles"*. Roles first, then settings/logging.

## What was found (traced in code at d9cede7)

- **Owner can't edit or delete roles (report #1).** `ManagementPanel._editable_roles` passes the
  clicker as `actor` to `role_feasibility.manageable_roles`, which drops every role at or above
  the actor's top role. A fresh owner holds no role, so their top role is @everyone and every
  role was filtered out. Discord exempts the server owner from that rule; the bot did not. The
  lifecycle service itself checks only the bot's hierarchy, so the picker was the only blocker.
  "6 of 8 manageable" in Server Management was correct: it counts the bot's view (8 = 6 + @everyone
  + SuperBot's own role).
- **Temp expiry removed a re-picked role (report #6, tester's inference confirmed).** The sweep
  runs every 5 minutes and removes the role whenever an expired `role_grants` row still exists. A
  self-pick after the nominal deadline but before the sweep was taken away by it.
- **Diagnostics contradiction (report #7).** "Time Thresholds" counted every `role_thresholds`
  row, XP-only rows included, while the automation dropped every `xp_auto_assign` row. A real bug
  sat underneath: a role that is both an XP and a time reward (the recommended "Regular at level
  10 or 30 days") had its day rule shown in Time Roles but **never applied**.
- **Self-assign menus buried (report #8)** three screens under Reaction Roles. `!rolemenu` was a
  hidden alias for the hub.
- **Temp roles had no grant button**; `!temprole` said "above my highest role" for any refusal,
  including the managed role the tester actually picked.
- Small: the delete confirmation kept Confirm/Cancel after success; the reaction-role picker
  offered the command message itself; `!help assignroles` failed because the command was hidden.

## What was done

- `utils/role_feasibility.py`: the guild owner is exempt from the actor check (never from the
  bot's). New `remedy_for(code)` gives each blocking reason a next step ("Move SuperBot's role
  above it in Server Settings → Roles", …).
- Empty Edit/Delete pickers now say how many roles were hidden, why, and what to do.
- `!temprole` refusals give the real reason and the fix step; the role-menu "can't manage" note
  names the fix.
- Delete confirmation is replaced by its result (no spent buttons).
- `role_grants_service.supersede_grants`: a role-menu or reaction-role add/remove drops any temp
  grant for that role, so the sweep can't undo a deliberate pick.
- `role_automation.time_thresholds_from_rows`: one helper for "which rows are time tiers"
  (replaces three copies). XP+time rows are granted by days but never stripped on time grounds
  (`also_xp_reward`), so the "lost testrole on restart" regression stays fixed. Diagnostics count
  the same rows the automation uses ("Time roles" / "XP roles").
- Role Hub (moved to `views/roles/hub_panel.py`, re-exported from `cogs/role_cog.py`, which had
  crossed the 800-LOC gate): new **🧾 Self-Roles** (opens the menu builder list) and **⏳ Temp
  Roles** (member + role + duration pickers → the same audited grant). The hub text names every
  role kind and where the new-member role lives.
- `!rolemenu` (alias `!selfroles`) opens the self-role menu builder, Manage Roles required.
  `!assignroles` is no longer hidden.
- Reaction-role "Pick recent" skips members' command messages.

## Decisions

- Owner exemption mirrors Discord exactly: owner bypasses actor hierarchy only. Administrators
  without a higher role are still filtered, as Discord does.
- A self-pick supersedes a temp grant in both directions (re-added or removed). Staff can
  re-grant with `!temprole` or ⏳ Temp Roles.
- The "Target message id specified is invalid" context-menu error (report, message action) was
  not changed: the tester saw Discord's visible message ID change, i.e. the client acted on a
  not-yet-acknowledged message. Retrying the settled message worked. Cause is client-side,
  INFERRED.

## Verification

- `tests/unit/utils/test_role_feasibility.py`: 5 new tests; 3 failed on d9cede7 (owner exemption,
  owner gets every role below the bot, `remedy_for`) and pass now.
- New `tests/unit/services/test_retest_b1_roles.py` (12 tests): supersede on add and remove,
  supersede never raises, time-tier helper, XP+time granted by days, XP-earned role not stripped,
  plain time role still removed, empty-picker explanation, command messages skipped, hub entries.
- Updated `test_role_management_panel.py`: the delete result replaces the confirmation.
- `python3.10 scripts/check_quality.py --full` exit 0 (14222 passed, 49 skipped, 2 xfailed;
  mypy clean); `check_architecture.py --mode strict` exit 0; `botsite` site data re-exported for
  the `rolemenu` change.
- Pre-existing, not from this branch: `tests/unit/cogs/test_cleanup_history.py` fails 12 tests
  when run serially after `test_export_dashboard_data.py` + `tests/unit/invariants` (same on
  main); passes alone and under xdist (CI).

## Review

- **Codex round 1** (on 197287d): clean, `has_any_findings: false`. One round this PR.
- To keep the flip from triggering a second automatic round, `do-not-automerge` was applied
  before this flip and the PR is merged by hand on green.

## Re-check in "SuperBot Test 2026-12-21"

1. With no role assigned to the owner: `!roles` → **🗂️ Manage** → **✏️ Edit Role** lists Ocean,
   Forest, Sunset, Spare, Regular and Staff. **🗑️ Delete Role** lists the same.
2. `!roles` shows **🧾 Self-Roles** and **⏳ Temp Roles**. Self-Roles → ➕ New Menu builds a
   dropdown. Temp Roles → pick yourself, Sunset, 30 minutes → ✅ Give role.
3. `!rolemenu` opens the role-menu list directly.
4. `!temprole Menno420 1m SuperBot` explains it's an integration role and what to do instead.
5. Give Sunset for 2 minutes, wait past the deadline, then pick Regular and Sunset in the one-pick
   menu: Sunset stays after the next sweep (≤ 5 min).
6. `!roles` → 🔧 Diagnostics: "Time roles" counts only roles with a day rule.

## Close

Flipped `complete` after the Codex verdict on 197287d; merge and Railway deploy recorded in the
fleet-manager thread.
