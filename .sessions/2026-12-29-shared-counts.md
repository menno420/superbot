# 29 December — Keep shared role counts current

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** Counts reflect role holders across the guild. A different menu can change them.
- **Pointed to but didn't need:** No migration or new permission.
- **Discovered by hand:** The coordinator observed a dropdown swap leave a button post at 0/2 while its roster showed 1/1.
- **Decisions made alone:** Batch changed role IDs per guild, query only matching posted counters and edit them sequentially. Include changes from menus with counts off.
- **Flagged for maintainer:** Direct grants outside menu interactions remain outside this refresh trigger.
- **Improvement:** Exercise changes during a batch, unavailable channels and a partial post.

## 📤 Run report

- **Did:** Refresh affected counters through the same post validation and rendering code. **Outcome:** 69 focused counter and view tests passed with local dependencies after overlaying the current card renderer. Runtime Ruff and formatting passed. The query used a mocked pool.
- **Shipped:** Branch only at submission. No database or live changes.
- **Run type:** manual
- **⚑ Owner decisions needed:** none
- **⚑ Owner manual steps:** none
- **⚑ Self-initiated:** none
- **↪ Next:** Coordinator to review and verify both posts after a member swaps roles. Check the original roster too.

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session | 0 at submission |
| CI-red rounds | 0 at submission |
| Repo-rule trips | 0 |
| New ideas contributed | 0 |
| Ideas groomed | 0 |
