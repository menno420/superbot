# AI answer levels and text funding

> **Status:** `reference` for a draft. No rollout occurred.

## Enablement order

1. Review the [retirement guide](ai-mini-retirement.md) and migration 141.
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
   AI_INTELLIGENCE_HIGH_PROFILE default to luna, haiku and sol respectively.
   Only High also accepts terra. Invalid names retain standard routing. Keep all global
   mappings unchanged for isolated acceptance.
6. Inspect stage counts ai.route.<rollout>.<level>.<reason>, candidate logs,
   actual provider events and budget counts ai.text.reserve (denials),
   ai.text.settled and ai.text.reconcile (errors). A candidate can be denied
   before submission. The attempt ledger is authoritative. Never infer
   settlement from logs or sum stage counts into model charges.

## Limits and failure handling

Each SDK submission reserves the worst verified window and output ceiling.
SDK retries and gateway fallback are disabled when funded. The member
message path uses a stable request UUID and one attempt per hop. Other
callers without a stable correlation ID do not get durable event deduplication.
A timeout or cancellation can leave a submitted or uncertain hold. Compare
the provider receipt and period with the attempt before reconciling. Never
release based on age. On discrepancies suspend use and check for other
projects consuming the same grant.

Only standard short text with verified usage is settled. Missing usage,
unknown identities, long cache or unpriced tiers can require reconciliation.
Funded dispatch cannot currently support legacy classifier pins, unpriced
models or image inputs. Image rendering uses the separate neuron ledger.
Moderation, other media and the evaluation harness have distinct accounting.
No complete production spending guarantee is claimed.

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
Retain migration 141 and the retirement guard. After sunset never roll
back to a release that can dispatch the retired identifiers.
