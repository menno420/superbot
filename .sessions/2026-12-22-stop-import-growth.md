# 2026-12-22 — the BTD6 import stops filling the database; AI calls record their tokens

> **Status:** `complete`
> **Run type:** owner-directed fix

- **📊 Model:** claude · opus-5.6 · high · code
- **📍 Venue:** owner laptop (Windows)

## Order

Owner: find out what Railway, Anthropic and OpenAI really cost, and publish the savings that are in the
bot's code. Nothing in the database itself was touched.

## Measured (Railway usage page, bill of Nov 13 to Dec 13: $42.13)

- The bot's Postgres: $19.83, of which $18.38 memory (1.8 GB on average). The bot itself: $2.73.
- Database size 2.4 GB, was 949 MB on Aug 20. The backup file grew from about 175 to 375 MB.
- Memory jumps when a backup reads the whole database and stays up until a restart.

## Cause and fix

- `btd6_source_snapshots` got the raw page of every fetch. Nothing reads that table and nothing
  prunes it. A raw page is now kept only when it could not be parsed.
- The supervisor fetched every source every hour. `source_intervals()` was only used to count down the
  backoff, so maps and challenges ("daily") and Steam ("6 h") ran hourly. Each source now waits its own
  interval; after a restart all are fetched once.
- Every provider call logs its tokens (`bot.runtime.ai.usage`), apart per price kind. No
  message text.

## Still open

- The rows already stored stay until the owner agrees to a prune (fleet-manager
  `OQ-BOT-DB-BTD6-PRUNE`). The bill only drops after that; this change stops the growth.
