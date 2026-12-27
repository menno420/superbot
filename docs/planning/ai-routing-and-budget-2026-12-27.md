# AI routing, model retirement and spending reserve

> **Status:** `plan` — 27 December 2026. Owner-directed design with a draft implementation.
> [NEXT-TASKS](../NEXT-TASKS.md) ranks work. No production change is authorized by this plan.

**28 December review.** [Combined draft #2740](https://github.com/menno420/superbot/pull/2740)
at `439d8179` incorporates #2733–35. Review that integration once. The closing prompt records the
original assignment. Follow the [operator handoff](../operations/ai-operator-handoff.md) before
integration. Main at `63179d87` still names the retiring family in
[routing](../../disbot/core/runtime/ai/routing.py). Keep pins and safety classifiers in the audit.
Draft funding SQL collides with 138 and History occupies 139–140. Recheck all branches before
renumbering unpublished SQL. Test an upgrade, clean boot and repeat start with fake providers.
Model availability, data sharing, funding and rollout remain separate decisions.

**Owner goal.** Give members better answers at expected demand while protecting at least
20% of each verified promotional grant across projects. Improve the answer when the extra
cost is justified. Never spend toward a quota. Keep local commands, buttons and dashboard
paths just as usable without AI. AI may suggest actions. An authorized person previews
and confirms them through existing services.

**Proposed design.** The model choices, traffic assumptions and thresholds below need
tests. Existing consent, access, safety and privacy rules always win. Use the
[community direction](community-direction-2026-12-27.md), [AI folio](../subsystems/ai.md),
[usage meter](../operations/usage-meter.md) and [image runbook](../operations/ai-image-generation.md).
Keep personal balances, invoice data, key material, identifiers and renewal dates outside Git.

## 1. Why now

OpenAI [lists 14 January 2027](https://developers.openai.com/api/docs/deprecations)
as shutdown for `gpt-4o-mini` and its dated snapshot. Recheck before release. At
[c3c944cd](https://github.com/menno420/superbot/tree/c3c944cdf3b64b850f7944c6c6f2410c01661bab)
the fallback, setup and two image classifiers all reference that family. Changing only
the default provider leaves live failure paths. A retired model cannot be a rollback target.

The owner has activated an [organization-level API benefit](https://developers.openai.com/api/docs/guides/chatgpt-api-credits).
Issuance can be prorated. Grants expire, do not roll over and may stop. Purchased credit
and auto-recharge can fund continuing requests after promotional credit runs out. Exclude
both from admission. A dashboard alert alone cannot enforce the reserve. Do not assume
that the production key belongs to the funded project. Have the operator verify attribution
against a separately approved, non-sensitive test call before activation. Never inspect a key.
Keep development on subscription-authenticated Codex. The linked organization cannot use
API-key Codex under the terms accepted at activation.

## 2. Baseline and model candidates

Worker token observations for **23–26 December 2026 UTC**, four full days. Calls include
tool hops. They are neither distinct member requests nor a representative month. One day
was unusually quiet. No message bodies or guild identifiers are needed to repeat this analysis.

| Task | Calls | Input including cache | Output | Observed provider | First candidate |
|---|---:|---:|---:|---|---|
| General natural language | 121 | 2,196,868 | 10,075 | Haiku 4.5 | Terra for ordinary questions, Sol for multi-step help |
| BTD6 answers | 99 | 2,042,329 | 13,959 | Haiku 4.5 | Sol with game data tools, Terra for simple lookups |
| Adventure narration | 109 | 90,628 | 7,163 | GPT-4o mini | Sol, with deterministic game state |
| Adventure intent | 7 | 2,648 | 41 | GPT-4o mini | Luna, bounded schema |
| Adventure invention | 2 | 5,764 | 3,994 | GPT-5.4 mini | Keep until blind comparison |
| Fight and portrait checks | 8 | 3,324 | 214 | GPT-4o mini | Luna after safety parity |

Only the first two rows are measured Haiku replacements. Compare setup suggestions,
settings proposals, strategy review and private log triage separately against their
Anthropic Sonnet defaults. Retain the current approved route as a reversible control.
Never duplicate real prompts to compare providers. Use synthetic fixtures first.

| API model | Standard USD per million fresh input / output tokens | Intended use and constraint |
|---|---:|---|
| [gpt-6-luna](https://developers.openai.com/api/docs/models/gpt-6-luna) | 0.10 / 0.50 | Narrow classification. Chat Completions tools require reasoning effort `none`. |
| [gpt-6.1-terra](https://developers.openai.com/api/docs/models/gpt-6.1-terra) | 1 / 5 | Low-effort conversation and help. Function tools require Responses. |
| [gpt-6.2-sol](https://developers.openai.com/api/docs/models/gpt-6.2-sol) | 2 / 10 | Grounded BTD6, complex help and narration. Start low. Effort `none` is invalid. |
| [gpt-6.3-astra](https://developers.openai.com/api/docs/models/gpt-6.3-astra) | 8 / 40 | Explicitly approved operator evaluations only. Never an automatic escalation. |

[Pricing snapshot](https://developers.openai.com/api/docs/pricing), 27 December 2026.
These are short-context text examples. Verify availability, endpoint, prices, long-context
multipliers, caching, reasoning, tool fees and image units before use. Cloudflare generation
keeps its own limits. Do not move image generation or replace dedicated moderation here.

### Reproduce the forecast

For each of the first three rows multiply input and output by their respective rates,
divide by one million, then multiply by cycle days / 4 and a traffic factor. Treat all input
as fresh and output length as unchanged for this illustration. Add a **single** illustrative
$12 allowance covering all other usage, including other projects. At runtime this amount
must be configured or reconciled, never assumed. Do not include an outside expense twice.

| Mix at observed volume | 28 days | 31 days |
|---|---:|---:|
| Terra general, Sol BTD6 and narration | $59.07 | $64.11 |
| Same, promoting 80% of general token volume to Sol | $71.66 | $78.05 |
| Sol across the three rows | $74.80 | $81.53 |
| Astra across the three rows (comparison only) | $263.21 | $290.12 |

Start with the first mix in a pilot. The second row describes affordability, not a random
routing percentage. Cache reuse could reduce cost. Larger reasoning outputs, repeated
tools and growth could raise it. Re-estimate after seven normal days using cost per
successful answer, total calls per answer, p50/p95 latency, refusal rate, retries,
grounding and human-rated usefulness. Keep an existing route when a candidate fails.

## 3. Implementation order and ownership

Deliver small dependent changes on a complete checkout. Read architecture, ownership,
runtime and migration contracts first. Update the existing owners below. Do not add a
parallel router, new user-facing command family or separate background billing service.

### A. Inventory, model compatibility and retirement

- Inventory all task routes, SDK entry points, direct HTTP calls, deployment overrides,
  persisted guild models, aliases, defaults, fixtures and operator docs. Record an explicit
  disposition for every retired reference. Preserve historical rates for old usage.
- Extend `disbot/core/runtime/ai/routing.py` with typed model capabilities and supported
  task mappings. Resolve once with the gateway. Preserve existing explicit pins, guild
  opt-outs, tool restrictions and deterministic choices. If a pinned model is retired,
  show the proposed same-provider replacement and a repair path. Do not silently rewrite
  guild data or send it to a new vendor. Unsupported combinations fail before dispatch.
- Trace `disbot/config.py`, `disbot/services/setup_ai_advisor.py`, and the forced routes
  in `disbot/core/runtime/ai/image_fights.py` and `image_people.py`. Cover the dated alias,
  task defaults and provider-fault fallback. Use shared model metadata even for required
  safety checks. Retain dedicated safety paths and block unsafe output on uncertainty.
- In `disbot/core/runtime/ai/providers/openai_provider.py`, add a Responses transport
  behind the current provider interface. Keep compatible Chat Completions paths. Validate
  the pinned SDK before changing dependencies. Map output caps, reasoning, structured
  output, images, tool call IDs, results, errors and token usage for each transport.
  Preserve refusal semantics, timeout, cancellation, redaction and privacy settings.
  Disable provider-side storage where supported. Do not introduce hosted conversation
  state, provider tools, or persistent reasoning.
- Keep the existing tool registry, orchestration policy, allowed toolsets, loop and result
  bounds. Test multiple tool requests, duplicate IDs, malformed arguments and the terminal
  no-tools hop. No automatic replay of executed actions. Synthetic parity tests precede
  routing changes. Prioritize a releasable retirement fix even if adaptive routing takes longer.

### B. Price and reserve each paid attempt

- Use one versioned price catalogue for pre-call bounds, post-call settlement and the
  estimate in `disbot/services/usage_service.py`. Record currency, units, effective
  version and whether cost is observed, estimated or unresolved. Keep unknown prices
  unknown. Never treat missing data as a zero-cost model. Include all billable input,
  output including reasoning, cache reads and writes, image and tool charges. Avoid
  double counting fields already included in provider totals. Bound long prompts and output.
- Follow the storage and locking patterns in `disbot/utils/db/ai_image_usage.py` and
  migrations 125 and 127. Keep image neurons distinct from currency. The asynchronous
  usage writer and its 30-day retention cannot enforce a concurrent spending limit.
  Use an additive migration at the next free number, typed database access, ownership
  registration and a runtime service for durable grant periods, reservations, immutable
  attempt identity and settlement. No direct SQL in views, cogs or provider adapters.
  Keep open liabilities through restarts, retention cleanup, backup and restore.
- Separate a configured grant from aspirational renewal. Use an opaque scope, verified
  amount, UTC start and exclusive expiry, current balance watermark, observation time,
  price version, external allowance and freshness policy. Never derive funding from
  calendar months, a subscription name, or a hard-coded renewal day. No dashboard
  scraping, account credentials or billing-admin key in the bot. Start with a trusted
  operator snapshot and fail closed for newly budgeted calls if absent, stale or invalid.

### C. Deterministic admission under concurrency

Use integer millionths of USD. Round the usable grant down and each upper bound up.
For a verified promotional grant G, the spending ceiling is floor(4G / 5). Protect
G minus that ceiling. One consistent accounting approach follows.

1. At a provider watermark, derive already-consumed promotional credit from G minus the
   verified remaining promotional balance. Distinguish consumption, revocation and expiry.
   Reconcile which locally settled attempts this snapshot covers. Do not erase concurrent
   holds or assume that a delayed snapshot includes a particular request.
2. Start from the smaller of the remaining verified balance and G, subtract the protected
   reserve, settled costs absent from the watermark, open and uncertain holds, and only
   the **unspent** external allocation. Clamp headroom to zero. If sequencing is ambiguous,
   keep the liability or pause. Old or repeated snapshots must never create capacity.
3. Example in whole dollars: a 100 grant with 90 remaining, 3 of newer settled costs,
   4 held and 5 still earmarked elsewhere leaves 58 for new calls. A 6 settlement already
   reflected in the 90 is not subtracted again. At 20 remaining, admit no new paid calls.
4. Lock the shared funding scope before guild or actor limits in a fixed order. Validate
   period, policy and remaining headroom in the transaction. Atomically reserve the
   maximum possible cost for exactly one provider attempt. No network I/O under the lock.
   A reused attempt identity cannot dispatch twice. Distinct tool hops, retries and
   fallbacks each need a new reservation. Disable hidden SDK retries or account for them.
5. Immediately before network submission revalidate time, actor, audience, provider and
   setup consent after the last asynchronous read. If blocked before submission, release
   the hold. After uncertain submission keep it pending. Settle known usage once, release
   only verified excess and retain the price version. Late results settle against the
   original period. On overrun record the full liability, stop upgrades and alert privately.
   Missing usage, cancellation after submission, crash and timeout require reconciliation.
6. Only a new verified grant opens the next period. Do not roll over capacity or silently
   use purchased credit. Other clients can spend directly. A bot-local limit cannot
   guarantee an organization-wide floor without controlled outside usage. Show this
   limitation and stop optional dispatch when the shared position is unknown.

### D. Route by quality, permissions and pace

Use `disbot/core/runtime/ai/gateway.py`, `routing.py`, existing guild policy and
`disbot/services/ai_orchestration_policy.py`. Explicitly test the current order of
task settings, guild overlay, forced routes, safety exceptions and fallback. Never broaden
a user's authority, tool access, approved audience or provider consent to improve quality.
Keep setup preview single-use and bound to the reviewed inputs. If an asynchronous
reservation invalidates approval, refuse and require a fresh preview.

- Prefer an accurate local answer. Otherwise classify complexity from known task and
  context without a paid classifier. Choose the highest useful compatible candidate
  that satisfies latency, policy, remaining cost and pacing. Stable inputs and policy
  versions should give the same result. No random upgrades.
- Forecast remaining cost by task from representative usage, actual days left and
  measured cost per completed answer. Start conservatively when sparse. Use separate
  promotion and demotion thresholds with a cooldown to avoid flapping. Hard admission
  always overrides a forecast. Test a traffic spike, abrupt quiet and end-of-cycle rush.
- Remove optional evaluations first, then step eligible Sol work down to Terra, then Luna
  or deterministic help. A budget denial is not a provider fault. No paid cross-provider
  escape, no weakened safety check, and no retry of an already committed action.
  Keep Anthropic available for explicit rollback within existing policy and authorization.

### E. Make the outcome visible

Extend `disbot/core/runtime/usage.py`, `disbot/services/usage_writer.py` and the existing
private usage and monitor views. Distinguish task, provider attempt, success, actual
usage, reservation and uncertain cost. Link attempts to tasks using opaque identifiers.
Expose grant freshness, expiry, reserve, remaining room, projected spend, current mix,
coverage, denied attempts and reconciliation backlog to the platform owner only.
Use bounded reason codes. Protect all navigation, stale panels and exports. Guild staff
and members receive only their allowed scope and a useful local alternative. Never log
prompts, tool payloads, private names, billing records, credentials or message content.

## 4. Verification and rollout gates

| Boundary | Required evidence |
|---|---|
| Routing and adapters | Extend `tests/unit/runtime/ai/test_openai_provider.py`, `test_gateway.py`, `test_gateway_overlay_guild_policy.py` and `test_safety_and_routing.py`. Exercise all tasks, both transports, strict schemas, tools, caps, old pins and invalid combinations without network. |
| Setup and media | Extend setup advisor and gateway tests, fight and portrait fixtures and private delivery checks. Cover English/Dutch, expired consent, role loss during a hold, revoked visibility, malformed responses, unsupported images and timeouts. |
| Accounting | Real isolated PostgreSQL with two independent connections competing for the last affordable request. Prove one admission, duplicate and out-of-order settlement safety, unknown liability retention, restart, exact boundaries, stale snapshots, 28–31 day cycles, external use and additive migration replay. |
| Monitoring | Reconcile attempts against scripted provider totals. Test disabled AI, unpriced models, telemetry failure, worker restart, private owner access and refusal after privilege loss. Verify the meter cannot itself trigger a paid call. |
| Release | Run pinned Python 3.10 checks, full quality, strict architecture, PostgreSQL, documentation and session gates, and CI on the exact final head. Separate skipped checks from passed checks. No live charges, deployments or guild changes in cloud implementation. |

**Release order.** Ship compatibility first after review. Introduce accounting in shadow
mode, with no second model request. Compare against provider figures. Require a verified
period and reconciliation before enforcing or expanding model use. Shadow mode supplies
no spending guarantee. Keep new routes disabled outside an explicit pilot. After separate
owner approval, use Harbor QA only, compare synthetic tasks against Haiku, then test one
approved real route at a time. Verify current worker revision, effective settings and
private output independently. Do not use global overrides as a pilot. Expand only with
evidence of safe tool use, acceptable latency and useful answers within budget.

**Rollback.** Pause optional dispatch on any privacy failure, unbounded spend, safety
regression or missing accounting. Restore a known supported route under the original
consent or use local behavior. Preserve holds, history and schema. An old binary without
the guard must have paid routes disabled before rollback. Record exact head, checks,
effective flags, operator decisions and outstanding live proof in the session card.

## 5. Cloud continuation prompt

```text
Implement the SuperBot AI plan in the cloud. Start with menno420/fleet-manager boot,
router and SuperBot status, then menno420/superbot instructions, live state, claims,
session cards, open PRs and NEXT-TASKS. Read docs/planning/ai-routing-and-budget-2026-12-27.md
in full. Refresh main, verify deployed revision separately and claim a non-overlapping
branch. Follow sections 1–4, delivering tested code in reviewable draft PRs.

Audit every retiring route, build provider compatibility, share prices with the meter,
reserve and reconcile per attempt in PostgreSQL, then add deterministic routing and
owner-only diagnostics. Keep new routes and enforcement off by default. Preserve consent,
tenant isolation, tool permissions and manual controls. Test with synthetic fixtures,
fake providers and isolated PostgreSQL. Prove concurrent budget safety and safe rollback.
Run repository gates and check CI on each exact head. Update docs, claims and handoff
with evidence, outstanding risks and the next supervised Harbor pilot.

No local computer, secrets, paid requests, live Discord, production changes, merges,
auto-merge or deployments. Stop before activation and request separate owner approval.
```
