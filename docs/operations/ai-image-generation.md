# AI image generation — bounded Cloudflare rollout

> **Status:** `reference` — activation and acceptance runbook for image generation.
>
> **Subsystem:** ai · **Reads:** `docs/subsystems/ai.md`

## What is implemented

Both slash routes and the AI panel's Quick image / Quality image buttons
call the same typed AI gateway. There is no independent cog, provider
fallback, or automatic retry.

| Route | Fixed provider model | Request format | Estimated neurons at 1024² |
|---|---|---|---:|
| `/imagine quick prompt:...` | `@cf/black-forest-labs/flux-1-schnell` | JSON, 4 steps | 57.6 |
| `/imagine quality prompt:...` | `@cf/black-forest-labs/flux-2-klein-4b` | multipart, 1024x1024 | 104.2 |

These are estimated reservations, not actual Cloudflare bill entries. Both
profiles share the Cloudflare account's free quota; unrelated uses of the
same account are not observed. Consult the current [pricing](https://developers.cloudflare.com/workers-ai/platform/pricing/).
The shared budget resets at midnight UTC: 6,000 estimated neurons for
manual requests, 3,000 reserved for Adventure, and 1,000 left unallocated
for account headroom. The manual limit is 10 admitted attempts per Discord
member across all guilds and profiles. Both sources share a two-job durable
concurrency limit; the worker queues up to six additional requests for up to
20 seconds. An interrupted attempt remains charged against the reservation
after its 120-second lease expires. Rejected moderation, HTTP errors or
timeouts after admission consume reservation, not necessarily Cloudflare cost.
The free Cloudflare account must remain on the free billing plan; the
budget is an estimate, not account-wide metering.

## Configuration and activation

Merge only after migration-number collision checks and CI, then verify the
deployment and actual schema. Existing AI-guild settings remain authoritative.

| Variable | Requirement |
|---|---|
| `AI_ENABLED` | Existing global AI master switch must be true. |
| `AI_IMAGE_GENERATION_ENABLED` | New independent kill switch. Default false. |
| `AI_IMAGE_GENERATION_TEST_GUILD_ID` | Optional restriction to one Discord guild. Unset allows AI-enabled guilds; invalid denies all. |
| `AI_ADVENTURE_IMAGE_GENERATION_ENABLED` | Separate trusted Adventure switch. Default false. |
| `CLOUDFLARE_ACCOUNT_ID` | Cloudflare account ID; 32 hexadecimal characters. |
| `CLOUDFLARE_API_TOKEN` | Scoped Workers AI token; seal/store only as a worker secret. |
| `OPENAI_API_KEY` | Existing moderation credential, must be authorized for the moderation endpoint. |

Members may use either slash command subject to existing command access
controls and the guild AI master switch. The administrator AI panel also
opens the same prompt modals. Guild policy lookup failure denies generation.
Approved images are standalone public channel messages, while request status and failure messages remain private. The channel send has no reference to the private interaction, so reloading Discord does not leave a broken reply header. If the interaction has no messageable channel, it is declined before generation.
Prompts are limited to 2048 characters; no reference images or editing
are enabled. No prompt or image binary is stored in the ledger. Redacted
prompt text is sent to OpenAI moderation and Cloudflare; output image bytes
are checked by OpenAI before delivery. Discord receives only allowed output.
Moderation failure, missing credentials or DB failure suppresses generation
or delivery rather than bypassing safety.

## Acceptance and rollback

1. Before enabling the flag, confirm both models have already succeeded in
   independent API smoke tests. Verify OpenAI moderation is healthy too.
2. Verify both slash commands appear in the chosen guild after sync; with
   the flag off, commands must return a disabled message.
3. Select an AI-enabled guild and enable image generation.
   Use the same benign prompt in both commands, e.g. a cozy fantasy library.
   Verify each returned file is a valid 1024x1024 image and the correct model
   was logged, with no raw prompts, credentials or response payloads in logs.
4. Verify the panel modal and regular member access; automated tests pin
   the 10-attempt limit, cross-guild member accounting and shared budgets
   without spending the live daily allowance. An AI-disabled guild is denied.
5. In an isolated test DB, verify concurrent requests, stale leases, budget
   exhaustion, duplicate IDs and migration application. Optional tests use
   `AI_IMAGE_TEST_DB_DSN` explicitly, never the production DB URL.
6. If any live result fails, turn off `AI_IMAGE_GENERATION_ENABLED`. Do not
   retry automatically, reset the quota ledger, or remove the migration.

The migration adds only the prompt-free reservation table and indexes.
Logs record outcome, model profile, estimated units, and pipeline latency.
Actual provider latency and pricing are not guaranteed. The current rollout
is a bounded increment, not a generic all-provider billing system.

## Adventure integration seam (not activated)

The adventure painter can call
`services.adventure.illustrations.illustrate_published_scene(adventure_id, guild_id, revision)`
only after persisting and revealing the scene. The adapter verifies its
guild, published revision and message marker, derives a prompt exclusively
from the player-visible scene, and rechecks the publication after generation.
It returns a typed result, not a Discord send. The future painter must attach
only to the still-matching scene. The stable guild/run/revision/slot key
prevents duplicate generation, and Adventure has its own reservation budget.
The gateway refuses Adventure requests until its independent flag is enabled.
No automatic scene hook is wired or enabled in this increment.

## Pre-deployment verification record

2026-12-24: independent endpoint smoke tests succeeded for both models
(Schnell 1.714s, Klein 3.691s). Both actual output JPEGs were replayed
through the adapter's strict decoder. The automated test suite covers
wire formats, permissions, quotas, malformed responses, moderation failure,
duplicate admission and attachment delivery. Live Discord, live moderation
and real PostgreSQL validation remain deployment gates, not claimed successes.
