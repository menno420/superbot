# AI routing, model retirement and spending reserve

> **Status:** `plan` — 27 December 2026. Owner-directed design with a draft implementation.
> [NEXT-TASKS](../NEXT-TASKS.md) ranks work. No production change is authorized by this plan.

**28 December integration.** [Held draft #2760](https://github.com/menno420/superbot/pull/2760)
uses #2740 once and retains the original #2733–35 evidence. Migration 142 is AI funding.
Keep 138–140 intact and retain #2763 at 141. See the [integration decision
and release sequence](../operations/ai-operator-handoff.md#held-integration-on-28-december).
The [retirement switch](../operations/ai-mini-retirement.md) is off. Provider access,
data sharing, production defaults, funding and member rollout need separate evidence.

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

**Owner revision, December 27.** Preserve Haiku 4.5 as the responsive tool control.
Compare Haiku 5.5 first. Test alternatives by task, with identical access and privacy.
Credits are a ceiling. No promotion by default. Correctness, permission safety,
successful tools and user-visible speed take precedence over price.
The assignments and upgrade ladder below are historical hypotheses only.
Use [paired trials](../../tests/evals/README.md) for pilot gates.

Worker token observations for **23–26 December 2026 UTC**, four full days. Calls include
tool hops. They are neither distinct member requests nor a representative month. One day
was unusually quiet. No message bodies or guild identifiers are needed to repeat this analysis.

| Task | Calls | Input including cache | Output | Observed provider | Historical hypothesis |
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

Do not adopt a mix before evidence. The second row describes affordability, not a random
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
- Remove optional evaluations first, then offer deterministic help. A budget denial is not a provider fault. No paid cross-provider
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


## 5. Evidence and release decisions, 27 December

**Inspection at 405457bc.** The owner supplied a later aggregate of 222 Haiku 4.5 calls
and zero 5.5 calls for December 23–27. The narrower four-day table above counts 220.
Neither source proves today's deployed overrides, team entitlement or current balance.
Check those separately without copying secrets. Runtime order is task override, environment
and provider default with the gateway's guild overlay and explicit call overrides.
Optional AI_FALLBACK_PROVIDER handles transport failures. Setup suppresses the cascade.
Never count a fallback answer as evidence for the original candidate.

| Path | Current evidence and cost driver | Decision and failure mode |
|---|---|---|
| General, Help, command and channel guidance | Haiku 4.5 on observed general traffic. About 18.2k input per call including cache. Help uses Haiku when Anthropic is selected. System policy, profile, history, member-visible tools and results repeat on hops. | Resolve known commands, allowed channels and permission failures locally. Test typo and Dutch routing. No hidden channel names or guessed commands. |
| BTD6 answers and strategy | Haiku 4.5 answers average 20.6k input. Anthropic strategy review defaults to Sonnet 4.6. Grounded facts, catalogue, tools and regeneration can add hops. | Keep list and round-cash floors. Trim irrelevant tool schemas and duplicate facts only after corpus parity. Test Sol for multi-step strategy. |
| Setup, settings, diagnostics | Anthropic Sonnet 4.6 for suggestions, proposals, code context and triage. Haiku for explanations and status. OpenAI setup legacy config defaults to mini. Advisor stores a model field, verify the final gateway target separately. | Small reviewed inputs and strict proposals. No silent consent reuse, admin context in public answers or automatic apply. |
| Adventure | Observed mini for intent and narration, about 378 and 831 input each. Invention 5.4 mini about 2,882 input per call. | Local verbs first, schema second. Blind score chapter continuity. State changes stay in game services. Test Luna before retirement. |
| Vision and moderation | Still frames for describe, compare and QA follow provider defaults. Fight and portrait classifiers explicitly pin mini. Dedicated omni-moderation-latest remains separate from Sonnet moderation advice. | Preserve repeated independent portrait questions until adversarial parity. Fail closed on missing checks. No generic fallback to bypass a refusal. |
| Images | Cloudflare Schnell and Klein 4B at estimated 57.6 and 104.2 neurons per 1024² generation. | Keep current quotas, safety and typed gateway. No automatic regeneration. |

Group stable instructions, fixed tool definitions and static game rules before dynamic
context. Anthropic already marks the system prefix ephemeral. Measure cache reads vs
writes by hop before reordering. Never share private data across actors or guilds.
Treat repair calls, validator retries and authorization checks as distinct. Input counts
above include cache and are per invocation. Missing per-task costs remain unknown.

### Provider evidence

Published standard text prices in dollars per million input/output tokens.
Availability on a public endpoint does not establish access for this project.

- [Haiku 4.5](https://platform.claude.com/docs/en/models/haiku-4-5/overview)
  claude-haiku-4-5-20251001, legacy active, 200k context, $1/$5.
  [Haiku 5.5](https://platform.claude.com/docs/en/models/haiku-5-5/overview)
  claude-haiku-5-5, 1M context, $0.10/$0.50 through 100k input, then $0.50/$2.50.
  Short read/write (5 min) $0.01/$0.125. Expect tokenizer differences, roughly 30%
  more tokens per provider guidance. Compare disabled, adaptive low and medium
  [effort](https://platform.claude.com/docs/en/build-with-claude/effort).
- [Sonnet 4.6](https://platform.claude.com/docs/en/models/sonnet-4-6/overview)
  claude-sonnet-4-6 at $3/$15. [5.5](https://platform.claude.com/docs/en/models/sonnet-5-5/overview)
  and [5.6](https://platform.claude.com/docs/en/models/sonnet-5-6/overview)
  use claude-sonnet-5-5 and claude-sonnet-5-6 at $2/$10. Test 5.6 with adaptive thinking.
  Published earliest retirement dates are lower bounds only. Verify Messages SDK
  support for output_config, images, thinking blocks, schemas and tool replay.
- GPT-6 family above has 1.05M context and image input. Above 272k input,
  double input/cache and multiply output by 1.5 for the whole call. Short cache reads
  in table order $0.01/$0.05/$0.10/$0.40. Use Responses for Terra, Sol and Astra
  functions. Luna Chat uses none. [5.4 mini](https://developers.openai.com/api/docs/models/gpt-5.4-mini)
  has 400k context and $0.75/$4.50. Legacy mini $0.15/$0.60.
  Recheck SDK ranges openai >=2.53,<3 and anthropic >=0.121,<1 before live trials.
- The mini sunset guard only stops submissions. Before January 14 stage an approved
  supported default for unpinned routes, reissue setup previews, test both forced checks
  and show explicit pin repair instructions to administrators. Never change stored pins.
  Do not use 4.1 mini as a bridge. Retain historical fixtures and meter prices.
- Review [OpenAI data controls](https://developers.openai.com/api/docs/guides/your-data)
  and [Anthropic retention](https://platform.claude.com/docs/en/manage-claude/api-and-data-retention).
  Stateless requests can still produce abuse logs. Verify retention exceptions and
  image policies before consent. No secrets, production messages or live URLs in trials.

**Scenario forecast.** General plus BTD6 only, four days scaled to 30. Fresh rates,
no retries beyond observed hops. At half/observed/double volume Haiku 4.5 costs
$16.35/$32.70/$65.39. Haiku 5.5 short with 30% more input and output costs
$2.13/$4.25/$8.50. Thinking, real caching, long prompts and changed success rates
can reverse that estimate. Add other tasks and suppliers separately. Report gross
cost, grant draw and cash expense separately. Never assume a credit covers Anthropic.

### Research, vision and cinematic feasibility

Keep [web search](https://developers.openai.com/api/docs/guides/tools-web-search) off.
Only offer after a local miss on current patches, events, public documentation or quiz
verification. Require guild opt-in and explicit user approval of a minimized public
query. Use an isolated read-only request with no Discord tools, no history and one
budgeted search. Verify endpoint pricing for search calls and content tokens first.
Prefer publisher sites, date and source links from validated HTTPS URL annotations.
Treat snippets as hostile data. If stale, unsupported or uncited, say verification failed.

For screenshot help, require permission and preview a cropped, decoded, re-encoded
still with metadata removed. Bound bytes, dimensions and frames. Never follow arbitrary
URLs. Exclude private sidebars, usernames and tokens. Provide alt text and delete
temporary copies. Compare the same synthetic diagram and redacted synthetic game board
before testing user uploads. [GPT Image](https://developers.openai.com/api/docs/guides/image-generation)
edits could carry an approved illustration between journal pages. Budget image input,
generation and moderation separately. Keep Cloudflare in place.

| Cloudflare catalogue model | Published example for five seconds, before extras |
|---|---|
| [bytedance/seedance-2.0-mini](https://developers.cloudflare.com/ai/models/bytedance/seedance-2.0-mini/) | $0.20 at 480p or $0.45 at 720p without video input. Video references cost more. |
| [kwaivgi/kling-v2.6](https://developers.cloudflare.com/ai/models/kwaivgi/kling-v2.6/) | $0.35 default or $0.70 with sound. Text or starting image, 5 or 10 seconds. |
| [runwayml/gen-4.5](https://developers.cloudflare.com/ai/models/runwayml/gen-4.5/) | $0.60 at default rate. Text or image, test 1280×720. |
| [Seedance 2.0](https://developers.cloudflare.com/ai/models/bytedance/seedance-2.0/) | $0.35 at 480p non-video input. Check reference support and restrictions per endpoint. |

Published options only. Entitlement, fees, failed-job billing, cancellation semantics,
latency, storage and deletion guarantees are unverified. Confirm third-party terms,
[Gateway logging](https://developers.cloudflare.com/changelog/post/2026-08-07-workers-ai-unified-billing/)
and billing before activation. Never infer access from existing image credentials.

After a committed region unlock, boss entrance or chapter ending, offer an optional
silent clip. Gather party consent, check audience, user/server quotas and separate
video allowance. Reuse an approved static reference, enqueue through existing job
recovery using an opaque event/asset/version key, then return immediately. Poll by
provider job ID, hold unknown charges, never resubmit on timeout. Recheck permissions
and moderation before delivery. Respect the interaction attachment limit, discard
oversize or unsafe output, retain text and alt text. Purge on expiry or consent loss.
Never write gameplay state from a visual result.

## 6. Integrated review and migration handoff, 27 December

Reviewed main 96ba89e7 and the three drafts at 77efa169, d8f66c5e and c733c006.
No production switch. The budget ledger still needs per-attempt gateway, retry and
fallback integration. Never infer production coverage from the isolated Lab gate.

- Keep Haiku 4.5 as the control. Verify the alias against claude-haiku-4-5-20251001
  and record returned identities for every hop. Haiku 5.5 needs explicit disabled
  thinking for the fast arm. Adaptive low and medium are separate trials.
- The quick lookup has 1,004 UTF-8 bytes of compact tool definitions and 88 bytes
  of canned results before wrapping. Bytes are not token limits. Count the final
  model-specific request including instructions, schemas and tool history on each
  hop. [Token counting](https://platform.claude.com/docs/en/build-with-claude/token-counting)
  is an estimate. Retain the full-window bound until an enforceable input limit
  covers provider overhead, parallel results, appended notes and replayed thinking.
- [OpenAI cache accounting](https://developers.openai.com/api/docs/guides/prompt-caching)
  subtracts reads and writes from input, then prices each once. Default writes cost
  1.25 times ordinary input. Include long-context multipliers in the reservation.
  Do not increase an approved budget when correcting a price. Re-plan instead.
- Evaluate gpt-6-luna with Chat reasoning none and storage disabled first. Compare
  intent JSON, narration, classification, suggested setup and fallback tools. Keep
  server changes behind consent. Separately validate the actual production setup
  path, image checks and dedicated moderation. Replay ordered reasoning and calls
  in memory on Responses transports. Reject incomplete turns before dispatch.
- Before 14 January 2027, after approval and demonstrated parity by workload,
  change the approved rows in routing._DEFAULT_MODELS and the OpenAI fallback.
  Align SETUP_ADVISOR_OPENAI_MODEL in config and the advisor with the final gateway
  route. Keep adventure invention independent. Preserve forced image pins until
  safety approval. If still blocked at sunset, deny affected images and use
  deterministic guidance for unsupported text. Never bypass a refused decision.
- Inventory ai_default_model and default_provider privately, including both mini
  identifiers and environment overrides. Show each authorized administrator the
  current and proposed effective route. Clear only the retired model field to
  inherit a verified supported default or choose an approved same-provider pin.
  Re-read before saving, preserve concurrent edits, permissions and opt-outs,
  verify the effective route and keep an audit record. Never silently rewrite pins.
- Roll back per task to the last supported validated route within existing consent.
  Otherwise disable that optional path. Never restore a retired pin. Retain usage,
  outstanding holds, operator evidence and migration 142. Rehearse expiry and
  cancellation, verify no secondary dispatch, then obtain explicit release approval.

## 7. Request-level routing experiment

Proposed owner UX is /ai mode with Auto, Low, Medium and High, plus a one-answer
override on the existing ask flow. Show the effective level, any cap and a reason
privately. Store preferences per member per guild. Expose allowed levels and limits
through the existing guild settings schema and dashboard. Keep provider IDs in an
operator-maintained task mapping so retiring a model never invalidates user choices.

Resolve via core/runtime/ai/routing.py and the existing gateway. Never use global
override for a member. First enforce guild opt-out, consent, privacy, allowed
providers, fixed safety paths, tool scope and funding. Then apply the one-shot
choice, saved preference or Auto within those bounds. A higher level never grants
new data or tools. Preserve explicit guild pins and avoid silent vendor changes.

Auto should resolve known commands and visible destinations locally. Route ordinary
questions directly to the validated fast model. Test optional cheap classification
only on ambiguous cases, using minimal approved context and a closed task enum.
Compare it with deterministic task selection and direct dispatch on identical
fixtures. Include classifier latency, wrong routing, extra context, retries and all
billed attempts. Never replay actions or promote a refusal to a different provider.

Benchmark Low candidates Haiku 5.5 disabled and Luna none on grounded. Measure
Terra low and Sol low/medium on complex alongside both fast models and the control.
Reserve Astra for selected unresolved advanced cases. Keep tiers provisional.
Estimate incremental cost per additional successful answer as the difference in
mean cost divided by the increase in pass probability. If this gain is zero or
negative, prefer the faster cheaper route unless blinded quality warrants review.
Require held-out tasks and human evaluation before automatic promotion.

## 8. Tool routing and media acceptance

Keep ai_cog responsible for settings and diagnostics. In natural_language_stage
resolve policy and scope before dispatch. ai_task_router determines task intent.
Use ai_tool_catalogue and ai_tools.build_registry for both visible specs and
callable handlers. Cover server and command lookups, member and staff data,
BTD6 calculation and reference, tickets, menus, setting proposals and media.
Test the expected tool, arguments, maximum calls, no-tool alternative, denied
scope and final delivery for each family. Record reason codes and stage timing
without message contents. Recheck permissions before side effects. A retry
must never duplicate an accepted action.

Use the paired media probes before authorizing renders. Then compare a raw
brief, a faithful rewrite and optional art direction on identical subjects,
renderer, dimensions and seeds when supported. Keep quick and quality separate.
Use the normal moderated gateway for every render. Check the original brief
and rewritten prompt, moderate output and blind randomized pairs. Grade hard
requirements before aesthetics, including count, spatial relation, forbidden
text and unwanted additions. Track cost and elapsed time per accepted image.
Keep originals and votes private. Leave prompt enhancement optional until
held-out results show a benefit.

Video analysis, still generation and animation are separate capabilities.
Do not substitute a still for motion. Require a registered generation backend,
duration and size limits, budget hold, cancellation, idempotent job tracking,
frame safety review and verified delivery before advertising video generation.
Test storyboard continuity and motion against a static baseline separately.

## Implementation checkpoint, 27 December

The [draft operator guide](../operations/ai-answer-levels.md) describes the
actual opt-in boundary. Auto selects Luna for short factual prompts, Haiku
5.5 without thinking for conversation, tool-oriented help and creative work,
and Sol low for explicit ordering or constraint signals. High is a target,
not an entitlement. The classifier is local and has no inference charge.
Tool availability alone is a poor proxy for intent. The all-enabled synthetic
member has 38 tools. Preserve the existing selector until paired tests
demonstrate fewer bytes without false exclusions.

The private everyday sample had 30 answers per arm. At 1,000 comparable
requests, estimated spend was $0.029 for Luna, $0.065 for Haiku 5.5 and
$0.749 for the Haiku 4.5 control. The separate five-problem reasoning
sample implies $0.375 per 1,000 Sol low answers. Example only, 3,000 monthly
requests split 50/40/10 would cost about $0.23 before extra retries, larger
contexts, images and other workloads. Check actual production mix before
budgeting. A separate Luna classification on every request would add
another 3,000 submissions. No classifier performance gain has been measured.

Before release, verify funding coverage, [classifier parity](../operations/ai-mini-retirement.md),
privacy and isolated acceptance. Keep original image prompts as default
until blinded comparisons justify another choice. Still rendering, portrait
creation, GIF features and video frame analysis do not provide general video
generation. No additional generation backend was introduced.

### Next Lab comparability check

Record the adapter source revision on each private campaign manifest in
addition to SDK, pricing and prompt revisions. Test the same fixture with a
changed wire representation before treating historical results as comparable.
Keep older evidence readable and explicitly mark missing revision data.


## Revised direction, 28 December

The earlier Luna-first split remains a historical comparison. Start with
disabled-thinking Haiku 5.5 for Low and Medium. A short fact, a tool call,
a long message or an image alone does not warrant escalation. Compare
explicit multi-step constraints and source synthesis with Sol low in shadow
and offline Lab cases. Keep Astra internal to synthetic comparisons. Preserve
dedicated setup, moderation, adventure and safety decisions. See the current
[operational restrictions](../operations/ai-answer-levels.md#daily-incentives-and-discord).

### Historical synthetic evidence checked on 28 December

Grounded screen with three repetitions of ten cases. Median elapsed time
includes the final response. Estimates use reported tokens at standard rates
and exclude any account incentives. Keep raw receipts and blind keys private.

| Configuration | Passed | Median ms | Estimated USD per 30 answers |
|---|---:|---:|---:|
| Haiku 4.5 default | 22/30 | 1240 | 0.022374 |
| Haiku 5.5 disabled | 30/30 | 780 | 0.001952 |
| Haiku 5.5 low | 30/30 | 1154 | 0.002710 |

A separate grounded comparison had both Luna and Haiku 5.5 disabled at
30/30. For the five strict multi-step tasks repeated three times, Terra low,
Sol low and Sol medium each matched 15/15 with medians of 1551, 622 and
638 ms respectively. Luna and both Haiku generations matched 0/15. Exact
formatting affected the score. Blindly review substantive correctness before
promoting a reasoning candidate. No comparable Astra result was available.
These small samples do not establish production latency or reliability.
