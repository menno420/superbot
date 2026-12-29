# 2026-12-29 — Luna Chat transport compatibility

> **Status:** `complete`
> **Run type:** owner-directed · stacked draft · no activation

## Previous-session review

[Session 05](2026-12-29-provider-guard.md) blocks retired models.
The [held integration](https://github.com/menno420/superbot/pull/2760) includes funding,
routing, experiments and transports together. This follow-up to #2812
adapts the Chat request and full batch guards only for exact `gpt-6-luna`.
It leaves defaults, existing pins, grant configuration and schemas alone.

## Review and evidence

[Model documentation](https://developers.openai.com/api/docs/models/gpt-6-luna)
and [Chat reference](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create/)
checked 29 December. Function calls use no reasoning. Each Chat submission
disables storage, uses the completion limit and checks the reported identity.
Strict responses, image parts and tool results use the existing adapter.
Refusals, incomplete turns, malformed calls and duplicate IDs stop the
turn before dispatch. Luna errors cannot trigger another vendor.
Both image classifier exceptions reject this model before client setup.

Usage Meter records disjoint fresh, cached, written and output counts per
submission. Standard estimates use the model page rates for default cache
writes, doubling all input rates and multiplying output by 1.5 above
272,000 input tokens. Unknown detail, nonstandard tier or crossing aggregates
withhold the estimate. No funding, billing or capacity decision follows.

Synthetic tests in tests/unit/runtime/ai/test_openai_provider.py cover
continuation, strict schema, receipts, invalid batches, classifier blocks
and tier boundaries. Connector source review only. The coordinator owns
combined CI and integration with later main changes. The stacked base
does not run the main-targeted Code Quality workflow automatically.

Before any rollout, inspect existing effective pins privately. A pre-existing
explicit Luna selection would use this adapter immediately on release.
Check project ownership, sharing, entitlement, budget, approvals, SDK and
real synthetic receipts separately. No production, local, private input,
provider, migration or account action. No classifier parity or live acceptance.

## Context delta

- **Needed but not pointed to:** the meter already treats missing GPT-6 write counts as incomplete.
- **Pointed to but didn't need:** grant migrations.
- **Discovered by hand:** the existing cap helper only recognized GPT-5.
- **Decisions made alone:** restrict request changes to the exact model ID and reject classifier use.
- **Flagged for maintainer:** reconcile the held adapter by behavior before integrating its other transports.
- **Improvement:** compare both SDK submissions when reviewing a tool continuation.
- **🛠 Friction → guard:** a bad second call must prevent even the first tool dispatch.

## 💡 Session idea

Check every tool continuation for matching request limits and receipt identity.

## 📤 Run report

No switch, release or readiness claim. Preserve #2812 retirement checks.

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session | 0 |
| CI-red rounds | 0 at submission |
| Repo-rule trips | 0 |
| New ideas contributed | 0 |
| Ideas groomed | 0 |
