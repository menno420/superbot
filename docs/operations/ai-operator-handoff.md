# Operating SuperBot AI across sessions

> **Status:** `reference` · evidence from 27–28 December 2026. Recheck the running revision before acting.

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
`AI_ROUTING_<TASK>`, then defaults. Inspect the gateway's server overrides too.
On 27 December Railway listed `AI_ROUTING_GENERAL_NL_ANSWER` and
`AI_ROUTING_BTD6_ANSWER`. Their values were not verified. Nonempty pins can
prevent automatic selection. Do not clear them just to make a test pass.

Use the owner's private `/ai usage` report for attempts, outcomes and scope.
Compare proposed route, selected target, submitted model, tool hops, refusal,
funding decision and final Discord delivery. Record missing evidence explicitly.
Count a retry or tool continuation as another possible submission. A refusal
must terminate that path. Keep deterministic answers local.

## Held integration on 28 December

[Review #2760](https://github.com/menno420/superbot/pull/2760) against main.
The release hold covers the combined runtime and Lab. Review the final CI head
and [cloud test record](../../.sessions/2026-12-28-ai-reconcile.md). No deployed
revision, key permissions, current balances or guild pins were read in this run.

| Original | Relationship to the candidate |
|---|---|
| #2733 `77efa169` | Provider guard, stateless protocol and retirement tests. |
| #2734 `d8f66c5e` | PostgreSQL attempts and integer pricing. Unpublished 138 becomes 142. |
| #2735 `c733c006` | Paired campaign on the existing harness. Requires shared pricing and providers. |
| #2740 `439d8179` | Includes snapshots of the above via `2df5f0c4` and subsequent fixes. Separate commit ancestry. Preserved as a parent of #2760. |

All four source drafts were open and conflicting. No inline threads or review
submissions were returned. Preserve their cards and commits. Do not merge any
of them separately. The integration keeps both PostgreSQL CI lanes, the filter
and History schema at 138–140, and the merged History and matching fixes
from #2761 and #2762. [Owner coordination](https://github.com/menno420/superbot/pull/2760#issuecomment-8135383444)
assigns 141 to #2763 word lists and 142 to AI funding. This supersedes
the initial draft numbering. Land word lists first. Never deploy the
earlier AI SQL at 141 or edit a migration already applied. On an unexpected
version or table mismatch, suspend rollout and investigate before startup.
Recheck migration owners, tests, exports and every telemetry row on the exact
base before landing. Do not interrupt supervised acceptance.

### Independent findings and release order

1. **Review the held code.** Provider review corrected Responses image input,
   encrypted continuation and forced-tool validation. Routing review stopped
   retries of ambiguous submissions, masked tool errors and preserved pins.
   Accounting review added per-event, actor and guild caps, late-debit coverage
   and separation of admission from metered calls. Lab review corrected arm
   ordering, repeated control disclosure, unpriced vision and changed receipts.
   [Offline Lab procedures](../../tests/evals/README.md#ai-lab-campaigns-owner-supervised-separate-from-legacy-paid-commands)
   retain Haiku 4.5 as the last measured general control. Verify the current
   production route before treating it as today's control. No paid workflow.
2. **Before January 14**, verify each project, data-sharing scope, pin and
   capability. Separately approve exact synthetic spend and blind comparisons.
   [Retirement guide](ai-mini-retirement.md) covers every affected family.
   Without classifier parity, close the two exceptions. If funding or member
   work delays the release, seek separate authorization for a guard and
   compatibility subset from this head. Do not merge an old draft as a shortcut.
3. **Runtime approval is separate.** Once gaps in the [funding and level
   guide](ai-answer-levels.md) are cleared or excluded from the release, obtain
   owner approval for the specific diff, coordinate an idle worker window on
   the active PRs and recheck final CI. Land only the approved candidate.
   Verify deployment, one healthy worker, database versions, panel and error
   rates before any activation. A deployment alone must leave defaults,
   funding and member experiments unchanged.
4. **Activation needs its own decisions.** Validate an isolated, credential-
   separated pilot, then approve supported OpenAI defaults independently of
   any funded rollout. Keep guild and task choices. Require a verified period
   and privacy review before activating member traffic or another vendor.
   Shadow first, then one authorized guild. Compare owner, ordinary member and
   revoked access, settings parity, export/erasure and restart recovery.
5. **Rollback** by suspending affected requests, retaining the guard and
   preserving all attempt rows. Restore only supported approved routes.
   Disable optional experiments and reconcile outstanding charges. Never
   remove a funding gate to bypass a denial or downgrade to unguarded code.

## What the AI review established

Historical evidence for #2740 follows. For #2760 use the sequence above.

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


## Subsequent supervised review

The independent [Haiku candidate](https://github.com/menno420/superbot/pull/2768)
carries the ordinary Anthropic default and tier-aware Usage Meter changes.
The held [#2770](https://github.com/menno420/superbot/pull/2770) includes
the released visual controls, Haiku baseline and #2769 screenshot routing.
See the [acceptance record](../../.sessions/2026-12-28-ai-capacity.md).
Low and Medium currently share the same Haiku 5.5 profile with thinking
disabled. The earlier Luna experiment is historical. Check task and server
pins before attributing any answer to a profile. Preserve permission rechecks, model identity, terminal
failure handling, pin safety, tests and telemetry. Never separately merge a
source draft or release this comparison PR. Keep migration 142 reserved.

The [daily incentive rules](ai-answer-levels.md#daily-incentives-and-discord)
keep GPT upgrades observational, including when guild consent is present.
Check the organization sharing scope, project attribution, UTC service-tier
usage and remaining grants separately. Record sensitive results only privately.
A token incentive cannot replace a monetary period. Inspect both existing
classifier routes, default chat, setup, moderation and other services sharing
the credential before changing the project. Roll back by suspending affected
requests and retaining unresolved holds. Never silently transfer prompts.

Use the [Lab routing screen](../../tests/evals/README.md) offline first. No
live comparison approval travels with a branch. Search is an isolated
research_only registry with a single predefined topic, an injected read-only
lookup and no live binding. Unknown fees, a sufficient local answer, missing
permission or a second call block lookup. Verify publication dates and original
sources before binding a backend. Do not send history, grant admin tools or
enable paid search as part of this release.
