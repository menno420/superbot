# 2026-12-25 — Community experience and discovery

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** GPT-6 · Codex
- **📍 Venue:** Windows, Chrome and GitHub

## Shipped and verified

#2660 records the [directive](../docs/operations/member-experience.md#community-experience-directive), [cases D1–D5](../docs/planning/test-round-plan-2026-12-24.md#community-discovery-round) and a route from NEXT-TASKS. Main 43f714ee, active worker 053efaac. No runtime edits. The only open PR at entry concerned new-member onboarding. No active claim in the default branch search.

On the existing private acceptance server the member found two saved catches by keyword and returned to the results. Full English and Dutch questions both missed. No changes to preferences, grants, shared servers or game state requested. No paid calls.

Windows Python 3.10, partial acceptance copy. Restored the missing help grouping simulator and refreshed task_finder to main (blob 211ab2f7). Final focused run across 19 modules had 259 passes, one skipped real Postgres setup check and two expected failures in the fishing and creature Help actionability contract. Trace the specific Games hook before retiring either expectation. The successful live Fishing route started from search. It does not settle the Games hook.

## Context delta

- **Needed but not pointed to:** search and AI use different routes. Compare both against the same task.
- **Pointed to but didn't need:** broader feature expansion and public launch work.
- **Discovered by hand:** Customize controls pins and hiding while layout sits elsewhere.
- **Decisions made alone:** used saved catch history for a reversible bilingual comparison. No default chosen.
- **Flagged for maintainer:** partial checkout, no mobile device, no live AI evaluation or active server assessment. No claim of global acceptance.

## Continuation prompt

```text
Orient briefly in Fleet Manager, then verify SuperBot main, Railway worker, open PRs and claims. Read docs/NEXT-TASKS.md, the community directive in docs/operations/member-experience.md and D1–D5 in docs/planning/test-round-plan-2026-12-24.md. Use SuperBot Acceptance 2026-12-25 #general only, MennoTest420 in Chrome and Menno420 on Desktop. Keep the two catches. Spend half the day testing and half implementing small verified fixes. Start with the two catch-history misses and permission-filtered recovery. Compare deterministic search with AI tool routing separately. Give the delegated moderator and returning owner journeys equal attention. Carry forward privacy and recovery cases. Use the existing registry and acceptance evidence. Verify deployed fixes from Discord and restore temporary grants. No active-server changes or new automation defaults are implied.
```

## 📤 Run report

- **Did:** documented direction and tested discovery · **Outcome:** two reproducible misses, keyword workflow passed
- **Shipped:** #2660 documentation
- **Run type:** manual
- **⚑ Owner decisions needed:** none for QA
- **⚑ Owner manual steps:** none
- **⚑ Self-initiated:** matched language comparison
- **↪ Next:** shared discovery improvements and permission tests

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged before this record | 0 |
| New ideas contributed | 1 |
| Ideas groomed | 1 |
