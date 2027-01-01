# 2027-01-01 — Adventure modes per channel, and AI limits

> **Status:** `complete`
> **📊 Model:** Claude

Owner, live: make the adventure mode settable per channel, and a place to change the limits of AI stories (Q-0295).

## What happened

#3013: `/adventuremode` chooses for the whole server or one channel; a thread follows its channel. The owner of the bot can change
four AI limits for one server there. Older adventures in a thread learn their channel when the cog starts. Migration 145.

## Verification

- Full suite: two failures, both a name that two checkers also know from another module; renamed, and those checks pass. The
  adventure tests also pass on PostgreSQL.
- Codex: round 1 one P1 (older adventures in a thread), fixed; round 2 on `bf07a305` clean.
- **Not tried:** the panel in Discord.

## Context delta

- **Decisions made alone:** only the owner of the bot changes the limits; portraits and backgrounds follow the server.
- **Asked while building, not built here:** typed moves. Measured with the real model, three tries each: a typed sentence becomes one of
  the buttons or nothing, and the words never reach the storyteller. The owner finds that pointless. Next piece of work.
- **⚑ Self-initiated:** none

💡 Session idea: a check that names new database helpers uniquely, so the audit checker can't confuse two modules.

## ⟲ Previous-session review

The mode session of today asked the per-channel question at the end; asking it first would have saved a second migration.
