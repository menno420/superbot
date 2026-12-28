# SuperBot usage meter

> **Status:** `reference` · contract v1 · [health and diagnostics](../subsystems/health-diagnostics.md)

## Reading the numbers

The platform owner can run `/ai usage` or press **Usage** on `!ai`. The reply is private.
The overview separates actions, provider calls and image requests. Choose **Today**, **7 days**
or **30 days** (UTC, including today). **This server** limits activity and reservations to
the current server. **Refresh** updates the same private page and keeps your selections.
**Text report** shows the exact counts, task names and model breakdown. **Show chart**
returns to the illustrated card. Either view keeps the same scope, window and selection.

Open the **Overview** dropdown for **Activity**, **Games & economy**, **Providers**, **Images**, **Meter health**
or an individual feature or provider. Meter health shows delayed writes and worker samples.

- The overview ring shows the success rate of observed provider calls. Its legend gives counts.
  **Activity** uses action outcomes instead. Bars comparing counts scale to the largest count in
  their section. The numbers next to them are the totals.
- Line charts use 15-minute intervals today and UTC calendar days in longer windows.
  The labels mark the start of each interval. The current interval may still be filling.
  Only observed periods appear. A single dot means one sample interval. Gaps are left open.
  Worker graphs use peak memory and peak busy database connections in each interval.
- **Images** separates safety checks and tracked deliveries from ledger reservations. Accepted
  requests may predate delivery tracking. The difference does not measure failed posts.
- Budget bars show the percentage reserved across all servers today and this month, even
  when filtering activity to a server. **Image budget** shows the limits and allocations.

Members can run `/imagine usage` privately to see how many attempts they have left across
servers and when they reset. Admitted attempts count even when generation or posting fails.
A personal allowance does not guarantee capacity. There is no staff billing view.

The worker draws PNG cards locally with the shared card engine and bundled fonts. It sends
one image with alternative text per private response. Rendering never makes a provider call
or creates an image reservation. If the renderer is busy, unavailable or unable to attach a
file, the same private reply falls back to text. Reopen the command if the controls time out.

The overview counts commands, routed and selected direct interactions, and named jobs once at their observed
terminal boundaries. A handler that answers with an application-level refusal can still
complete normally. Check task, budget and delivery outcomes for the product result.
For example, one successful Quick request can produce one command, one task, one admission,
three provider calls and one delivery. A rejected prompt stops after the first safety call.
A rejected output or failed Discord post leaves the earlier calls and reservation intact.

- Provider counts are calls through the instrumented SDK or HTTP adapter. Each tool round,
  application retry and fallback gets a separate attempt. SDK-internal retries, redirects,
  network receipt and the final provider invoice cannot be inferred. A cancelled SDK await
  can indicate a parent timeout. The gateway reports its terminal timeout separately.
- Token totals sum reported fields only. A dash means unreported. OpenAI includes cache
  reads in total input. If cache detail is missing, fresh input is unknown. Anthropic
  total input requires fresh, cache-read and cache-write fields. Output is independent.
- Reserved neurons come directly from migration 125. The modeled series uses the profile's
  fixed tenths at each Cloudflare HTTP 200 response, including responses rejected later.
  Keep them separate. Neither is an invoice. Historical ledger admissions can predate the
  first observations. Do not extrapolate a month from a partial range.
- No balance, dollar rate, tax, invoice or account-wide quota is inferred. V1 stores
  worker-local scope and unknown cost. The SQL contract reserves integer millionths, currency,
  basis and revision together. Future estimates need a dated rate source. Invoice comparisons
  must separate scope, basis and currency and preserve unknowns, including other account users.

## Owner monitor estimates

The [private monitor](admin-monitor.md) computes an optional text-only USD
estimate at read time. Stored events retain unknown cost. The displayed fraction
is priced text calls over all recorded text calls. Unknown models and groups
with incomplete token breakdowns are excluded. Standard prices checked
2026-12-24 in USD per million tokens, with five-minute Anthropic cache writes.

