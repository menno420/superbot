# 2026-12-28 - Haiku routing and daily incentives

> **Status:** `complete`
> **Run type:** manual
> **Model:** GPT-6
> **Venue:** supervised Windows, GitHub connector, disposable PostgreSQL, synthetic fixtures

## Previous-session review

Verified #2760 at 327373cb, its original CI and the [integration record](2026-12-28-ai-reconcile.md).
Keep #2733, #2734, #2735, #2740 and #2760 open. This draft includes #2760 as an ancestor.
Keep it held. Reconciled visual permissions, retries, model pins, telemetry
and usage changes from #2767 and #2768. Review any later image changes separately.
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

## Combined verification

#2768 shipped independently at 3efa1da9 after both reviewers checked the
final diff, Code Quality reported 19,119 passes, 246 skips and two expected
failures, and 78 PostgreSQL checks passed. Verified successful deployment
and gateway connection separately. The shared worker has no experimental
funding release. This reconciliation targets the same main for CI only.
It preserves #2760 unchanged. Bring forward #2769 separately if it lands.

Fifteen conflicting files reconciled across the two parents. Rechecked
1,885 focused cases locally with one skip and the 42 changed runtime files
with Ruff and mypy. Preserve strict image consent, one vendor, bounded
diagnostics and no replay after tool activity. Only a recognized unsupported
or rejected image may permit a text-only recovery before any tool effects.

The combined isolated database run passed all 88 checks, including Usage Meter
and both delivery races. The first run lacked IANA time zone data on Windows
and failed 54 scheduling checks. Using a process-local PYTHONTZPATH resolved
all of them without a change to the application, dependencies or host settings.
