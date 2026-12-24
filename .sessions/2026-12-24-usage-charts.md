# 2026-12-24 - Graphical usage reports

> **Status:** `complete`
> **Run type:** owner-directed follow-up

- Model: OpenAI Codex
- Venue: Windows, isolated checkout

## Scope

Build the approved illustrated usage cards on the existing meter, shared renderer and quota ledger.
Keep the private delivery and text fallback. Verify in Discord after green CI and rollout.

## Previous-session review

The text report from #2596 worked, but the owner wanted an illustrated card like the Mage
sheet. Used the approved preview and checked Fleet Manager, SuperBot's boot and the live
owner and member paths. Integrated #2597 before the final test run.

## Decisions and changes · PR #2598

- One renderer shares the card engine and bundled fonts. The view selects metrics, the
  service projects time buckets and PostgreSQL groups the existing event rows in one scan.
- Show activity, provider calls, image data, worker peaks, individual breakdowns, global
  budgets and personal allowances. Skip missing intervals. Preserve text mode, privacy
  and quota admission. No new data collection or migration.
- Bound off-thread renders and cache only the fixed artwork. Replace the old attachment
  on refresh and clear it for text mode or an upload failure.
- [Reading the charts](../docs/operations/usage-meter.md)

## Context delta

- Needed but not pointed to · attachment replacement on Discord interaction edits.
- Pointed to but unused · external image generation. Local graph rendering uses no quota.
- Discovered by hand · the distinct task and provider labels need separate scales.
- Improved · the operations guide explains units, gaps, resets and the accessible fallback.

## Checks and next steps

331 focused tests passed. The isolated PostgreSQL test checked UTC bucket boundaries,
guild filters, missing intervals and count reconciliation. Reviewed example cards at Discord
size. See [PR #2598](https://github.com/menno420/superbot/pull/2598) for CI and live evidence.
As more history arrives, compare longer windows against the existing diagnostics.
