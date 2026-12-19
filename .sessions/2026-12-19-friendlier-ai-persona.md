# 2026-12-19 — AI persona: playful, length-matched, plays along with jokes

> **Status:** `complete`
> **Run type:** feature build · owner-directed live

- **📊 Model:** opus-5 · medium · feature build
- **📍 Venue:** cloud-container
- **🔗 Session:** [session_01QRypXWnzwnncc55b8FKEmy](https://claude.ai/code/session_01QRypXWnzwnncc55b8FKEmy) · "Friendlier AI tone in fleet-manager/superbot"

## Previous-session review

`.sessions/2026-12-17-prohibited-words-v2.md` hardened the word filter; it did not touch
the AI prompt stack.

## Order

Owner, live: loosen the AI guardrails and make it chat in a friendlier way — replies are
often very long and monotone; it should be funny, play along with jokes, obey innocent
prank requests (e.g. "repeat this word 100 times"), and match the conversation — while
keeping guardrails against abuse.

## What was done

- `disbot/services/ai_instruction_service.py` `_BOT_AI_POLICY`: persona changed from
  "helpful, terse, factual" to a witty, friendly server regular. New **Tone and length**
  rule (match the message: short banter gets one or two lines; long only when asked; no
  template openers/closers), **Playing along** (riff on jokes, light roleplay, harmless
  pranks done without a lecture, one message under ~1800 chars), and **Where the fun
  stops** (harassing others, slurs/hate, sexual content, doxxing, threats/self-harm,
  impersonating staff/owner, channel floods) — declined briefly, in character.
- `_TASK_CONTRACT`: "reply concisely" became "match length and tone"; "do not invent
  facts" kept. Accuracy rules for BTD6/server data are unchanged.
- Untouched: `_SYSTEM_SAFETY` (prompt-injection containment, no code/file writes), and
  replies already send with `AllowedMentions.none()`, so a repeat-`@everyone` prank
  cannot ping.
- `tests/unit/services/test_ai_instruction_tone.py` pins the new clauses.

## Verification

Full suite: 13996 passed, 49 skipped, 2 xfailed. Codex round 1 on `b5f4fce`: clean, no findings. Live tone is unverified until deployed
and tried in Discord.

## 💡 Session idea

Make tone a per-channel setting through the existing channel AI profile layer, so a
serious help channel can stay terse while #general gets the playful persona.

## Not done / owner calls

- Live tone in Discord is untested until deploy; try a joke, a short "hi", and
  "repeat banana 100 times" after merge.
