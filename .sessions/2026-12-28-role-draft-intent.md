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
