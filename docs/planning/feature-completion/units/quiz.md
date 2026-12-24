# Quiz — completion certificate

> **Status:** `living-ledger` — per-unit completion certificate; updated as the unit is assessed /
> certified. Source + merged PRs win. System: [`../README.md`](../README.md).

> **Unit:** `quiz` · **Type:** game · **Family:** games
> **State:** ◐ assessed · **Assessed:** 2026-12-23 · **Certified:** —
> Source: `disbot/cogs/quiz_cog.py` · `disbot/views/quiz/` · `disbot/services/quiz/` ·
> `disbot/services/quiz_service.py` · `disbot/services/quiz_plan_service.py` · `disbot/utils/db/quiz.py` (migrations 114, 115, 118, 119) ·
> folio `docs/subsystems/quiz.md`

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
