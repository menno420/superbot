# 2026-12-30 — XP automation after creating a role

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** A role created from a preset and a role created in the custom form use the same follow-up.
- **Pointed to but didn't need:** No Discord changes, deployment or new database schema.
- **Discovered by hand:** The post-creation form enabled XP for any unrecognized answer. It kept the original name through a rename and showed raw save errors.
- **Decisions made alone:** Share the XP editor's accepted answers and blank default. Reject unknown input. Check panel ownership, current administrator permission and the original role ID after deferring. Do not recover a missing role by name.
- **Flagged for maintainer:** Verify the saved entry in XP Roles after a live rename and check the paused state from Dutch input. A guild cache miss can defer setup to the XP Roles panel.
- **🛠 Friction → guard:** Added regressions for a renamed role, missing IDs, same-name replacement, invalid answers, lost access, failed deferral, conflicting writes and failed receipts. No local execution. Check integrated CI.

## 📤 Run report

- **Did:** Prepared changes for coordinator review · **Outcome:** partial
- **Shipped:** No direct release. Component branch for the supervised follow-up.
- **Run type:** `manual`
- **⚑ Owner decisions needed:** none
- **⚑ Owner manual steps:** none
- **⚑ Self-initiated:** none
- **↪ Next:** Independent review, integrated checks and supervised acceptance.

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session | 0 |
| CI-red rounds | 0 |
| Repo-rule trips | 0 |
| New ideas contributed | 0 |
| Ideas groomed | 0 |
