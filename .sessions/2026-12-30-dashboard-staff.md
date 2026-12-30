# 2026-12-30 — Bind dashboard staff approval to reviewed permissions

> **Status:** `complete`

## Change and verification

The dashboard used to send only the role ID after a warning. A role could keep its ID while its name or permissions changed. Starting at #2890, the shared publisher checks immutable approvals again after role creation. This follow-up sends the exact ID, name, permission bits and warning seen by the editor. The worker compares them to the live role and forwards only the publisher's snapshot. IDs and permission bits cross JSON as strings. Independent review caught grouped confirmation re-adding a removed selection. Ask one role at a time and prune pending draft questions as well as approved roles. Removing a role or refreshing changed state clears its approval. A bare ID from an old tab requires a reload.

The first parent includes #2890 at f8f8479b. No edits to that branch. The connector claim covered only dashboard JavaScript, the control API and their tests. Checked visible PRs, indexed claims and sibling branches. Unpublished work remains outside this view. No migration, post-publication policy change, live permissions, UI or release action.

Added control API tests for create and edit, stale names, permission changes with an unchanged strongest warning, duplicate and legacy approval, and same-name replacements. Dashboard bridge and Node tests cover large IDs, permission precision, removal and refreshed state. Check the latest CI and independent review before integration. No local execution or live verification by this session.

## Context delta

- **Previous session review:** The role acceptance candidate already supplies the shared confirmation value type. The dashboard still used IDs alone.
- **Needed but not pointed to:** The form bridge forwards parsed approval JSON unchanged.
- **Pointed to but didn't need:** No deployment operations for this branch.
- **Discovered by hand:** The editor receives refreshed server state even with many rejected saves.
- **Decisions made alone:** Reject old tabs with reload guidance. Only current reviewed roles reach the publisher.
- **Flagged for maintainer:** Test a stale tab and a fresh review after an authorized deployment. This does not guard subsequent permission edits on an already published role.
- **🛠 Friction → guard:** Exercise a changed bit that leaves the strongest warning unchanged.
- **Grooming and new idea:** Extend the duplicate-tab journey to role power drift. A future review view could show which extra permission changed.
- **📊 Model:** gpt-6

## 📤 Run report

- **Did:** Bound dashboard role consent to current role details · **Outcome:** partial
- **Shipped:** Draft for coordinator review only
- **Run type:** manual
- **⚑ Owner decisions needed:** none
- **⚑ Owner manual steps:** none
- **⚑ Self-initiated:** none
- **↪ Next:** Coordinator to verify independent review, CI, authorized release and supervised dashboard acceptance.
