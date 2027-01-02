# 2027-01-02 - Setup picker and draft safety

> **Status:** `complete`
> **Model:** Codex

Owner-directed setup acceptance and implementation. See #3030 for release state.

## Decisions made alone

- Keep saved log destinations even for a manually selected layout. Custom remains explicit.
- Keep diagnostics private on public messages. Reuse an existing private review.
- Keep one Back button per nested screen with a distinct ID. Reusing the ID lets discord.py unregister the new button when retiring the old view.

## Verification

- Implementation complete. Keep PR in draft pending full CI and explicit supervised restart approval. 1,879 focused tests passed locally, five skipped. Both PostgreSQL jobs passed on the code revision.
- Conditional database writes preserve a concurrently chosen destination even if a new channel was already created. Do not delete that channel automatically.

- Reproduced the orphaned level-up selector on an installation without Administrator. Checked all eight Quick steps and the repair permission list before deployment.
- Independent review found the ViewStore collision. Added a dispatch regression, failure injection for policy writes, draft transaction tests and permission checks.
- No migration. Run full CI and retest after a supervised worker release. Test a fresh slash wizard, existing log preservation, stale controls, Back, Skip and reset.

## Context delta

- The Add App default in Discord is separate from the repair link in services/invite_link.py. No portal change in this PR.
- Never infer inactivity from logs alone. Check persisted activity and paused saves before restarting.
