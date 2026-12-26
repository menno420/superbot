# 2026-12-26 — Check the reviewed role at confirmation

> **Status:** complete
> **Run type:** owner-directed

- **📊 Model:** GPT-6 · Codex
- **📍 Venue:** Cloud, synthetic fixtures

## ⟲ Previous-session review

The role retest covered private written previews. The picker still showed names alone, and confirmation could act on changed details.

## Context delta

- **Needed but not pointed to:** Interaction users can outlive a permission change during a batch.
- **Pointed to but didn't need:** Live server access.
- **Prevention:** Use the same review for both routes. Exercise role changes between clicks and permission loss between service calls.

## 📤 Run report

- **Did:** Reproduced four stale confirmations and added shared review, fresh checks, a bounded preview and partial-result coverage. Isolated role info fixtures from the background role loop.
- **Shipped:** #2682 merged and deployed on worker 3e61a403
- **Run type:** manual
- **⚑ Owner decisions needed:** none for the checks
- **⚑ Owner manual steps:** none taken
- **↪ Next:** [Acceptance matrix](../docs/audits/discovery-2026-12-26.md#cloud-follow-up--destructive-role-previews)

## 📊 Telemetry

| Metric | Value |
|---|---|
| Focused passes | 200 |
| New ideas contributed | 0 |
| Ideas groomed | 0 |
