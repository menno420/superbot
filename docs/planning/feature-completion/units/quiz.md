# Quiz — completion certificate

> **Status:** `living-ledger` — per-unit completion certificate; updated as the unit is assessed /
> certified. Source + merged PRs win. System: [`../README.md`](../README.md).

> **Unit:** `quiz` · **Type:** game · **Family:** games
> **State:** ◐ assessed · **Assessed:** 2026-12-23 · **Certified:** —
> Source: `disbot/cogs/quiz_cog.py` · `disbot/views/quiz/` · `disbot/services/quiz/` ·
> `disbot/services/quiz_service.py` · `disbot/services/quiz_plan_service.py` · `disbot/utils/db/quiz.py` (migrations 114, 115, 118, 119) ·
> folio `docs/subsystems/quiz.md`

## 29 December · Held [#2879](https://github.com/menno420/superbot/pull/2879) in review for #2875

Source, automated fixtures and independent peer review on the [combined code](https://github.com/menno420/superbot/commit/20d343de8af288a56e94d1106129b69275113e69). See [handoff](../../../../.sessions/2026-12-29-qa29-deep.md) for evidence boundaries. No new live verdict.

A simulated locked or archived thread could pass posting checks. Trivia and Group Quiz now use the same effective access check as adventure lobbies before reservation. Tests include missing membership, unavailable guild, voice and stage chats.

- [ ] Start both quiz types in an open post. Revoke access, verify a refusal without a stuck reservation and retry after restoring permissions. Verify a participant cannot open staff controls.

## Rubric (game)

- [x] **Core promise delivered** — four topics; alone, as a duel, or with the whole channel.
- [ ] **Every best-in-class sub-option exists** — not built:
  typed answers, a server's own questions.
- [x] **Fair** — one answer per question, private until the round ends; the questions are fixed at the start.
- [x] **Settles once** — a result is stored in the transaction that ends the match.
- [x] **Restart is honest** — a running quiz is cancelled and its message says so (ADR-002).
- [x] **Panel and routes** — `!quiz`, `/quiz`, `!quizadmin`, `/quizadmin`, Help hook, Games hub child.
- [x] **Authority** — the admin page and stopping somebody's quiz need Manage Channels.
- [x] **No pings** — only the member who is challenged.
- [x] **Behavior tests** — `tests/unit/cogs/test_quiz.py`, `tests/unit/services/test_quiz_*.py`.
- [x] **Live walkthrough recorded** — 2026-12-23, two accounts, see the folio.
- [ ] **Owner ✔** — pending.

## 30 December · QA33 supervised results

On c490e6b6 the ordinary account reached Quiz through Games, opened My
scores with no prior result, and returned via Quiz menu to Games.
On b45144f1 two accounts played five General knowledge questions at Normal.
A repeated Join and a repeated answer each received a private explanation.
Only the first answer counted. One player timed out once and answered the
next question. Both clients agreed on the 5–4 result. The leaderboard
showed 10–8, consistent with two leaderboard points per correct answer.
The finished count increased by one with no match left open. The setup
screen could make the leaderboard distinction clearer. A deliberate client
disconnect and reward retries remain unverified.

## 31 December · QA35 supervised results

[Discord check on worker d5f16a87](https://github.com/menno420/superbot/issues/2838#issuecomment-8257949722)

Two players finished both modes. Fastest Finger ended 3–0 and the leaderboard
increased by 6–0. A second attempt after a wrong answer was refused privately.
The first answer stood. A browser reload returned to the same question.
Classic ended 5–4 and the leaderboard increased by 10–8. The finished count
rose by two with no open match. A worker interruption and the second player's
XP remain unverified.
