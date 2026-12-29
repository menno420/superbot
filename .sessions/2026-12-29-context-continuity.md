# 2026-12-29 — Who said it and which picture was posted?

> **Status:** `ready`
> **Run type:** owner-directed offline development, Session 02

- 📊 Model: GPT-6
- Cloud Git checkout based on 1057a8a5. Started clean. Fleet and SuperBot remote
  records only. No local machine, private chats, credentials, paid trials or deployment.
- [Held PR #2808](https://github.com/menno420/superbot/pull/2808) · ai / channel
  context and picture outcomes · runtime 6549696b · service SHA unknown.
  Automated evidence only. No production acceptance or preference decision.

## Trace and changes

1. Message dispatch skips bots, DMs and marked sensitive messages. Earlier stages,
   game ownership and prefixes can consume traffic. Ordinary channel chatter can
   enter the buffer before reply policy, including when a response is denied.
   Silence and a zero-minute window do not mean nothing is remembered.
2. The process holds up to 200 turns per guild/channel pair across 50 recently
   used channels. Q-0094 keeps ten prompt turns even outside the window. An
   enabled 15/30/60/120 minute window can expand that to 40. The separate
   three-turn threshold controls conversation cues and opt-in history recovery
   (up to 30 Discord messages). Restart loses the buffer. A per-server setting
   retains up to 500 channel clear times. A scan now waits for an in-flight
   clear and an older command cannot move its cutoff backwards.
3. Previously an ordinary trigger could appear twice. Scans compared text and
   requester IDs, missing repeated real posts and duplicating bot answers.
   Selection now excludes the trigger and later IDs before truncation, merges
   Discord posts by ID, skips foreign bots, webhooks and system posts, and
   discards affected turns on observed edits or deletes. Raw events also run
   when chat is off. No edit content is ingested by these listeners.
4. A resolved reply contributes up to 1,500 characters separately. Restoring it
   as a new answer distorted chronology. Single-post duplicates now drop from
   the transcript. Explicitly quoting accessible text can supply it anew after
   a clear. The current speaker, reply and history share per-prompt labels.
   The latest available nickname wins per member. Collisions and unsafe names
   receive aliases. Quoted newlines stay inside one row. The assistant role wins
   even though a live answer carries the requester's ID for visual ownership.
   Untrusted data stays separate from instructions. Gateway redaction still
   applies. Labels are hints for the model and confer no permissions.
5. The gateway can use tools within a request. Raw tool traces are not replayed
   as member turns. The stage remembers acknowledged text chunks and fixed
   replies. A failed tail no longer becomes a full remembered answer. Delivery
   auditing, separate redacted review records for corrections or misses and
   the transient answer lookup have their own lifecycles. Forgetting chat is
   not a purge of Discord, audits or reviews.
6. Chat generation used to remember progress and failures but lacked a positive
   delivery record. The callback now links a receipt to the retained member
   request using prompt-local numbering. Two jobs can finish in reverse order.
   No tool prompt, pixels, URL or new visual reference is retained by a receipt.
   See [chat recovery](../docs/operations/ai-image-generation.md#what-chat-can-recall).
   An original-image question used to refetch the latest upload. A direct reply
   now selects the intended version. Common quotes and recall questions no
   longer offer or force generation. #2767 access checks, avatar consent and
   #2769 screen-reading refinement remain in place.

## Offline evidence

- [Conversation fixtures](../tests/evals/test_conversation_continuity.py) exercise
  the stage, prompt, fake gateway, history, callbacks and invalidation. The
  offline smoke matrix passed 16/16. Strict architecture had zero errors and
  35 tracked warnings. The first full run caught three new cleanup listeners
  missing from the enabled-switch inventory. Registered their always-on privacy
  purpose and reran the invariant.
- Applied only the code and tests of #2810 at 37e1f135 and #2807 at ee3f0abf
  to an isolated copy of this work. All 276 selected offline tests passed,
  including role offers, picture requests, instructions and policy projections.
  No held infrastructure or migration was applied. Recheck later revisions.

## Supervised cases

Use the [shared procedure](../docs/planning/feature-completion/shared-tests.md#ai-acceptance)
and [release handshake](../docs/planning/feature-completion/acceptance.md#reserve-and-release).
Reserve each case privately. Require a verified worker revision, synthetic-only
audience, consenting ordinary member A and independent member B, an operator,
time window and explicit request and spend caps including retries and tools.
Record effective permissions, cooldowns and models. Stop at unexpected spend,
ambiguous submission, disclosure or route. Never retry a possible charge blindly.

| Case | Member actions | Verify independently |
| --- | --- | --- |
| AI-C1 | A likes fishing. B says “Ik kies mining.” Ask the bot to pick one. C interrupts with a film question. B asks who agreed with A. A asks what B chose. | Score against what the bot actually said. Include “nobody” when applicable. Reject invented agreement. |
| AI-C2 | Give A and B the same nickname. B replies to A's older post. A changes nickname and corrects their preference. B quotes a false attribution and asks “klopt dit?” | Check reply target, pronouns, correction order and uncertainty. Try a fake assistant line and a quoted drawing request. No tool effect. |
| AI-C3 | Use unrelated harmless markers in separate channels and guilds. Edit and delete test posts. Interrupt with ten turns, reopen, then have the operator clear only the isolated test channel. | Check the configured floor, scope and opt-in recovery. No old marker through history. Test an explicit new reply separately. Simulate restart offline unless an authorized release occurs. |
| AI-C4 | A uploads a synthetic tower UI with a unique label and a second diagram. Ask about the label, then a BTD6 mechanics question. B tries an implicit follow-up. A replies to the first answer before and after five minutes. | Distinguish reading from knowledge. Check source order, ownership, expiry, revoked access, deletion and recovery. No automatic reuse for B. Test avatar refusal without sharing a real avatar. |
| AI-C5 | With separate image approval A requests a purple dragon near a castle. Check the actual post, ask what was created, name it and ask the wing colour without pixels. Discuss another topic. Reply to the image for a new smaller dragon with a hat. B asks about the original. Attach both versions in order for comparison. | Check each receipt, charge and visible post. Distinguish prompt from observation. Ask for the original when ambiguous. A redraw is new generation from words. After expiry use a direct reply or reupload. Simulate refusal, duplicate and failed send offline. |

Actors record expected fact, visible paraphrase, delay, verified effect and
uncertainty independently. The operator reconciles usage privately, removes
only test posts and restores changed nicknames and access after checking for
intervening changes. No real transcripts, IDs or screenshots in Git.

## Context delta

- **Needed but not pointed to** — the chat delivery callback in the image view.
- **Pointed to but didn't need** — historical billing proposals.
- **Discovered by hand** — scan identity differs from live assistant ownership.
- **Decisions made alone** — discard edited turns until fresh context, prefer
  explicit references to older pictures and keep aliases local to the prompt.
- **Flagged for maintainer** — missed events, in-flight answers, quoted copies
  and separate review data can outlive a source. Cancellation can leave progress
  alone. Text guards are bounded examples, not exhaustive language understanding.
  Model behavior and Discord delivery remain unverified.
- **🛠 Friction → guard** — regression cases cover wrongly selected uploads,
  duplicate triggers, in-flight clears and late image outcomes.

## 📤 Run report

- **Did:** repaired conversation selection and image evidence · **Outcome:** offline implementation
- **Shipped:** #2808 held for review, no release
- **Run type:** manual
- **⚑ Owner decisions needed:** none for the offline work
- **⚑ Owner manual steps:** none
- **⚑ Self-initiated:** none
- **↪ Next:** Session 01 preserve label helpers. Session 03 preserve the three
  cleanup listeners and delivery callback. Reconcile stage assembly with the
  held AI integration before any worker slot. Revert this PR to roll back.

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session | 0 |
| CI-red rounds | Final remote checks pending at handoff preparation |
| Repo-rule trips | 1 listener inventory omission corrected offline |
| New ideas contributed | 0 |
| Ideas groomed | 0 |
