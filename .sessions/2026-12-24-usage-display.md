# 2026-12-24 - Readable Discord usage reports

> **Status:** `complete`
> **Run type:** owner-directed follow-up

- Model: OpenAI Codex
- Venue: Windows, isolated checkout

## Scope

Make the private usage overview and personal allowance easier to scan in Discord.
Keep data, quota admission, safety checks and viewer permissions unchanged.

## Previous-session review

The private reports from #2589 worked in Discord. Repeated empty sections, internal labels
and worker details made it hard to find failures and remaining capacity. Rechecked Fleet
Manager, the SuperBot boot documents and the open work. Integrated #2591 before local checks.

## Changes and decisions · PR #2596

- Separate the rendering of the existing report from Discord callbacks. Use the shared
  stats block and progress bar. No additional queries, commands or stored fields.
- Show outcomes and the busiest features up front. Keep diagnostics in Meter health and
  surface writer trouble on the overview. Refresh preserves the period, server and filter.
- Keep the budget global and personal allowances private. Distinguish reservations from
  generation estimates. See [Reading the numbers](../docs/operations/usage-meter.md).

## Context delta

- Needed but not pointed to · the select needs to retain an active filter outside the new top results.
- Pointed to but unused · billing configuration. The change only reads existing estimates.
- Discovered by hand · the daily and monthly reset dates coincide at month end.
- Improved · the operations guide now covers Refresh, the selector and budget bars.

## Checks and next steps

306 focused tests passed, including visibility, server filtering, empty and dense reports,
missing measurements, limit boundaries and reset dates. Mypy passed. Follow the
[PR checks and rollout](https://github.com/menno420/superbot/pull/2596) for the full suite
and live verification. The metering coverage roadmap remains in the operations guide.
