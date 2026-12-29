# 2026-12-29 — Merge right after review, with a live-testing list

> **Status:** `complete`
> **Run type:** owner-directed

## What was done

- `.claude/CLAUDE.md`: important PRs get a Codex review before the card is closed, then merge
  right away; no hold labels; what merged and what to test goes on #2838 (Q-0292).
- #2838 opened and filled with the #2830 release checklist.
- Codex round 1 found two gaps (unreviewed follow-up fixes, and a ready card releasing a PR
  that waits on the owner). Both fixed; rounds 2 (`f22f0ba5`) and 3 (`5422c5c2`, after merging main) found nothing.

## 📤 Run report

- **Did** — rule text only. **Verification** — `check_docs --strict` exit 0.
- **Not changed** — held PRs of other sessions.

💡 Session idea: let `check_session_gate` refuse a ready card on a `disbot/**` PR with no Codex
verdict on its head, so the review rule does not depend on a session remembering it.

## ⟲ Previous-session review

The overnight integration caught a destructive test cleanup and a scene-timing bug that green CI
missed. Improvement: real-database fixtures should require an explicit disposable-database
opt-in; `test_game_wager_workflow_integration.py` still sweeps by `guild_id >=`.
