# 2026-12-25 - Gameplay outcomes, private reports and reduced permissions

> **Status:** `complete`

- Model: OpenAI GPT-6
- Previous-session review: #2623 protected administrative panels and counted quizzes, XP, jobs and transfers. Standalone reports, AI setting offers and game outcomes needed a separate pass.
- 💡 Session idea: reconcile one full UTC day against quiz receipts and the ledger, with gameplay and XP shown separately.

## Privacy review

| Surface | Decision and verification |
| --- | --- |
| Prefix diagnostics, platform subcommands, admin operations, role debugging and assignment results, RPS settings and BTD6 investigations | Send only a caller-bound launcher in a guild. Recheck identity, guild and permission at the click. Keep raw worker logs and changes to worker logging owner-only, omit recent errors from runtime summaries and deliver cross-server backfill counts by owner DM. |
| Moderation history and action receipts | Check current permission or delegated capability. Read history after authorization. The private button displays the completed action without repeating it. |
| AI review and settings | Private reports, per-click export and a capability check before reading a proposal. Recheck the review destination for every post, pause delivery if visibility is uncertain and retain entries for private review. |
| Public surfaces | Ordinary gameplay, invitations, public notices and generic failures remain visible. A user's own prefix command or natural-language request is visible to the channel. Use a staff channel for sensitive input. |

Historical check was limited to visible isolated QA history. Earlier moderation policy output and an AI welcome-setting preview illustrate the exposure. No historical messages were deleted or copied. A release only changes future replies. Review old posts with the server owner before any cleanup. No community-wide history scan or test on a real community.

## Changes and checks

Count successful workflow effects using the existing usage writer. Keep award, gameplay, economy and command totals separate. See the [coverage matrix](../docs/operations/usage-meter.md). 419 focused tests passed locally, including loading all extensions, module size, access changes, private delivery, rollback, duplicate settlement and poker refreshes. Ruff and mypy passed. Use GitHub CI for the full integrated suite. No schema change or backfill. Revert the patch for rollback. Existing events remain readable.

On the existing Fresh QA server the owner reopened setup without Manage Channels or Manage Roles. Denying Add Reactions for the bot alone changed the poll assessment on Check again. The permission guide explained the button alternative. Removing the temporary overwrite restored category sync and the same panel recovered. Use as is made no setup change. No Administrator grant. This exercised the deployed setup path. Verify new private reports and game counts with both QA accounts after release.

## Context delta

- Needed but not pointed to - separate prefix subcommands and AI-generated offers bypass panel navigation.
- Pointed to but unused - no new usage schema or migration was needed.
- Discovered by hand - a public AI response could become a settings preview, including on Undo.
- Improved - private controls protect previews and exports, and the meter separates game results from awards.