| Source | Fresh input | Cache read | Cache write | Output |
|---|---:|---:|---:|---:|
| [GPT-4o mini](https://developers.openai.com/api/docs/models/gpt-4o-mini) | 0.15 | 0.075 | — | 0.60 |
| [GPT-5.4 mini](https://developers.openai.com/api/docs/models/gpt-5.4-mini) | 0.75 | 0.075 | — | 4.50 |
| [Claude Haiku 4.5](https://platform.claude.com/docs/en/about-claude/pricing) | 1 | 0.10 | 1.25 | 5 |
| [Claude Sonnet 4.6](https://platform.claude.com/docs/en/about-claude/pricing) | 3 | 0.30 | 3.75 | 15 |

The estimate excludes images, non-text tasks, special rates, discounts and
taxes. The candidate shares historical rates from `core/runtime/ai/pricing.py` with
`services/usage_service.py`. Never apply short-context rates to grouped rows that
could span tiers. Group complete receipts before summing, split at 100k
for Haiku 5.5 and 272k for GPT-6, and keep incomplete receipts separate.
Text funding decisions appear separately from media and provider calls.
Neither an estimate nor a denial establishes an account balance. An unknown estimate stays unknown. See the [funded text
boundary](ai-answer-levels.md#limits-and-failure-handling) for the separate
accounting authority. Archived Discord reports retain the estimate shown when sent.

## Coverage matrix · v1

| Feature and boundary | What is counted and how often | Attribution and authority | Durable coverage and gaps |
|---|---|---|---|
| Prefix, slash, hybrid and context command callbacks | One command terminal per message or interaction, including access denial and error | Registered name, guild when known, member actor. `bot1`, bootstrap access and Discord own execution | Yes. Hybrid success goes through app completion, hybrid failure through command error. Tree rejection is observed directly. Excludes autocomplete, unknown tokens and callbacks never dispatched |
| Registered components and modals | One router terminal per interaction, plus direct image modal submissions | Guild and registered prefix, never custom IDs. Governance remains in the router | Yes for these paths. A concurrent persistent callback can handle a press before the router. Route success describes dispatch only. Other direct ephemeral views remain gaps |
| Direct Economy and Treasury callbacks | One interaction for Shop, Inventory and Treasury entry, either Shop selector, Contribute, Refresh and the separate contribution modal | Fixed feature labels only. Invalid amounts, insufficient funds and existing ownership are denied. Button opens and modal submissions have distinct Discord interaction IDs | Yes for these callbacks. Checks rejected before callback entry remain outside this scope |
| Private monitor details | One interaction for preview or history. Read happens before terminal emission | Owner and channel checks precede reads. Unavailable data has its own outcome | Yes. A successful preview counts in the next flushed reading. An expired panel never enters the callback. |
| Navigation and inventory | Shared Back controls, Economy overview, category, sort, filter, previous and next page, return to inventory | Constant labels, including shop.back and economy.back. Other shared Back callbacks use navigation.back | One per callback, including failed returns. No custom ID or inventory data |
| Owner usage controls | Period, scope, chart/text, section, refresh and opening image budget | The read precedes emission. A control appears on a later refresh after flushing | Include measuring clicks when comparing totals. Pre-dispatch access checks remain outside this count |
| Private setup review (#2618) | One terminal per dispatched review control via the existing scoped observer. Includes refresh, navigation, manual selection and blocked attempts | Fixed setup action names and interaction identity for deduplication. No selected values, channel names or permission lists | Commands and persistent launchers keep their existing owners. No events per capability probe. Wizard subviews outside the review still need separate coverage. |
| Message pipeline | Deleted, short-circuit or moderation decisions and stage errors grouped by UTC minute, guild, stage, outcome | System, registered stage, existing metrics retain stage timing | Partial. No ordinary message rows, action content or passive stage calls |
| Scheduled runs | Claimed automations, media purge, each claimed reminder delivery, daily role assignment, temporary role expiry sweep, eligible counter sync and health retention | The new jobs run as system, per guild where known. Reminder identity uses its claim. Counter backoff and empty reminder polls are excluded. The other sweeps count runs, including completed runs with no changes | Activity shows job outcomes. Handled item failures inside a successful sweep are not separate job failures |
| AI gateway | One task with terminal degradation or success. Text calls per OpenAI or Anthropic SDK invocation | Task registry, bounded model, guild/actor when known. Denied preflights count as budget events, not provider submissions | Yes. Reported tokens and cache fields preserved separately. Offline providers have no paid attempt. Tool internals and hidden retries incomplete |
| Images and moderation | Manual Quick/Quality, natural-language pictures, Adventure job, quota decision, generation, prompt/output and upload checks, attachment delivery | Existing `ai_image_usage` alone owns limits. Manual root follows Discord ID. Adventure follows the existing scene key and system actor. Upload checks include URL fallback | Partial. Generation measured at HTTP boundary. Upload checks per SDK call, including self-test. Preflight permissions tracked on submit. Early invalid/disabled requests, stale scenes, suppressed duplicates and every cache race are not comprehensively observed |
| Adventure publication | File post from stored art or edit with fresh art. Reuse recorded separately | Publisher from #2588, system and guild, no prompt or scene text | Yes for file attempts. A successful text fallback after file rejection does not convert it to image success |
| YouTube, BTD6 and Paragon | YouTube metadata GET and context-cache hits, BTD6 registry/player and fixture GET, calculator POST | Adapter category, inherited scope when available. Diagnostics retain fetch reasons | Per adapter call. No API keys, URLs, video or player IDs. Missing key before dispatch consumes no call. Quota units, transcript requests, redirects and most local caches are unknown |
| Worker and storage | RSS and busy pool connections sampled every five minutes via the existing memory sampler | System only, sample peaks. Pool helpers and Prometheus retain operation latency | Samples only. These cannot allocate Railway charges to individual commands |
| Games | Solo and group quiz results, first adventure completion, deathmatch duels and forfeits, RPS and blackjack PvP and paid tournament results, completed poker hands | Once per result, independent of player count. Replays use quiz and adventure receipts, wager settlement or in-memory game guards. A completed poker hand is one result even on a timeout fold | Games & economy in both report modes. Lobby opens, abandoned tables and double RPS forfeits are excluded from these outcomes |
| Gameplay | Mining, digging, harvesting, exploring, moving up or down, crafting, quick crafting and cooking. Fishing casts, catches and crafts. Farm collection, chickens and coop upgrades | One successful operation at the workflow boundary. A cast and a catch are separate. Bonus fish do not multiply catch events. Farm operations can also move currency | Game outcomes measure completed operations, not player sessions or unique people |
| XP | One award per recipient at the post-commit hook | One game result can produce several awards or none | Shown separately from game outcomes. Never add these to estimate matches |
| Economy | Direct credit, debit, transfer and bet, shop purchase, treasury contribution and disbursement, wager open, raise, settlement, refund, loss or payout and tournament entry or payout. Includes mining sales, repairs, purchases, builds and vault moves, fishing rod and bait purchases, and farm credits and purchases | One result per completed operation at the owning boundary. No separate counts for ledger legs or rejected operations. Amounts, free text and member identifiers stay out of labels | Transactions count operations. Use the ledger for financial reconciliation. Uninstrumented callers of low-level helpers remain outside coverage |
| Private panel launcher | One dispatched opening attempt via admin.open | Rechecks caller and access at click time. The prefix invocation is a separate command | A denial before callback dispatch is outside coverage |

## Ownership and failure handling

`core/runtime/usage.py` carries a bounded, typed observation and asyncio scope. Emit only
code-owned feature names. Never pass arguments, IDs as labels, prompt text, exception text,
provider bodies, URL paths, keys or settings. No new Prometheus labels. The DB stores
optional guild ID, actor kind and opaque correlation UUIDs. No member IDs enter this table.
Root UUIDs derived from Discord identifiers are pseudonymous and must stay private.
No cross-server member history is added. The existing member quota query stays in the ledger.

`services/usage_writer.py` consumes a maximum of 4,096 buffered events plus 512 stage
buckets. It writes up to 128 events per batch through `utils/db/usage.py`. A successful
write persists across restart. The writer retries ambiguous writes with the same IDs,
up to three attempts. A conflicting event ID has no effect. During shutdown the supervisor
cancels the worker, then the service gets three seconds to drain before the pool closes.
A hard crash can lose queued data, unfinished minutes and in-flight calls. There is no
backfill. Worker queue/error values reset at restart. The range shown is earliest/latest
observation, not proof of continuous uptime. Gaps and sustained limits feed existing
health findings with stable fingerprints and five-minute suppression. An unavailable
findings store can delay its own alert. Check logs and the budget independently.

## Deploy, verify and roll back

1. Recheck migration ordering. Migration 127 is additive and idempotent. Verify the three
   indexes, the first writer flush and a successful owner read. No variable changes needed.
2. Run `tests/unit/db/test_usage_events.py` with `USAGE_TEST_DB_DSN` pointing to an isolated
   PostgreSQL database. The test creates a fresh schema and reconnects before verifying
   replay and retention. Use `AI_IMAGE_TEST_DB_DSN` only for isolated ledger tests.
3. In the approved test server compare two readings around one member allowance check and
   one prefix command. Verify a member cannot access global figures. For image acceptance
   use a minimal ordinary request. Check that the public attachment has no ping or reply
   header, safety outcomes are distinct and only one reservation was charged. Avoid testing
   limits by consuming live capacity. Recheck retained history after the next normal restart.
4. Keep 30 UTC dates of detail and minute aggregates. Delete at most 5,000 old rows every
   five minutes. A backlog can outlast the display window. Include `usage_events` and
   `ai_image_usage` in normal backups as non-regenerable history. Verify both on isolated
   restore, including a duplicate replay and ledger totals. Existing backup expiry still applies.
5. Roll back by reverting the runtime/UI change, leaving the additive table and migration
   history in place. Keep migration 125 and all reservations. Remove no data on rollback.

## Next coverage work

The Dec 24 launch archive covered only 19:52-23:58 UTC. Exclude it.
Compare Dec 25-31 UTC from Jan 1 onward, subject to complete data.
Account for the measuring commands, background jobs, restarts, provider
retries and unrelated activity in the same scope. The setup review now shares the
direct callback helper with the Economy and monitor controls. Reconcile the direct controls listed above after rollout. Scheduled work remains partial. Result events reuse the existing task storage and stay out of AI task and action totals. The meter is best effort. A worker exit between commit and flush can lose a result. Receipts protect supported replays and writer retries preserve event identity. No historical backfill.


1. Compare seven complete UTC days of observed usage with existing command, media and gateway diagnostics.
   Count unhandled versus direct view actions at the actual callback owner, with one terminal
   per interaction. Reconcile named jobs and game and economy results against existing receipts. Prioritize missing game completions without XP. Exercise quiz and leaderboard panels during new-server QA.
2. Separate local cache, remote lookup, transcript and retry outcomes. Add versioned quota
   units only for verified endpoints. Cover supported Discord rate-limit signals and sampled
   DB latency without observing the meter itself. Check retention throughput and query cost
   before adding longer-lived anonymized daily rollups.
3. Reconcile estimates against least-privilege, dated provider statements only with approval.
   Track unsupported rates, currency, taxes and shared-account variance. Keep actual invoices
   distinct from forecasts. Add spending controls only after a separate owner decision.
4. Expose sanitized aggregates through existing export consumers after scope review.
   Neither Fleet Manager nor public site exports receive private runtime history in v1.
   Storyteller decision Q-0279 remains separate.
