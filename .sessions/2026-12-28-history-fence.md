# 2026-12-28 — Dashboard History and competing saves

> **Status:** `complete`
> **Run type:** owner-directed
> **📊 Model:** GPT-6 · runtime bug fix
> **📍 Venue:** native Windows focused tests, independent snapshot at 0e395c2a, GitHub connector, Actions PostgreSQL and Railway readback.

## ⟲ Previous-session review

The [repair review](2026-12-27-history-review.md) identified the gap between looking and writing. At 41a2d2a4, a second administrator saved 90 after Undo read 80. The old code raised no conflict for either a restore or a clear. No loss on a live server was established.

## Changes and evidence

- #2761 uses the existing writers. Stored before and after values, authority and the linked History insert are checked in the owner's transaction. Routing uses one transaction lock per guild for aliases. Keep events and cache invalidation after commit.
- Fresh review is tied to server, actor, entry, value and latest known matching edit. The dashboard explains a conflict even when newer entries moved the row. The live Filters shortcut no longer posts page-local old values. An unavailable readback no longer claims activation.
- Independent review caught the feature alias event, cached retries and legacy numeric spellings. Covered in PostgreSQL, including migration fixtures 139 and 140. 77 tests passed in job 161419625637. 435 focused Windows tests passed after the final confirmation refinement, including dashboard forms, Discord panels, authorization and 300 randomized filter configurations. Strict architecture had no new errors. Final checks and release evidence belong on the PR.
- No migration. Only the affected AI History example changed in demo data. 21 audit and preview tests passed after fixing a generic helper name collision and the example. Signed-in server picker fit at 390 px and a non-admin direct link returned to the picker without server data before deployment. Uncoached Undo, staff log delivery, two live editors and revocation still need supervised acceptance. Image moderation untouched.

## Context delta

Use a real writer between read and write, not just two values on successive previews. Verify linked row counts, failed History insertion and denied execution. A successful response is separate from runtime activation. Ordinary History recording remains best effort. A mixed filter request still has two independent writes.

## 📤 Run report

- **Did** — BUG-0043, rollback and stale confirmations. See [configuration trace](../dashboard/README.md#the-history-page).
- **⚑ Self-initiated** — route unsafe inline Undo through History. Show Channels for AI place changes until GPT Cloud can guard that writer.
- **⚑ Owner decisions needed** — preview roles and channels before implementation per Q-0289. Reply pack order still open.
- **↪ Next** — GPT Local verifies the deployed revision and supervised QA. Coordinate #2762 and #2763 before the next worker replacement. Claude owns named list storage. Cloud retains migration 141.

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session | Pending final checks |
| CI-red rounds | Intentional session gate and pre-fix reproductions |
| Repo-rule trips | 0 new architecture violations |
| New ideas contributed | 0 |
| Ideas groomed | 0 |
