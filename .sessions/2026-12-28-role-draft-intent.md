# 2026-12-28 — Keep role edits on the current draft

> **Status:** `ready`
> **Run type:** owner-directed

## 2026-12-28 | role | guided regression

- Live on ee23f79a. See the [role certificate](../docs/planning/feature-completion/units/role.md)
  for owner results, refusals and cleanup. Two clients had the same owner. No delegated sign-off.
- The model could answer without invoking the menu tool even for a supported edit.
  For narrowly scoped edits on a live draft, require the existing tool where enabled in Auto.
  Resolve only the asking author's current draft and ignore model-supplied role names on that path.
  Preserve authorization, cooldowns and confirmation. No changes to providers or deployment policy.
- 587 offline AI runtime tests passed. Mypy passed on 1,170 files. These are snapshot checks,
  with the changed files current. Next operator should retry both edits in an isolated guild.
  Revert this change to restore automatic selection for these edits.

## 2026-12-28 | role | guided reaction regression

On ee23f79a the owner made a custom coloured role, declined XP automation and
matched the role in the dashboard. The Custom form created the role on Submit.
Reviewed the Apps submenu and all four Add routes. See the role certificate.
The stale mode could not be reached even with Manage Roles. Provide an explicit
reset via the existing service and stop offering roles the bot cannot assign.
36 focused tests passed plus mypy on 1,170 files. A test initially called the
class function as a bound Discord button and was corrected. No automatic deletion
of messages, roles or other users' reactions. After release the controller should
clear only the test mode using the recorded private identifier. #2805 deployed
on 84098b14. No role sign-off.

## Context delta

- **Needed but missing:** an end-to-end assertion for choosing the tool.
- **Pointed to but didn't need:** provider migration.
- **Discovered by hand:** model declined supported changes.
- **Decisions made alone:** restrict forced removals to named draft choices.
- **Flagged for maintainer:** managed roles in reaction picker.
- **Improvement:** separate offer delivery from handler tests.

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session | 1 |
| CI-red rounds | 0 at submission |
| Repo-rule trips | 0 |
| New ideas contributed | 0 |
| Ideas groomed | 0 |
