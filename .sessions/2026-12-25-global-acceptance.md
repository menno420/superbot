# 2026-12-25 — Global acceptance on a clean server

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** GPT-6 · Codex
- **📍 Venue:** Windows, Discord Desktop and Chrome

[Live cases and remaining work](../docs/audits/acceptance-2026-12-25.md) · [Coverage matrix](../docs/audits/acceptance-2026-12-25.csv)

## Shipped and verified

- #2657 on 1addab2f. Historical leaderboards borrowed an active event timestamp. Use the oldest displayed fact and label unknown time when incomplete. Four new tests failed first. CI passed. Railway 470a4493. Confirmed Lych63 and empty Moonvasion in Discord.
- #2658 on 053efaac. After a deferred component update on an ordinary bot post, edit the original via the interaction instead of assuming a followup webhook. One new routing test failed first. CI passed. Railway 401ece53 healthy. Same public cast updated after retry and the private catch count advanced once. No original exception was captured, so the precise production cause remains an inference.
- Fresh install with no additional permissions. Setup delegation was removed and channel overrides restored. New server retained for recovery testing. No edits to earlier guilds. #2644 was separate and still open during orientation.

## Context delta

- **Needed but not pointed to:** bot1 registers !force outside extension loading. Count context actions separately. Include qualified aliases and the persistent manifest alongside the catalogue.
- **Pointed to but didn't need:** historical successor plans. The live worker confirmed current inventory.
- **Prevention:** partial local trees gave false integration failures. Check matching source revisions before classifying. Regression tests now cover stored scores and ordinary bot message updates.
- **Flagged for maintainer:** an expired Reel can still give generic Discord failure. Improve restricted Help before promoting typed shortcuts.

## 💡 Session idea

Break usage rankings into user actions and background jobs. Compare completed activities with opens within the same instrumented scope.

## ⟲ Previous-session review

The prior Race menu fix worked live. Tested Back and switching to Boss. This exposed the separate timestamp problem. Do not duplicate the Race fix.

## Continuation prompt

```text
Orient briefly in Fleet Manager, then menno420/superbot. Check main, Railway worker, claims and PRs including #2644 before editing. Read docs/NEXT-TASKS.md, docs/operations/member-experience.md, docs/planning/test-round-plan-2026-12-24.md and docs/audits/acceptance-2026-12-25.md plus its CSV. Continue in SuperBot Acceptance 2026-12-25, #general, guild 1586133693661970485. Menno420 Desktop, MennoTest420 Chrome. No Administrator grant. Keep older servers untouched and restore temporary grants. Preserve both Minnows. Refresh the inventory from the registries and record new evidence separately from earlier results.
First test privacy on a real quiet XP transition, stale ranking controls, multiplayer results, private-to-public invitation previews and naturally scheduled weekly delivery. Then test manual setup with existing resources, a temporary moderator below the bot, configured ticket privacy and close, selected channels versus disabled commands, and adventure resume across permission loss and normal deployment. Verify restricted Help offers usable slash alternatives and expired controls identify their reopen command. Run concurrency cases on disposable Postgres. Keep three-player tests blocked until a third account is authorized. No real credentials, destructive migrations, wagers or paid calls. Keep OAK work a separate synthetic rehearsal. Review small PRs, require green CI, verify actual deployed commit and retest. Update the matrix with role, permissions, expected and actual outcome, evidence and SHA.
```

## 📤 Run report

- **Did:** Fresh install, permission round, two repairs and a coverage baseline · **Outcome:** partial
- **Shipped:** #2657 and #2658
- **Run type:** manual
- **⚑ Owner decisions needed:** none
- **⚑ Owner manual steps:** none
- **⚑ Self-initiated:** none
- **↪ Next:** privacy, role hierarchy, tickets and interrupted workflows

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session before this record | 2 |
| CI-red rounds on runtime PRs | 0 |
| Repo-rule trips | 0 |
| New ideas contributed | 1 |
| Ideas groomed | 0 |
