# 2026-12-24 - Private admin monitor and QA

> **Status:** `complete`
> **Run type:** owner-directed follow-up

- Model: OpenAI Codex
- Venue: Windows, isolated checkout

## Scope

Private health, configuration and usage monitoring and read-only Discord QA.
## Previous-session review

Checked Fleet Manager and main through #2599. The private usage cards from #2598
work on demand. The owner wants proactive reporting. Railway is already delivering
deployment notifications. Keep that independent feed.

## Decisions and changes · PR #2601

- Reuse the health snapshot, command-sync policy, image budget and usage service.
  Share the existing bounded off-thread chart renderer. No AI generation.
- Opt in via the owner-only button in a dedicated private channel. Use the
  bot-created channel webhook and recent report as durable state across restarts,
  including when PostgreSQL is unavailable. No token storage or global alert change.
- Managed clock and manual refresh share one lock. Recheck access before delivery.
  [Setup and recovery](../docs/operations/admin-monitor.md).

## Context delta

- Needed but not pointed to · the administrator bypass when checking private viewers.
- Pointed to but unused · the separate deployment webhook, already in service.
- Discovered by hand · the admin server showed an offline legacy bot. Adding the
  active bot is a separate access decision.
- Improved · documented pauses, revocation, stale reports and the fallback.

## Checks and next steps

112 focused tests passed. Mypy, quality and strict architecture checks passed locally.
See [PR #2601](https://github.com/menno420/superbot/pull/2601) for the final CI and live QA record.
