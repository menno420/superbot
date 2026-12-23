# Quiz — folio

> **Status:** `living-ledger` (area index). Source + `docs/current-state.md` win.
> **Last updated:** 2026-12-23 (built that day, owner-directed: a quiz *"reusable across all kinds of
> themes"* and *"easily expandable by adding more sources of information"*).

## What & where

- **Questions (pure):** `disbot/services/quiz/questions.py`: what a question is, and the draw.
- **Topics:** `disbot/services/quiz/topics.py`: the one table of topics. Written packs are in
  `disbot/data/quiz/*.json`; `btd6_questions.py` and `limbus_questions.py` make questions from the bot's
  own data, so a new game version changes them by itself.
- **Rules (pure):** `disbot/services/quiz/match.py`: the modes (`MODES`) and the scoring of one match.
- **Server settings:** `disbot/services/quiz/config.py` + `disbot/cogs/quiz/schemas.py`.
- **Rows (the only write seam):** `disbot/services/quiz_service.py`, `disbot/utils/db/quiz.py`,
  migration `114_quiz.sql`.
- **Screens:** `disbot/views/quiz/`: `menu.py`, `solo.py`, `group.py` (duel and channel quiz),
  `admin.py`, `render.py`.

## Commands

| Command | Does |
|---|---|
| `!quiz`, `/quiz` | The menu: quick play, choose, challenge, with everybody, leaderboard, my scores |
| `!quiz bloons`, `/quiz topic mode` | Start at once, alone |
| `/quiz opponent` | Challenge a member |
| `!quizadmin`, `/quizadmin` (Manage Channels) | Start or stop a channel quiz, choose the topics, who may start |

## Add a topic

1. A file `disbot/data/quiz/<key>.json` (copy the shape of `norse.json`), or a function that returns
   `Question`s from data the bot already has.
2. One `Topic(...)` line in `topics.py`.

The menus, modes, settings and tests pick it up. A test fails when a question has too few or double
options, or an answer that does not fit on a button. A new **mode** is one `Mode(...)` row.

## How it behaves

- Everybody gets the same question at the same time. The first answer counts. What you picked is told to
  you privately; the right answer comes when the round ends.
- A match keeps the questions it drew, so a data update never changes a running quiz.
- A tie for first place gets up to three extra questions for the tied players; then it is shared.
- Questions from a member's last eight quizzes come back only when the rest has run out.
- One group quiz per channel, three per server. Three questions without any answer end it.
- A running quiz does not survive a restart (ADR-002): it is cancelled, nothing is counted, and its
  message says so. Results are stored once, together with the game XP (1 + right answers, from three
  right, under the shared daily cap). Practice counts for nothing.

## Decisions made alone (reversible)

- Every member may start a channel quiz; staff can change that (`members_can_host`).
- Multiple choice only, no stakes, and no coins as a reward.
- `!trivia` stays as it was and points to `!quiz`. Its 25 lines have no wrong answers, so they were not
  converted; the general pack was written anew.
- The text about Sinking in the Limbus data is not used in questions: it reads the same as Burn and
  needs a check against the game.

## Next candidates

1. **Quizzes on a schedule**: once at a time, or every so often. A schedule has to survive a restart.
2. **Knockout tournaments** on top of `GroupQuiz`: brackets, byes, a final.
3. **A server's own questions**, added by staff.
4. Typed answers, teams, a daily quiz, more topics (Greek mythology, other games).
