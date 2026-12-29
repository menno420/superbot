# Operating SuperBot AI across sessions

> **Status:** `reference` · evidence from 27 December 2026. Recheck the running revision before acting.

Use this when an answer comes from the wrong model, a test costs less than expected,
or one session can reach a control that another cannot. Keep the [AI configuration
contract](../ai-config-ownership.md) authoritative for reads and writes. Keep account
identifiers, balances, private prompts, credentials, trial bytes and blind keys out of Git.

## Establish what is actually running

1. Read Fleet Manager's router and SuperBot entry briefly. In SuperBot read the
   [orientation](../AGENT_ORIENTATION.md), [live state](../current-state.md),
   [queue](../NEXT-TASKS.md), claims, recent cards and open PRs. Check both agents'
   work before editing. Treat historical project names and handoffs as clues.
2. Record the session host, selected workspace, Git root, branch, dirty files,
   local HEAD and tree, remote base and PR head. A parent holding several clones
   is not a checkout. A matching tree proves identical tracked content only.
   On 27 December the Windows mirror had different history. Never push that
   history over the remote branch. Use a fresh checkout or the GitHub connector
   with the expected parent, then compare the resulting tree and CI head.
3. In Railway identify the project by source repo, environment, service and
   deployed commit. The project appeared as `superbot-production`, production
   service `worker`. Older notes say `reliable-grace`. Check the latest successful
   deployment and any newer pending one. A successful build alone does not prove
   readiness, correct routing or a working Discord interaction.
4. Distinguish **on main**, **deployed**, **enabled for this server**, **observed
   live** and **proposed** in the handoff. A merge touching runtime files can restart
   the worker and interrupt another session's buttons. Coordinate first.

## Where to inspect and change a setting

