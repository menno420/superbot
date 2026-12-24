# 2026-12-24 - Persistent usage meter

> **Status:** `complete`
> **Run type:** owner-directed build

- Model: OpenAI Codex
- Venue: Windows, isolated checkout

## Scope

Observe command and interaction outcomes, system work, AI calls and image delivery.
Keep quota enforcement separate. Add private owner statistics, tests and a coverage roadmap.

## Implementation · PR #2589

- Added 30-day usage history, a bounded writer, minute stage counts, worker samples and persistent health warnings.
- Connected command terminals, interactions, media maintenance, scheduled automation, text calls and tool rounds,
  image admission, moderation, generation and delivery, YouTube metadata, BTD6 requests and Paragon.
- Added private `/ai usage` and `!ai` → Usage with period, server and detail controls and private `/imagine usage`.
- [Coverage, retention, recovery and next actions](../docs/operations/usage-meter.md).

## Decisions and limits

Keep guild and actor kind but no additional member IDs. Use the existing ledger for self queries.
Keep prices unknown until a dated source exists. Counts describe adapter calls, including errors.
Hidden SDK retries, internal game transactions and some direct panels remain outside coverage.
No settings, balances, safety rules, provider permissions or spending policy changed.

## Previous-session review

Started at #2585. Reconciled #2587 and #2588 during implementation. They added natural-language pictures
and an active Adventure publisher. Preserved their switches, deduplication and permission behavior.
The owner approved a green-CI rollout and limited tests in the designated Discord server.

## Context delta

- Needed but not pointed to · discord.py returns immediately on a false tree admission check.
- Pointed to but unused · historical coding-agent telemetry, which has no place in product counts.
- Discovered by hand · successful hybrids dispatch both completion events. Failure uses command error.
- Improved · the diagnostics folio now links the inventory and the procedure for verifying it.

## Gates and run report

- Focused real adapter, private view, access and retry tests passed. Isolated PostgreSQL passed 20 tests
  including replay after reconnect and the existing fair-share ledger. No production DSN used.
- Integrated #2586 and kept its ranked priorities. The 1,040-test local rerun passed, including
  the earlier gate, manifest, migration and import failures. Deployment evidence goes in
  [PR #2589](https://github.com/menno420/superbot/pull/2589).
- Mypy passed. Refer to the PR checks for the final full-suite and architecture results.
- Runtime verification belongs to the deployment of the merged SHA. No live evidence is inferred from unit tests.
- Next · compare the first week against existing diagnostics, then close the largest callback and service gaps.
