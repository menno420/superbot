# 2026-12-30 — Stop menu changes and recovery across a rejoin

> **Status:** `complete`

## Change and verification

Held follow-up on #2892 at a713c4ae. Keep the final stored menu and message identity check after fetching the member. Compare the REST membership with the current gateway entry before Discord writes, compensation and timer retirement. A cache miss at the start can still use the verified REST member. Stop on a changed join time, a subsequent disappearance or an unknown member during reconciliation. Never use a later membership's roles to calculate rollback.

Synthetic regressions cover both controls, cache replacement, a partial cache, an interrupted exclusive swap, changed membership during rollback and retirement after a late rejoin. No live operations. Run the tests on the integrated revision. This cannot recall a Discord write already in progress or establish the identity of a rejoin unseen by REST and the gateway.

## Context delta

- **Previous session review:** #2898 checked the queued interaction against the first fetch.
- **Needed but not pointed to:** A menu read can outlive that membership.
- **Pointed to but didn't need:** No change to stored grant ownership.
- **Discovered by hand:** Rollback derives the old delta from a second fetch after an uncertain response.
- **Decisions made alone:** Preserve the original REST roles when the cache only refreshes the same membership.
- **Flagged for maintainer:** Raw reaction events may lack historical membership evidence.
- **🛠 Friction → guard:** Inject a rejoin after an undo and before the next write.
- **Grooming and new idea:** None.
- **📊 Model:** gpt-6

## 📤 Run report

- **Did:** Checked role menu membership through compensation · **Outcome:** partial
- **Shipped:** Draft for coordinator review only
- **Run type:** manual
- **⚑ Owner decisions needed:** none
- **⚑ Owner manual steps:** none
- **⚑ Self-initiated:** none
- **↪ Next:** Independent review and exact combined verification before any approved release.

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session | 0 |
| CI-red rounds | 0 |
| Repo-rule trips | 0 |
| New ideas contributed | 0 |
| Ideas groomed | 0 |
