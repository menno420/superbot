# 2026-12-20 — fresh-server test report, batch 2: AI behaving badly

> **Status:** `complete`
> **Run type:** runtime bugfix · owner-directed (unattended overnight)

- **📊 Model:** opus-5 · high · runtime bugfix
- **📍 Venue:** cloud-container
- **🔗 Session:** [session_01QRypXZbCchTkRD6TwHVYxM](https://claude.ai/code/session_01QRypXZbCchTkRD6TwHVYxM) · "SuperBot ChatGPT test issues"

## Order

Owner, session prompt, batch 2 of the 2026-12-20 fresh-server test fixes:

3. The AI answers on top of working commands (`!remind`, `!poll`, counting, `!fish`).
4. AI "enabled" but silent — provider_unavailable / provider=deterministic.
5. The AI says it created a ticket when it only posted a button.

## What was found (traced in code; production log of deployment `08f50f61` agrees)

- **AI answering on top of commands/games — real.** `AINaturalLanguageStage` ran on every
  message with replies on server-wide; nothing told it a text command, a counting/word-chain move
  or a ticket channel belonged to another feature. Log: `CMD Deathmatch/dm_challenge` followed by
  OpenAI calls at the same second.
- **"AI on but silent" — real.** The settings projection wrote the *resolved default*
  (`deterministic`) into the per-guild `ai_guild_policy.default_provider`, which outranks the bot
  default in the gateway — so a server that never chose a provider was pinned to one that cannot
  chat. Readiness checked only the bot-wide default and said ready.
- **"I've set up a support ticket for you!" — real.** The model wrote free text after the
  `open_support_ticket` tool posted a confirm button; the tool note did not forbid claiming success,
  and `[Open Ticket](#)` dead links passed through.

## What was done

- `natural_language_stage`: skips messages starting with a text-command prefix (mention prefixes
  excluded — that is how members talk to the AI), messages in active counting / word-chain channels
  (`ctx.metadata["game_channel"]`, set by those stages) and open ticket channels.
- `ai_policy_mutation`: provider/model settings at their default are stored empty (= inherit), not
  pinned; drift check skips that case. `ai_readiness_service`: errors with a plain fix when the
  provider this server will actually use (server setting → chat-task route → bot default) cannot
  chat. `!ai status` labels bot-wide vs this-server facts.
- After a ticket offer the reply is a fixed truthful line ("pressing it opens a private ticket …
  No ticket exists until you do"); dead `[x](#)` links are unlinked; the tool note forbids claiming
  a ticket exists.

## Decisions

- Existing rows already pinned to `deterministic` are **not migrated** (open owner question: a
  one-off cleanup would make every such server inherit the bot default; the test server was already
  switched to OpenAI by hand).
- Prefix-based command skip rather than a command lookup: a mistyped command gets the bot's own
  "command not found", never an AI guess.

## Review

- Codex round 1 (`ca19314`): two P2s — the reply promised a form that does not exist (the button
  opens the ticket at once); readiness ignored `AI_ROUTING_GENERAL_NL_ANSWER`. Both fixed in
  `20c2228` with regression tests.
- Codex round 2 (`20c2228`): **not reviewed — Codex usage limit reached** (`status: failed`,
  "You have reached your Codex usage limits"); the same limit refused #2484 at 00:01Z. Per the
  round-cap exit (verify without Codex, disclose, flip): the fixes were checked on the free-key
  Gemini route (`gemini-3.6-flash`, findings + diff + the two source files): "Finding 1 fully
  resolved · Finding 2 fully resolved · New bugs: none". **Residue:** the round-2 head has no Codex
  verdict.

## Verification

Full suite (`scripts/check_quality.py --full`) green at `20c2228`. New tests:
`tests/unit/runtime/ai/test_natural_language_stage_ownership.py` + cases in `test_chain_stage.py`,
`test_counting_stage.py`, `test_ai_readiness_service.py`, `test_ai_settings_projection.py`.
Batch-1 deploy confirmed healthy before this flip (deployment `55ca8542`, SUCCESS, all cogs loaded).

## Re-check in the test server

1. `!remind 1m test`, `!poll`, a counting move, `!fish` → only the feature answers, no AI reply.
2. A message in a ticket channel that mentions the bot → no AI reply.
3. `!ai readiness` → if this server's provider cannot chat, an ❌ with the fix.
4. `@SuperBot I need help from staff` → button + "pressing it opens a private ticket…".
