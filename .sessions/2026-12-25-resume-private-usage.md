# 2026-12-25 - Resume and privacy verification

> **Status:** `complete`

- Model: OpenAI GPT-6
- Previous-session review: #2618 preserved the step index while losing the feature subset. #2612 measured Economy entry but missed two return paths.
- 💡 Session idea: show a small summary of saved choices on the next private review after rechecking permissions.

## Changes and checks

Migration 132 saves the quick wizard's ordered scope, explicit skips and existing-only flag atomically with the cursor. Legacy cursors retain their original fallback. Access is resolved anew. Private progress detaches stale workspace anchors. No new grants or changes to advanced drafts.

Extended the direct callback meter to shared return controls, Economy overview, inventory navigation and report controls. Use the existing interaction identity and never record dropdown values. See the [usage matrix](../docs/operations/usage-meter.md).

Exercised replay, reconnect, legacy rows and draft preservation on isolated PostgreSQL with the worker JSONB codec. Added callback tests for stale delegates, changed permissions, one-step resume and unsafe transcript destinations. Refer to PR #2622 for integrated CI, release and live evidence. Roll back by reverting the runtime and retaining the nullable column.

## Context delta

- Needed but not pointed to — the common navigation helper owns both missed return controls.
- Pointed to but unused — no need for a second Discord listener or a permissions snapshot.
- Discovered by hand — the raw cursor 7 can be the first and only selected step.
- Improved — current access is separate from the operator's selected sequence. The test plan accounts for report controls in later readings.
