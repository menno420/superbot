# 2026-12-29 — Member audience and delayed decisions

> **Status:** `complete`
> **Run type:** owner-directed

## ⟲ Previous-session review

[Acceptance preparation](2026-12-28-acceptance.md) separates old observations from current
expectations. Used [member round trip](../docs/planning/feature-completion/journeys.md)
and [member experience](../docs/operations/member-experience.md) at 1057a8a.
Cloud source and synthetic fixtures only. No account, external provider, live server,
database, migration or release. The PR carries check status. This closes offline work only.

## Access and evidence

| Journey | Expected result and synthetic evidence |
|---|---|
| New or established member | My SuperBot is private. A public launcher has no personal artwork. Saved favorites use current Help decisions. Cancel leaves pins intact. See test_my_superbot, test_member_menu, test_personal_privacy and test_member_audience. |
| Personal choices | Reject another member, another guild, a stopped editor or missing private source. Modal submissions check again. The pipeline receives the actual actor. See test_profile_editor. |
| Gameplay | Keep own prefix inventory, coins and progress public and slash browsing private. Shared activities have their own audience. Check Help returns, hidden rank and title, XP quiet choice and rematch preferences in test_private_navigation, test_member_card and test_visibility_paths. Hiding a menu does not revoke access. |
| Wallet | A different member's total requires a private lookup with sharing still on and a current target in the server cache. An uncertain lookup omits the amount. Check before and after the balance read in test_economy_pay. No retroactive removal of old posts. |
| Reminders | Explain channel posting before the form is submitted. The original requester must still be able to view and send there. Missing evidence, including private thread membership, uses the existing DM fallback. Discord may refuse both. See test_reminder_service. |
| Moderation and reports | Discovery cannot grant a mutation. Check actor capability separately from bot delivery rights. Restricted reports recheck while loading and between pages. See test_private_panel and test_control_api. |
| Dashboard | The login list is a selector. History rechecks the current guild member. Delegation alone does not grant administrator history. Leave, ordinary return and administrator restoration are separate cases in test_member_audience. Existing platform owner rules remain unchanged. |
| Scope | Menu choices and sharing use member and guild. Picture reservations also share a guild cap. The BTD6 account connection remains account-wide. No keys or preference values in telemetry. |

## Leaderboard follow-up

A public board named its hidden opener in the footer and exposed a different button for
each visibility choice. Keep the approved standings public. My leaderboard settings opens
a separate private copy with current Show me or Hide me and authorized style controls.
A board switch uses the source message audience. Already delivered standings remain.
The same game test selection failed twice on main because the leaderboard fixtures could
read picture settings without a database. Isolating the text fixture gave 371 passes here.
Two more tests cover redraws and losing style access. Check public, private and restricted
channel variants of /leaderboard separately from private /games.

## 💡 Session idea

When rehearsing a delayed action, change one choice between the read and delivery,
then repeat with an adjacent action still allowed. Applied to synthetic wallet and menu checks.

## Context delta

- **Needed but not pointed to:** modal returns dispatch separately from view checks.
- **Pointed to but didn't need:** live account allocation.
- **Discovered by hand:** importing Help during a patched route can retain a mock in its facade.
- **Decisions made alone:** use existing DM fallback on uncertain channel access and withhold shared totals on cache misses.
- **Flagged for maintainer:** decide separately whether to offer DM-only reminders from creation.
- **Improvement:** run public Help after the private navigation fixture to catch test pollution.

## 📤 Run report

- Five editor cases and four wallet cases failed before fixes. Changed-access reminder tests reproduced stale delivery. The combined selection passed 954 with two skips after isolating the Help fixture. Strict architecture reported zero errors and 35 existing warnings. Full run and CI tracked on the PR.
- Coordinator should compare held AI profile edits when integrating. No changes to shared permission helpers, setup, role management, monitoring or AI policy. Preserve concurrent telemetry rows.
- After authorized release, use disposable actors to compare prefix and slash Back, private form submit and cancel, revoked report access, hidden rank, opted-in wallet and fallback reminder. Verify current service revisions separately. Keep actor details outside Git. Revert the PR to roll back. No live cleanup or restoration needed.

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session | 0 |
| CI-red rounds | 0 at submission |
| Repo-rule trips | 0 |
| New ideas contributed | 0 |
| Ideas groomed | 0 |
