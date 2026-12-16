# 2026-12-16 — AI router: drop gameplay-colliding phrases from the conversation-meta exclusion

> **Status:** `complete`
> **Run type:** runtime bugfix · post-merge Codex finding on sb #2473

- **📊 Model:** opus-5 · medium · runtime bugfix
- **📍 Venue:** cloud-container
- **🔗 Session:** [session_01QRypXV7U9XZcG5PnQZsa9j](https://claude.ai/code/session_01QRypXV7U9XZcG5PnQZsa9j) · "Fleet manager and superbot data update"

## Previous-session review

sb #2473 (same session) added `_CONVERSATION_META_RE`. The repo's final-head Codex
review (`8addcab`) landed after the merge with a real P2: bare "start again" also
matches gameplay ("does it start again at the beginning of each round?"), which now
lost the BTD6 follow-up leg. A regression I introduced.

## What was done

- Removed `start (over|fresh|again)` and, by the same reasoning,
  `(need|have) to be (connected|related|linked) to` ("does it need to be connected
  to a village") from the exclusion. The owner's original message is still caught
  by "new conversation".
- Two gameplay follow-ups added to the BTD6-routing test.

## Verification

- Owner's ai-review #19 message → `general.nl_answer`; router tests 91 passed;
  `check_quality.py` green.
- Codex: clean at `43f6809`.

## 💡 Session idea

Phrase exclusions on a routing leg should be checked against a small corpus of real
BTD6 follow-ups before landing — both Codex findings here were one sentence away.
