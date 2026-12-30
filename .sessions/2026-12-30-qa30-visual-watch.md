# 2026-12-30 — Observe visual requests before permission lookups

> **Status:** `complete`

## Change and verification

Held follow-up on #2892 at 6c60ee9c. History invalidation revokes active watches without retaining deleted message IDs. Previously, edits or deletion of the triggering request during policy, reply or consent lookup could precede its watch. Start one watch before the first natural language stage wait and carry it into the visual dispatch check. Stop a withdrawn request before decoding and before consuming a pending avatar grant when a lookup is interrupted.

The watch stores only an in-flight key and source ID. The existing ExitStack releases it on return, exception and cancellation. This cannot recall a submission already made or detect events before this stage begins. No route, provider, model, quota or persistence changes.

Synthetic tests cover ownership checks, policy, cancellation, ticket checks, upload lookup and avatar consent lookup. GitHub connector only. Run exact combined CI and independent review before integration and acceptance. No paid calls or Discord operations.

## Context delta

- **Previous session review:** The gateway checks current sources at submission and on tool hops.
- **Needed but not pointed to:** Invalidation before a watch starts leaves no history.
- **Pointed to but didn't need:** No provider credentials or production logs.
- **Discovered by hand:** Reply and consent fetches also yield before pixel decoding.
- **Decisions made alone:** Share the same active request token through the turn.
- **Flagged for maintainer:** A withdrawal can only cancel work still under local control.
- **🛠 Friction → guard:** Inject withdrawal before the image reader runs.
- **Grooming and new idea:** None.
- **📊 Model:** gpt-6

## 📤 Run report

- **Did:** Extended visual request invalidation across early waits · **Outcome:** partial
- **Shipped:** Draft for coordinator review only
- **Run type:** manual
- **⚑ Owner decisions needed:** none
- **⚑ Owner manual steps:** none
- **⚑ Self-initiated:** none
- **↪ Next:** Verify on the combined revision before any approved release.

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session | 0 |
| CI-red rounds | 0 |
| Repo-rule trips | 0 |
| New ideas contributed | 0 |
| Ideas groomed | 0 |
