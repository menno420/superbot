# AI answer levels and text funding

> **Status:** `reference` for a draft. No rollout occurred.

## Enablement order

1. Review the [retirement guide](ai-mini-retirement.md) and migration 142.
   Before enabling funding, verify live provider identifiers, project access,
   pricing, account balance, expiry, other commitments and coverage of all
   tasks in an isolated worker. The period is the spending authority.
2. Keep normal deployments off the experiment. No guild is selected by default.
   AI_INTELLIGENCE_SHADOW_GUILDS accepts a comma-separated list of exact
   Discord server IDs. Shadow wins overlap with AI_INTELLIGENCE_ACTIVE_GUILDS.
   There is no wildcard. Shadow calls only the normal model. Use the same
   guild settings surface in Discord or the dashboard to set
   ai_intelligence_ceiling. Auto keeps standard routing, Low, Medium or High
   enables the corresponding ceiling including lower choices. A shadow
   comparison needs a non-Auto ceiling. Remove the guild ID to roll back.
3. Members use My SuperBot, Privacy & Data, AI answer level. Choosing Auto
   clears the saved level. A lowered ceiling makes an excessive preference
   inactive. Restoring it can make that choice effective again. Read and
   reset use existing audited preferences. Verify full member export and
   erasure including retention of audit history before rollout. Active guilds also get a private shortcut on My SuperBot.
   For one answer, start a text-only message with a direct mention, for
   example `@SuperBot [ai:low] What is XP?`. The tag is visible in the
   channel. Auto, low, medium and high apply only to that question, within
   existing ceilings and pins. Attachments do not use this syntax.
4. For an authorized isolated worker only, configure verified period UUIDs
   in AI_OPENAI_FUNDING_PERIOD and AI_ANTHROPIC_FUNDING_PERIOD. Either key,
   even blank, gates BOTH adapters across the process. Missing periods deny.
   This is independent of guild rollout. Do not enable it on the shared
   worker until unsupported routes have been resolved. Never remove funding
   to work around a denial. Suspend AI and reconcile before recovery.
5. Active selections require funding. Task, provider and guild pins win.
   AI_INTELLIGENCE_LOW_PROFILE, AI_INTELLIGENCE_MEDIUM_PROFILE and
   AI_INTELLIGENCE_HIGH_PROFILE default to haiku, haiku and sol respectively.
   High also accepts terra for shadow comparison only. Invalid names retain standard routing. Keep all global
   mappings unchanged for isolated acceptance.
   An exact guild entry in AI_INTELLIGENCE_CROSS_PROVIDER_GUILDS is separately
   required to change vendor. Treat inclusion as a data-sharing decision for
   eligible context, history and tools. Absent permission retains the standard
   route. Live GPT upgrades are blocked with project_unverified. A missing choice is hidden individually. Staff scopes, attachments
   and dedicated tasks keep standard routes. Check both accounts. A staff role
   change can suspend a saved choice. Reset remains available.
6. Inspect stage counts ai.route.<rollout>.<level>.<reason>, candidate logs,
   actual provider events and budget counts ai.text.reserve (denials),
   ai.text.settled and ai.text.reconcile (errors). A candidate can be denied
   before submission. The attempt ledger is authoritative. Never infer
   settlement from logs or sum stage counts into model charges.

## Limits and failure handling

Migration 142 adds funding periods and private attempts. Amounts and caps
are integer micro-USD. Bind each grant to one opaque scope, source, UTC
interval, price revision, freshness deadline, external commitments and explicit
per-event, actor and guild limits. Do not split one grant across aliases.
The floor is at least 20% and at least $15 for Anthropic. Actor and guild
pseudonyms rotate with the period. They remain sensitive, linkable data.

The database locks scope rows in a consistent order, then checks at reservation
and again before submission. An event plus hop determines one immutable attempt
even across rerouting. Every tool continuation reserves its own worst-case
window and output. Reflected spend still counts toward period sublimits.
Only a held, unsent attempt can be released. A timeout, cancellation or crash
can leave a liability. Uncertain receipts block new admissions. Overruns record
the full debit and pause the period. Never release by age. Reconcile against
an independently verified balance drop with exact settled attempt IDs.
A late settlement after expiry also needs explicit coverage on the same
source and scope. Stop for investigation if it cannot be matched.

**Do not enable on the shared worker.** The checks govern these text adapters
only. A period UUID does not authenticate a provider project. Trusted import,
project and region binding, freshness policy, receipt recovery, external spend,
retention and backup/restore drills remain release gates. No purchased-credit
escape is available. SDK retries and funded fallback are disabled.
Missing stable event, actor or guild identity, image inputs, legacy classifier
pricing and unsupported models deny admission. This can stop setup, adventure
and other callers. Arithmetic and grounding corrections reuse hop zero and
currently hit the replay guard. Keep deterministic recovery and test separate
bounded phases before permitting a paid correction. Out-of-window receipts,
uncertain identity, premium tiers or incomplete cache usage can leave
an unresolved hold **after** a submission. Image neurons, moderation and Lab
campaigns have separate controls. Usage Meter records provider invocations
and budget outcomes. Never add those counts to ledger costs.

