# 2026-12-30 — Recheck the reaction role picker after reading the message

> **Status:** `complete`

## Change and verification

Follow-up to #2892 from main 9b842ae9. The written binding command already rechecks actor and selected role after the message read. The interactive picker could commit an earlier permission snapshot. Recheck the current guild, picker lifetime, actor membership and Manage Roles, then resolve the exact role ID and repeat staff and hierarchy checks immediately before the audited binding call. Refuse privately without advancing the emoji or changing existing choices.

Nine synthetic scenarios cover departure, rejoin, permission loss, a staff power, hierarchy loss, replacement with the same name, reconnect, timeout and a refresh with unchanged authority. Existing multi-emoji and concurrent button fixtures supply current guild and member information. No live operations, settings, migration or provider changes. Coordinator to run CI and independent review before any release.

## Context delta

- **Previous session review:** The prefix binding path changed in #2892.
- **Needed but not pointed to:** A fetch during the callback can outlive the editor's authority.
- **Pointed to but didn't need:** No change to member reactions or published menus.
- **Discovered by hand:** Two existing tests simulated selection without a current actor cache.
- **Decisions made alone:** Return a private recovery message and leave the same step selected.
- **Flagged for maintainer:** A change after dispatch cannot recall a binding already written.
- **🛠 Friction → guard:** Inject changes inside the message fetch.
- **Grooming and new idea:** None.
- **📊 Model:** gpt-6

## 📤 Run report

- **Did:** Rechecked reaction binding authority · **Outcome:** partial
- **Shipped:** Branch only for coordinator integration
- **Run type:** manual
- **⚑ Owner decisions needed:** none
- **⚑ Owner manual steps:** none
- **⚑ Self-initiated:** none
- **↪ Next:** Verify combined CI and independently review before authorized release.

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session | 0 |
| CI-red rounds | 0 |
| Repo-rule trips | 0 |
| New ideas contributed | 0 |
| Ideas groomed | 0 |