| Scope | Read first | Change path and verification |
|---|---|---|
| Discord server | As authorized staff, start with `!ai status`, `!ai readiness`, `!ai routing`, `!ai policy` and `!ai why-no-response`. Check the specific channel, member and role. | Use `!ai settings` or the supported dashboard control. Record the previous selection, change one setting, reopen both surfaces and verify the effective route. Test through SuperBot first. |
| Server policy implementation | Inspect `AIConfigSnapshot`, the policy resolver and typed guild, role, category and channel rows. Compare projected settings for drift. | Use `services.ai_policy_mutation`, `ai_orchestration_mutation` and `ai_instruction_mutation` for their respective domains. Preserve unchanged fields. Clearing a value may expose an inherited pin. Never repair by writing both representations manually. |
| Worker-wide AI | Read `disbot/core/runtime/ai/feature_flags.py`, `routing.py`, `gateway.py` and [the variable inventory](env-vars.md). Search dynamic names separately. | After authorization use the correct Railway service's Variables panel or authorized variable tool. Review staged changes for unrelated edits, apply only the agreed delta, verify deployment, readiness and actual behavior. Restore the previous value or absence through the same control if needed. |
| OpenAI | In the API platform verify organization, project, model access under Limits, Usage, Spend, Billing → Credit grants and Data controls → Sharing. | Project model access, organization sharing and grants are separate controls. Confirm the live key's project by authorized metadata. A model listed in code does not grant API access. Recheck scope and consent before any change. |
| Anthropic | In Claude Platform check the API organization, workspace, API usage, billing, limits and model availability. | Verify the workspace associated with the worker credential. A Claude chat subscription or local Claude Code login does not demonstrate bot credit. Review the [provider rates](https://platform.claude.com/docs/en/about-claude/pricing) and actual cache tiers. |
| Cloudflare | In the correct account check Workers AI usage, current plan and remaining UTC-day allocation across projects. Compare [image rules](ai-image-generation.md) and [usage](usage-meter.md). | The renderer uses scoped Cloudflare credentials. OpenAI moderation is a separate dependency. Review member, guild, source, daily and monthly limits before changing any allowance. No automatic top-up, fallback purchase or quota workaround. |

### Privacy and evaluation access

- Verify the member's own private controls under My SuperBot → Privacy & Data
  in the correct server. Reopen after saving and check another account cannot
  act for them. The answer-level control belongs to the candidate below.
  A public mention is visible even if preferences are private.
- For setup, separate permission to configure the server, preview of eligible
  public structure, consent at submission and confirmation of each change.
  Recheck revocation before dispatch. The [gateway](../../disbot/core/runtime/ai/gateway.py)
  can refuse setup without current consent. Provider sharing is a separate decision.
- For AI Lab compare the existing harness and workflow at the same commit.
  Record Python, isolated database, outbound access and provider project separately.
  Run synthetic offline cases without production credentials. An authenticated
  browser does not give a CLI, GitHub runner or Railway worker the same access.
  On failure identify the layer (tool absent, login, wrong project, DNS, scope,
  quota or model permission). Report sanitized status only. Stop before a paid probe.

### Access differs by session

- **Codex / ChatGPT Work.** This review used GitHub for reads, guarded branch
  updates and Actions logs, Railway for deployment records and variable **names**,
  and authenticated Chrome for provider consoles. The shell failed DNS for
  GitHub and all three providers while those independent paths worked. This
  isolates a shell limitation. It does not diagnose a broken laptop or bad keys.
- **Claude Code.** Inspect the current tool inventory, project trust and permissions.
  Where available, use authenticated GitHub tooling and the repository's
  [Railway procedures](production-deployment.md). The existing
  `scripts/hermes/railway_vars.py list` masks values. Inspect its target and
  credential scope first. Avoid reveal mode, secret-bearing command arguments,
  raw variable dumps and copying tokens between agents. Confirm the tool is
  actually usable in this session. Claude access was not exercised in this review.
- **Either agent.** Check login, read access, write capability and owner authorization
  separately. A connector can be read-only or return names alone. A name proves
  neither its value nor that credentials work. Use an approved secret manager or
  owner entry for credentials. Do not route around a sandbox via browser scripting,
  a production worker or a second bot process. A safe network check needs no inference.
  If access is missing, record the exact failed operation and continue offline work.

## Trace one answer before changing defaults

Start with `AI_ENABLED` and `AI_TASK_<TASK>_ENABLED`. Check server policy,
mention and channel restrictions, permissions, available tools and specific
consent or safety gates. Task routing considers in-process overrides, then
`AI_ROUTING_<TASK>` (deprecated), then the tier variable `AI_ROUTING_QUICK` or
`AI_ROUTING_SMART`, then the tier default
([tiers](../ai-config-ownership.md)). Inspect the gateway's server overrides too.
On 27 December Railway listed `AI_ROUTING_GENERAL_NL_ANSWER` and
`AI_ROUTING_BTD6_ANSWER`. Their values were not verified. Nonempty pins can
prevent automatic selection. Do not clear them just to make a test pass.

Use the owner's private `/ai usage` report for attempts, outcomes and scope.
Compare proposed route, selected target, submitted model, tool hops, refusal,
funding decision and final Discord delivery. Record missing evidence explicitly.
Count a retry or tool continuation as another possible submission. A refusal
must terminate that path. Keep deterministic answers local.

## What the AI review established

[Draft #2740](https://github.com/menno420/superbot/pull/2740) at
`439d8179ba4ba6955a1db5195fd556ab0a8d9db1` integrated #2733–2735 and #2741.
Do not merge the source drafts separately. [CI](https://github.com/menno420/superbot/actions/runs/52155963703)
reported 18,815 passed, 237 skipped, two expected failures and 71 PostgreSQL
checks. #2743 and #2744 landed afterwards. **Migration collision:** this draft's
funding SQL and the merged filter settings both use 138. History uses 139 and its merged repair uses 140 (#2747).
The [loader](../../disbot/utils/db/migrations.py) rejects duplicate versions.
Keep applied versions intact. Renumber only the unpublished funding migration
after checking latest main and parallel PRs. Update tests, both candidate guides
and rollback references. Exercise a clean database and an upgrade from deployed
history, including repeat startup. Reconcile current main, preserve every telemetry
row, regenerate setting names and environment references, and retest navigation
before relying on the earlier green run.

- **Routing experiment.** Low uses Luna without reasoning, Medium uses Haiku
  5.5 with thinking disabled, High uses Sol low with Terra low as an alternative.
  Prior synthetic everyday trials gave Luna and Haiku 30/30 each. Haiku reached
  its first tool sooner. Sol and Terra met the exact format on 15/15 complex
  trials each, only five distinct problems. Distinguish formatting from reasoning.
  A separate 18-question offline spot check matched 16 intended tiers and missed
  two implicit multi-step tasks. These samples do not establish a universal winner.
- **Scope.** In the draft, shadow observes without an extra call. An active guild
  needs a compatible route and funding. An Auto server ceiling keeps standard
  routing. Member Auto clears the saved choice, retaining audit history.
  Verify export, deletion and retention. A direct text mention such as
  `@SuperBot [ai:low] What is XP?` is visible in chat and lasts one answer.
  Dedicated safety, setup, adventure and media policies remain distinct.
- **Funding.** Read the draft's `docs/operations/ai-answer-levels.md` before
  the funding migration (138 in the historical draft only). Either funding period variable, even blank, gates both text
  adapters across the worker. Unsupported media or model pricing may deny.
  Preserve uncertain holds until receipts reconcile. Never release by age.
  The guild list cannot isolate adapter changes or ordinary OpenAI defaults.
  Image reservations, moderation, paid exceptions and Lab trials need separate
  accounting. Keep at least 20% of each verified promotional grant and the
  owner's private Claude reserve, after other commitments. No paid fallback.
- **Retirement.** [OpenAI's schedule](https://developers.openai.com/api/docs/deprecations)
  lists 14 January 2027 for GPT-4o mini and its dated snapshot. Ordinary unpinned
  OpenAI paths move to Luna in the draft. The fantasy fight and invented portrait
  exceptions remain on mini pending paired safety evidence. Read the draft's
  `docs/operations/ai-mini-retirement.md`. Without parity, close those exceptions
  before shutdown. Never roll back to unguarded retired calls.

## Reconcile a zero bill

Match UTC period, organization and project first. In Usage → Responses and Chat
Completions, filter to the tested models, group by service tier and compare
requests and input/output tokens with the private receipts. Then inspect Spend
by project, model and line item, and finally the grant balances and expiry.
On 27 December **all 96 calls and 16,023 tokens** for Luna, Terra and Sol were
on the data-sharing incentive tier. That explains the unchanged grants for
these tests. A list-price estimate is not a debit.

Input/output sharing was enabled across all projects in the inspected organization.
Eligible content may be used for training. The live key's project was not verified.
[Provider guidance](https://help.openai.com/en/articles/10306912-sharing-feedback-evals-and-api-data-with-openai)
explains the incentive. Proposed boundary pending owner decision: use synthetic
fixtures in sharing-enabled tests and exclude real member traffic from sharing.
Check project scope before changing organization-wide settings. Never assume
future calls qualify or rely on free tokens as a hard cap.

## Close the loop

Use the existing [evaluation harness](../../tests/evals/README.md). Run offline
smoke first. For live work present exact inputs, model settings, quota impact,
unsettled costs and maximum charge for each campaign before seeking approval.
The six-boat-image pilot was **not run**. Use normal moderation, verified
remaining quota, independent repetitions and private blinded voting. No default
rewrite is justified yet.

Before closing, compare the remote head with current main and the deployed SHA.
Record what was tested offline, what a member actually saw, what remains blocked,
how to reverse the change and who owns the next check. Update the session card
and telemetry, release only your claims, and avoid declaring acceptance from CI alone.


## Everyday Anthropic rollout, 28 December

The candidate changes Anthropic defaults only for general chat, Help, BTD6 answers
and Project Moon. It leaves independent setup, video, adventure, moderation and
image classifiers in place. A matching provider-only server choice preserves a
task model pin. A valid explicit server model still wins. Check actual routes
before and after release. Never clear a pin to force the rollout.

[Haiku 5.5](https://platform.claude.com/docs/en/models/haiku-5-5/overview)
uses non-streaming Messages, explicit disabled thinking on every hop and the
existing ephemeral system cache. A refusal, incomplete reply, wrong identity
or invalid tool batch ends the turn. No vendor retry for member traffic on
this model. Compare provider receipts with Usage Meter by individual submission.
[Standard rates](https://platform.claude.com/docs/en/about-claude/pricing)
per million fresh/read/5-minute write/output tokens are $0.10/0.01/0.125/0.50
through 100,000 input including cache, then $0.50/0.05/0.625/2.50 for the
whole call. Unknown or incomplete receipts do not prove zero spend.

After green checks and owner authorization, wait for the other QA operator to
finish. Record the current successful worker, deploy once, confirm boot and
Discord readiness. Use synthetic Dutch and English chat, Help, one grounded
tool, an unauthorized request and an image agreed with the image owner.
Verify pins, no repeated calls after refusal, private delivery and the provider
model on every hop. Pause on an unexpected model, access, cost or error.
With approval revert the release or restore previously recorded task pins
(Claude Haiku 4.5 snapshot claude-haiku-4-5-20251001 for former Haiku defaults).
Project Moon previously inherited Sonnet. Check readiness and the same prompts
again. No migration or experimental funding switch is required.
