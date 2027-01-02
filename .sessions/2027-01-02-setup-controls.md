# Setup controls and receipts

> **Status:** implementation under review
> **Model:** Codex

## Decisions made alone

- Keep private completion free of cleanup buttons unless the current channel is the verified private setup workspace and the bot can manage it.
- Reuse the picker receipt for greetings. Combine repeated permission reasons.
- Retire transient controls on reset and completion. Keep persistent launchers available. A callback already executing still relies on the existing write guards.

## Verification

- Follow-up to #3030. Supervised Quick acceptance found a misleading cleanup offer after a single welcome change. Recovery, blocked review and nested Back worked.
- Exercise dispatch with discord.py, check partial completion and run setup invariants. See PR for CI and release status. No schema change.

## Context delta

A generic private reply can arrive in an ordinary channel. It does not imply a disposable workspace.
