# AI image generation — controlled Cloudflare pilot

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
The pilot reserves up to 1,000 estimated neurons/day and at most 10 attempts
globally, 2 per owner, regardless of profile, resetting at midnight UTC.
Concurrent workers serialize admission and permit one recent pending attempt.
An interrupted attempt is charged against the pilot budget even after its
120-second in-flight lease expires. Failed moderation, HTTP errors or timeouts
are also charged against the reservation (not necessarily charged by Cloudflare).

## Configuration and activation

Merge only after migration-number collision checks and CI, then verify the
deployment and actual schema. Existing AI-guild settings remain authoritative.

| Variable | Requirement |
|---|---|
| `AI_ENABLED` | Existing global AI master switch must be true. |
| `AI_IMAGE_GENERATION_ENABLED` | New independent kill switch. Default false. |
| `AI_IMAGE_GENERATION_TEST_GUILD_ID` | Single explicit test server's Discord ID. Missing/invalid denies all. |
| `CLOUDFLARE_ACCOUNT_ID` | Cloudflare account ID; 32 hexadecimal characters. |
| `CLOUDFLARE_API_TOKEN` | Scoped Workers AI token; seal/store only as a worker secret. |
| `OPENAI_API_KEY` | Existing moderation credential, must be authorized for the moderation endpoint. |

The owner accounts recognized by `config.is_platform_owner` are the only
users admitted in the chosen guild. This intentionally does not open the bot
to all members. If the guild's AI master switch is off or its policy cannot
be loaded, images are refused. Results are private interaction responses.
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
3. Configure the test guild, turn on its AI setting and enable image generation.
   Use the same benign prompt in both commands, e.g. a cozy fantasy library.
   Verify each returned file is a valid 1024x1024 image and the correct model
   was logged, with no raw prompts, credentials or response payloads in logs.
4. Third attempt by the same owner must hit the shared member limit; verify
   a non-owner and a different guild are denied. On a subsequent UTC day,
   verify panel modal paths too (or use an authorized extra owner).
5. In an isolated test DB, verify concurrent requests, stale leases, budget
   exhaustion, duplicate IDs and migration application. Optional tests use
   `AI_IMAGE_TEST_DB_DSN` explicitly, never the production DB URL.
6. If any live result fails, turn off `AI_IMAGE_GENERATION_ENABLED`. Do not
   retry automatically, reset the quota ledger, or remove the migration.

The migration adds only the prompt-free reservation table and indexes.
Logs record outcome, model profile, estimated units, and pipeline latency.
Actual provider latency and pricing are not guaranteed. The current pilot
is a bounded increment, not a generic all-provider billing system.

## Pre-deployment verification record

2026-12-24: independent endpoint smoke tests succeeded for both models
(Schnell 1.714s, Klein 3.691s). Both actual output JPEGs were replayed
through the adapter's strict decoder. The automated test suite covers
wire formats, permissions, quotas, malformed responses, moderation failure,
duplicate admission and attachment delivery. Live Discord, live moderation
and real PostgreSQL validation remain deployment gates, not claimed successes.
