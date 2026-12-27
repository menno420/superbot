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
- **↪ Next:** verify the same outcomes through the dashboard after #2722.