### Price revision 2026-12-28.1

Confirm the project uses the standard global rates and default cache lifetimes
before issuing a fresh period. The [OpenAI price table](https://developers.openai.com/api/docs/pricing)
charges the four reviewed GPT-6 models twice the input, read and 30-minute
write rate and 1.5 times output above 272,000 input tokens.
[Anthropic pricing](https://platform.claude.com/docs/en/about-claude/pricing)
charges Haiku 5.5 five times each short rate above 100,000. Count fresh input,
reads and writes together and price the entire submission at that tier. Charge
reasoning inside output once. Never infer the tier from a daily aggregate.
The same per-model windows bound admission and receipt validation. Older
periods do not authorize a new revision. Unrecognized tier, region, extended
write lifetime or other surcharge requires reconciliation. When supplied,
the provider's cache lifetime breakdown must assign all writes to the
default lifetime. Contradictory counts and nonzero unknown buckets stop
settlement in both the adapters and the Lab.

For QA use only the authorized Harbor server. Verify private save/reset,
downgrade while a panel is open, revoked AI, equal pins, inaccessible tools,
cancellation, interruption and replay on both test accounts. Measure first
acknowledgement and final delivery separately from model completion.

## Before allowing member traffic

Verify the provider project's data controls and the server's consent scope.
Complimentary usage can depend on sharing prompts and outputs for training.
Use only synthetic inputs while that exposure is unresolved. A zero cost
row is not a permanent funding source. Reconcile requests and tokens with
the usage view, then costs and grant settlement separately.

The guild list only gates answer levels. The adapter changes, ordinary
OpenAI defaults and retirement guard apply to the worker. Use a separate
test deployment with isolated ingress, no production bot token and no
production jobs for early tests. Do not start a second gateway session
with the same Discord token. For rollback, suspend experimental traffic,
remove the guild from active routing and keep outstanding holds intact.
Retain migration 142 and the retirement guard. After sunset never roll
back to a release that can dispatch the retired identifiers.


## Daily incentives and Discord

[OpenAI's program](https://help.openai.com/en/articles/10306912) uses two
organization-wide token pools resetting at 00:00 UTC. Build has 250,000 and
2,500,000. Launch and Grow have 1 million and 10 million. At review on 28
December, only gpt-6-luna of the requested four exact GPT-6 identifiers appeared
in the first pool. Review the list again before evaluating. Do not extrapolate
from earlier incentive receipts to Terra 6.1, Sol 6.2 or Astra 6.3. An entire
crossing call can be billed. Account credit, ChatGPT benefits, Codex usage,
request throughput limits and token incentives are distinct. A positive API
balance is required. [Spend limits](https://developers.openai.com/api/docs/guides/spend-limits)
can lag. An alert does not suspend traffic.

An existing UUID is a monetary period only. In isolated testing,
`AI_OPENAI_FUNDING_PERIOD=incentive:primary:YYYY-MM-DD` (or secondary)
selects a **denial-only** check, including when a configuration changes
during a monetary reservation. Do not set these variables on the shared worker.
There is no atomic provider-side reservation or verified zero-overage contract.
The calculator rejects unknowns, reserves 20 percent, subtracts outstanding
and external holds, and rejects evidence older than five minutes or in the
last minute of a UTC day. Include all input, cache reads and writes plus the
output cap including reasoning once. Do not assume discounts for cache,
images, reasoning, hosted search, web content, tools or evaluation products.
Every result, even sufficient projected headroom, blocks submission. The
budget counter records ai.text.incentive followed by a bounded reason. Never
retry by clearing a period. No migration or daily token credit is issued.

[Discord policy item 21](https://support-dev.discord.com/hc/en-us/articles/8563934450327-Discord-Developer-Policy)
requires express Discord permission for training on API message content.
Server permission is insufficient. Use a separate non-sharing production
project, verified credential binding and explicit provider consent before any
promotion. Treat DMs, images, staff channels, moderation, configuration,
profiles, prior turns, tool results and adventure state as out of scope for
incentives. Only independently authored synthetic data belongs in a sharing
project. Disabling storage per call does not opt out of training. Check
[retention controls](https://developers.openai.com/api/docs/guides/your-data)
independently, including default abuse monitoring up to 30 days and endpoint
exceptions. Test a future funding source separately from the sharing decision.

Low and Medium use disabled-thinking Haiku 5.5. High uses Sol low only as
an observational candidate. Astra is a Lab arm only. A blocked promotion keeps
the permitted standard route before any submission. If no funded route exists,
deny rather than bypassing a pin. No post-failure fallback for member requests.
Existing task pins can suppress all classification results, including the
current provider-only general and game overrides. Do not remove them for QA.
