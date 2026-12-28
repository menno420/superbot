# 2026-12-28 - Haiku routing and daily incentives

> **Status:** `complete`
> **Run type:** manual
> **Model:** GPT-6
> **Venue:** supervised Windows, GitHub connector, disposable PostgreSQL, synthetic fixtures

## Previous-session review

Verified #2760 at 327373cb, its original CI and the [integration record](2026-12-28-ai-reconcile.md).
Keep #2733, #2734, #2735, #2740 and #2760 open. This branch is stacked on #2760.
Never release it independently. Reconcile visual permissions, retries, model
pins, telemetry and usage changes from #2767 and #2768 before retesting.
Keep migration 141 for word lists and 142 for AI funding.

## Context delta

- Needed but not pointed to: a token pool cannot safely use a monetary grant.
- Pointed to but didn't need: no replacement router, evaluator or migration.
- Discovered by hand: published eligibility and historical outcomes can differ.
- Decisions made alone: model estimates deny even with headroom. New GPT selections stay in shadow. Research has no live backend.
- Flagged for maintainer: verify a non-sharing production project and audit existing default routes before new Discord use.
- Friction and guard: the first PostgreSQL fixture used an old Luna assumption and then a balance below the Anthropic reserve. Exercise both providers above the floor.

## Run report

- Did: revised the existing route profiles and cost reporting, built an offline daily allowance check, bounded a research tool and added a [paired screen](../tests/evals/README.md).
- Outcome: 1,061 focused passes with one skip, 13 environment checks, 10 isolated PostgreSQL checks, Ruff and scoped mypy. Concurrent duplicate events submitted once and settled once for either provider. No live Lab, search, funding or account change.
- Next: follow the [operator handoff](../docs/operations/ai-operator-handoff.md) and [approval gates](../docs/operations/ai-answer-levels.md#daily-incentives-and-discord). The separate baseline has its own release process. Full CI is required again after integration.
