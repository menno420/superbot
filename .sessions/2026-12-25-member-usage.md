# 2026-12-25 — Member journeys and direct usage

> **Status:** `complete`
> **Run type:** owner-directed implementation and Discord QA

- Model: OpenAI GPT-6, Windows
- Release: hold for owner approval. Runtime merge restarts the worker.

## Previous-session review

#2605 corrected the chart. #2606–#2609 recorded remaining tests. Integrated the Economy changes in #2610. No changes to payouts, permissions on existing servers, scheduled intervals, provider settings or quotas.

## Evidence and decisions

- 2026-12-24 UTC, 23:11–23:12. Private preview labels clear the footer. Repeated preview gave +0 actions, then one more platform command gave +1 after the normal flush interval. The dashboard subsequently refreshed. No natural outage or UTC rollover observed. Exclude launch day from the seven-day comparison.
- 23:14:42–23:14:49 UTC, isolated PostgreSQL. Expected four unique interactions in a synthetic guild. Hybrid completion, one replayed direct press, rejected modal and failed refresh yielded zero before flush, four after and four after reconnect (two OK, one denial, one error). No background jobs or measuring commands in that scope.
- 23:18–23:20 UTC, existing test server. Seven typed commands plus one measuring slash command matched an all-server delta of eight from the refreshed dashboard. Three non-successes were consistent with one permission denial and two missing arguments. Eleven member UI actions were also exercised, including two Back presses and one invalid modal. No separate increment for those controls was distinguishable. Expired preview excluded. Background work, provider retries and other guilds cannot be isolated from that aggregate. No timeout tuning.
- 23:22–23:23 UTC, new test server. Member denial and owner recovery worked with limited permissions. See the [test round](../docs/planning/test-round-plan-2026-12-24.md) for results. No paid calls, contributions or purchases requested.

- 23:20–23:27 UTC. All-server delta +11 matches nine typed or slash commands across both roles on the new server, one measuring platform command and a scheduled media purge. The existing media diagnostic placed that purge around 23:26 after #2611. Provider attempts are separate. No per-guild attribution inferred.
- 23:28 UTC. Owner usage opened at the previous preview total, then text mode showed +1 command. Activity and Refresh showed no further change. The report attributed all observed interaction rows to Adventure and all named job rows to media cleanup. The later media diagnostic is outside the comparison. Remaining direct controls include usage filters and report refresh.

## Context delta

- Needed but not pointed to — direct Discord view callbacks can finish without a registered router handler.
- Pointed to but unused — no need for a second listener or a schema change.
- Discovered by hand — before the fix seven direct callbacks emitted zero events in the regression test.
- Improved — fixed labels and the original interaction identity now flow through existing observation, writer and storage. Extra owner check protects both monitor detail reads.

## Gates and next step

Focused callback tests, isolated database replay, architecture and type checks exercised locally. The earlier full suite passed 16,941 tests. Rechecking strict docs and plan homing after restoring the #2609 plan links cleared both local failures. See PR #2612 for the integrated checks. Repeat the same member sequence after approved deployment. Count preview itself only in the following flushed snapshot.
