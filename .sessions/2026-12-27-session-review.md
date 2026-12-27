# 2026-12-27 — Session and deployment review

> **Status:** complete
> **Run type:** supervised documentation review

- **📊 Model:** GPT-6
- **📍 Venue:** Windows PowerShell, GitHub and Railway connectors

## ⟲ Previous-session review

#2745 correctly separated usage, billing and deployment. The worker skipped
that commit despite [full Python CI](https://github.com/menno420/superbot/actions/runs/52158879431).
The deployment guide still promised a restart on every push. Updated the guide,
current state, README, orientation, operator guide and existing queue.

## Evidence at main 413a41ba

Worker, panel and site reported SUCCESS. Scope below is this snapshot. Earlier
live observations come from PRs, cards and operations guides. This session
did not change any server or call a model provider for tests.

| Area | Implementation and checks | Acceptance and next evidence |
|---|---|---|
| Setup and roles | #2717, #2712, #2723 and #2725 merged. #2727 is an open evidence record with CI and startup checks. | Repeat consent loss before dispatch, fishing destination denial, older setup recovery, renewal against expiry and a real join. #2729 Welcome preview remains a draft. Check pending vs saved and delivery separately. |
| Filters and website | #2728, #2731–32, #2736–38, #2741–42 and #2744 merged. PostgreSQL and view checks cover channel settings and History. | Filter plan records own vs external invites, failed deletion and staff log channel. Claude owns the two-channel, member line and administrator undo review. Confirm restoration, concurrent edits and access loss. Mobile signed-in and fresh staff defaults need evidence. |
| Navigation | #2743 merged. #2746 reports a live private Farm, Shop, Fishing and Mining walk and public-to-private drift. | Pending #2746 at review. Check prefix and slash independently, another account, private settings and stale Back. Keep invitations distinct. |
| AI | #2730 plan and #2745 guide merged. #2740 at 439d8179 is a draft with historical CI only. Its source drafts #2733–35 stay separate from the merge queue. | No activation inferred. Resolve duplicate 138, check both upgrades and clean boot, regenerate settings, retain both telemetry tails. Recheck pinning, classifier, consent, hold recovery and retirement. |
| Images and usage | Existing quick delivery and refusal seen previously. Meter includes routed interactions and attempts. | Six-image comparison outstanding. Preserve moderation, private failures and public approved delivery. Compare one action with UTC text and chart totals. Direct views can escape counting. |

## Follow-up during review

#2746 subsequently merged at 8a87af21. Railway reported success on worker,
panel and site. The revised public journey still needs separate live evidence.
The shared telemetry append conflicted as predicted. Kept both rows.

The owner confirmed the project UI separates local source folders from cloud
instructions, memory and sources. Recheck the execution host independently.
Use the primary repository for local discovery and route explicitly when absent.

Claude opened #2747 after this snapshot. The PR reports that History double-decoded
older JSONB values and proposes repair migration 140. Check an older server before
acceptance. Treat 140 as occupied while that PR is active. Check current heads
before assigning any number to #2740.

Strict docs passed with nine historical supersession warnings. Session-log and
close wiring checks passed (eight checks wired). The reconciliation checker
reported latest #None without history, then DUE with history (#2393 to #2745).
This targeted review leaves the full reconciliation marker untouched.

## Context delta

- **Needed but not pointed to:** local shell availability alone cannot identify the host of the whole task.
- **Discovered by hand:** worker watch paths exclude the Python version pin. The health server implements private probes.
- **Decisions made alone:** use a connector branch and a disposable tracked snapshot for checks. No change to executable policy.
- **Flagged for maintainer:** review sharing and cost before a decision. Overnight local work is fine with the screen untouched. Recap after overnight work, review major deployments and consolidate weekly. No automation created.
- **🛠 Friction → guard:** proposed test for duplicate pending migration numbers against current main. Preserve the loader guard. Consider an exact telemetry-file CI exception only alongside schema, append-only, card and missing-base checks.

## 💡 Session idea

Use one uncoached task for settings and onboarding. Carry missing evidence on
the existing feature row and linked plan. Do not equate session completion
with acceptance.

## 📋 Run report

- **Did:** reconciled deployment and review guidance. **Outcome:** docs branch only.
- **Shipped:** no runtime, settings, hook, credential or workspace changes to existing projects.
- **Run type:** manual
- **Owner decisions needed:** production data-sharing boundary after cost review.
- **Owner manual steps:** none for this documentation change.
- **Self-initiated:** none
- **Next:** recheck parallel work and the AI migration before any rollout.

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session before this card | 0 |
| CI-red rounds before publication | 0 |
| Repo-rule trips | 0 |
| New ideas contributed | 1 |
| Ideas groomed | 0 |
