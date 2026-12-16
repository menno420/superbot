# 2026-12-16 — AI router: conversation-meta questions never ride the BTD6 follow-up leg

> **Status:** `complete`
> **Run type:** runtime bugfix · owner-directed (live, 2026-12-16)

- **📊 Model:** opus-5 · medium · runtime bugfix
- **📍 Venue:** cloud-container
- **🔗 Session:** [session_01QRypXV7U9XZcG5PnQZsa9j](https://claude.ai/code/session_01QRypXV7U9XZcG5PnQZsa9j) · "Fleet manager and superbot data update"

## Previous-session review

sb #2472 (same session) grounded the live data version. It did not touch the
conversation-cue routing leg, which is where this miss lives.

## Order

Owner screenshot, #ai-review entry #19: "why does it need to be connected to what we
just talked about? you can start a new conversation lol" → task `btd6.answer`,
reason `grounding_failed`; the model answered about a non-BTD6 topic and the BTD6
guard refused it.

## What was done

- Cause (reproduced): `classify(q)` → general; `classify(q, conversation_btd6_context=True)`
  → `btd6.answer` via the follow-up leg ("it" + question shape).
- `_CONVERSATION_META_RE` in `ai_task_router` (narrowed after Codex round 1 to
  conversation-MANAGEMENT wording; "like we talked about" keeps the follow-up leg):
  itself (conversation / talked about / new topic / change the subject / start
  over / this chat) never take the follow-up leg. Explicit BTD6 signals (keywords,
  entities) still route BTD6 regardless.
- Two cases added to `test_conversation_cue_does_not_route_standalone_questions`.

## Verification

- `check_quality.py --full`: 13,946 passed.
- Codex: round 1 one P2 (narrowed), round 2 clean at `1d86051`.

## 💡 Session idea

When a turn reached BTD6 only through the conversation cue and the grounding guard
then refuses, fall back to the general path instead of posting "AI couldn't answer" —
the cue is the weakest routing signal, so its failures should degrade softly.
