# 2026-12-29 — Private threshold receipts

> **Status:** `complete`
> **Run type:** manual

## Arc and checks

The coordinator saw a paused XP rule save with its private picker still open.
On #2850 c5b9144e the XP and time forms defer after writing and refresh the
parent. Removal leaves the private selection live. Reuse the edit receipt,
acknowledge before writing, check current panel and admin authority and keep
the existing field-specific automation and invalidation calls. An error keeps
the picker for recovery. A successful edit closes it and shows the saved rule.

Connector only. Coordinated branch on #2850. No laptop or live access.
CI covers both threshold types, removal, navigation, owner, revocation and
failed writes. In supervised Discord QA, save a paused XP rule, add a time
rule on the same role and remove each separately. Confirm private receipts,
expiry, remaining rule and Back navigation.

## Context delta

- **Needed but not pointed to:** current view ownership on the shared message.
- **Pointed to but didn't need:** no schema changes.
- **Discovered by hand:** both editors share role automation and cache invalidation.
- **Decisions made alone:** match role edits with 15-second private receipts.
- **Flagged for maintainer:** supervised acceptance remains with the coordinator.
- **🛠 Friction → guard:** test the private source edit and shared refresh separately.
- **📊 Model:** gpt-6

## 📤 Run report

- **Did:** repaired threshold receipts · **Outcome:** coordinated candidate
- **Shipped:** draft on `codex/role-threshold-receipts-29`
- **Run type:** manual
- **⚑ Owner decisions needed:** none
- **⚑ Owner manual steps:** none
- **⚑ Self-initiated:** none
- **↪ Next:** coordinator checks integrated CI and supervised QA.

## Coordinator review

The live owner view ranked unavailable IDs ahead of both existing roles
and suggested archiving roles that were already gone. Rank current roles
first and report the excluded count without changing pickup history.
Regression tests cover retired leaders, empty state and current choices.
Combined local run with the threshold and role changes passed 328 cases
and skipped one database-only case. Release and owner review are separate.

## Follow-up after #2854

On c0ffc683 the XP editor rejected a typo and did not enable the reward.
The private selector stayed on the chosen role. Selecting it again did
not reopen the form. A new selector accepted Dutch “nee” as paused and
both save and removal replaced the picker with private receipts. Confirmed
zero XP rules afterward.

Give the original private XP or time picker a retry button with the same
role and entered fields. A new modal runs the same permission, lifetime
and write checks. No change to grants, rules or defaults. Local role
overlay 357 passed and one database case skipped. Coordinator owns
combined checks, release and live retry.
