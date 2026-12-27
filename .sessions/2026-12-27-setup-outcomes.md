# 2026-12-27 — Safer setup for returning servers

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** GPT · GPT-6 · implementation
- **📍 Venue:** GitHub cloud

Welcome validates the destination before activation. Settings distinguish saved rows from synchronization. AI previews reject ambiguous destinations and stale values. Owner review hold.

## Evidence and boundaries

- #2711 is on main. Keep #2722's feature switches, #2644's onboarding and the ranked backlog independent.
- Previously the master and join flags preceded the channel write. On failure a disabled 601 could go live. Exercise the real join handler against 601 and 777 after failure and retry.
- A failed policy projection used to count as applied. Keep the audit ID, remove committed rows from retry and explain the failed step. Never replay a completed settings mutation to recover a notification.
- Test evidence lives in the PR checks. No Windows, live Discord, production database or provider calls. No migration. Revert the PR to roll back code. Inspect already saved settings separately.
- A per-process guard does not serialize other writers. Review old roles, goodbye messages and DMs before enabling. Verify a synthetic join and later confirm delivery in a designated QA guild.

## Cross-interface acceptance and recovery

- A changed setup session, missing member, hidden or renamed channel, missing Embed Links or missing Attach Files for a card must stop Essential Setup. Test owner, delegated moderator, non-delegated administrator, ordinary member and revocation after opening. Existing capability checks still own the write.
- Exercise active, disabled and inherited Welcome values. Check channel, join, master and card through settings and a fake join. Confirm existing entry role and farewells in the preview. DMs on a disabled master require separate review.
- AI may prepare one setting. Test two visible names, an inaccessible namesake, exact mention, stale preview and Undo. Enabling joins alone leaves a disabled master off.
- In Final Review, interrupt draft cleanup or projection. A committed warning is distinct from failure. Re-read the draft after an uncertain discard. Check the audit mutation ID and ai.policy.projection_failed without logging values.
- Dashboard setup lost-response test in a synthetic JavaScript form: previously posted channel, join, join, master on resubmit. Now posts channel and join only until reload. A definite refusal preserves earlier successes for retry.
- After #2722 released its claim, added ordinary settings warning fields and stopped treating unknown identity as posting permission. The panel save response does not prove delivery. After #2722 merged, extended its feature switch so failed projection does not reopen commands. A failed routing write after a saved setting reports partial completion. Dashboard administration does not confer Discord setup delegation. Do not equate the two.
- #2717 renewal retires an uncertain button and rechecks routing policy. #2712 retains #2711 access checks when offering fishing links and resolving role requests. Review independently. No production tests.

## Context delta

- Needed but not pointed to — AI proposals are confirmed through a private launcher and can be undone there.
- Pointed to but unused — deployment procedures, outside this review hold.
- **⟲ Previous-session review** — validated the reported write order and projection gap by source inspection. Prior test counts excluded.
- **🛠 Friction → guard** — regression cases cover ambiguous channels and partial saves.
- **Candidate rule:** none.

## 📤 Run report

- **Outcome:** partial
- **Shipped:** #2723 open for review
- **Run type:** manual
- **⚑ Owner decisions needed:** none
- **⚑ Owner manual steps:** review before merge
- **⚑ Self-initiated:** none
- **↪ Next:** verify the same outcomes through the dashboard through the feature switch and the ordinary editor.
