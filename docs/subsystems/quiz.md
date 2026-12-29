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
- **Levels and help (pure):** `disbot/services/quiz/levels.py`.
- **Server settings:** `disbot/services/quiz/config.py` + `disbot/cogs/quiz/schemas.py`.
- **Rows (the only write seam):** `disbot/services/quiz_service.py`, `disbot/utils/db/quiz.py`,
  migrations `114_quiz.sql` and `118_quiz_levels.sql`.
- **Screens:** `disbot/views/quiz/`: `menu.py`, `solo.py`, `group.py` (duel and channel quiz),
  `admin.py`, `render.py`.

## Commands

| Command | Does |
|---|---|
| `!quiz`, `/quiz` | The menu: quick play, choose, challenge, with everybody, leaderboard, my scores |
| `!quiz bloons`, `/quiz topic mode` | Start at once, alone |
| `/quiz opponent` | Challenge a member |
| `!quizadmin`, `/quizadmin` (Manage Channels) | Start, plan or stop a channel quiz, choose the topics, who may start |

## Add a topic

1. A file `disbot/data/quiz/<key>.json` (copy the shape of `norse.json`), or a function that returns
   `Question`s from data the bot already has.
2. One `Topic(...)` line in `topics.py`, with a `scene` for its background.

The menus, modes, settings and tests pick it up. A test fails when a question has too few or double
options, or an answer that does not fit on a button. A new **mode** is one `Mode(...)` row.

## Levels (owner-directed, 2026-12-23)

One choice decides everything, so nobody has to read up: *Easy always helps, Normal helps three times, Hard
never.*

| | Easy | Normal | Hard |
|---|---|---|---|
| Questions (their own difficulty) | 1, 2 | all | 2, 3 |
| Time, with the server's 20 seconds | 30 | 20 | 12 |
| Help per quiz | every question | 3 | none |
| Points per right answer | 1 | 2 | 3 |

- **Help** is *Remove a wrong answer* and *English names*. Each kind costs one per question; asking for the
  same one again is free. Practice always has help, because it has no score. Every player has their own.
- In a group, help comes as a private copy. On Easy the names in it follow the quiz; on Normal the copy
  goes away with its question. A removed answer that is pressed anyway is refused, not counted.
- A member's last level is kept (`quiz_levels`) and used by Quick play, `!quiz bloons` and `/quiz`. A
  planned quiz keeps its own level and never changes somebody's.
- **The leaderboard counts points**, not right answers. What was answered before levels counts as Normal
  (migration 118 doubled it). During a match a right answer is still one point, because all play the same
  level; *Race to 5* depends on that.
- After a quiz with a set number of questions and 80% or more right: **Try Normal** or **Try Hard**. After
  any mistake: **Practise my mistakes**, the same questions without clock or score.
- `quiz_plans.difficulty` holds the level; empty and 2 are Normal.

## The endless run (owner-directed, 2026-12-23)

- The mode `survival` (the key in stored rows stays) is now **Endless run**: every question of the chosen
  topic, then a random next topic, until the lives are gone. No question comes twice in one run.
- Lives come from the level: Easy 3, Normal 2, Hard 2. Time and help are those of the level; Normal's three
  helps are for one topic.
- Finishing a topic gives one life and all helps back (never more than at the start).
- **Hard does not wait**: after 5 seconds the next question comes by itself, in every solo quiz with a
  clock. **Next** is still there for who is faster. Practice always waits. In a group quiz the pause is
  5 seconds on Hard and 6 on the other levels.
- With others the last one left wins, with the lives of the level.
- The record is per level and only for runs alone (`quiz_matches.level`, migration 119). It shows at the
  end, under **My scores**, and on the board *Quiz: endless run* (`!lb runs`), where all levels together
  are compared by points. A record is not a sum, so that board has no weeks and no weekly winner.

## Trivia (owner-directed, 2026-12-23)

- `!trivia` (or `!trivia norse`, or the button on `!generalmenu`) posts one question for the whole channel:
  `views/quiz/trivia.py`, mode `TRIVIA`. Nobody joins; everybody has one try for 60 seconds.
- The first right answer gets the points of Normal (2), on the quiz board and its topic. Wrong answers count
  as asked, as in every quiz.
- One open question per channel. **Another one** asks the next, once per question.
- It is stored as a group quiz, so the restart clean-up is the same. It does not count as a quiz in **My
  scores**, and a member's last 80 trivia questions are avoided next to their last 8 quizzes.

## Names in other languages (owner-directed, 2026-12-23)

- A question writes names in the language they come from (Óðinn, Víðarr). `data/quiz/names/<topic>.json`
  has the same names in other languages; `services/quiz/names.py` puts them in. The match, the scores and
  the stored questions never change.
- **English names** is under a question when something on it would change. It is one of the two helps, so
  the level says how often (see below). Alone, it swaps the names in place. In a group it gives a private
  copy, because everybody shares one message; after 15 minutes Discord closes that copy.
- After each answer both names are shown: *"The answer is **Víðarr** (English: Vidar)."*
- Only the name goes in the file, never its meaning: that could give the answer away. A test checks that
  no name does, and that none is missing.
- Another language: one line in `LANGUAGES` and its names in the file. Another topic: one file.
- Old Norse names use the usual modern spelling (ö for ǫ), and an English name is the best-known form.

## How it behaves

- Everybody gets the same question at the same time. The first answer counts. What you picked is told to
  you privately; the right answer comes when the round ends.
- Two presses at the same moment (two devices) start one quiz, not two on one message.
- A match keeps the questions it drew, so a data update never changes a running quiz.
- A tie for first place gets up to three extra questions for the tied players; then it is shared.
- Questions from a member's last eight quizzes come back only when the rest has run out.
- One group quiz per channel, three per server. Three questions without any answer end it.
- A running quiz does not survive a restart (ADR-002): it is cancelled, nothing is counted, and its
  message says so. Results are stored once, together with the game XP (1 + right answers, from three
  right, under the shared daily cap). Practice counts for nothing.
- When the result is stored but cannot be shown, the message says that the scores are saved.

## Pictures

- Above a question: the topic's background, how far the quiz is, and the score. A mixed quiz changes
  background with each question. The question itself stays text.
- A sprint has no picture during play, because sending one costs time; every quiz gets a result picture.
- The answer count is an edit without the file: Discord keeps the picture that is there.
- The style is the server's, shared with the leaderboards: see [`leaderboard.md`](leaderboard.md).

## Community quizzes (built 2026-12-29, not yet tried live)

Step 1 of [the quiz maker](../planning/quiz-maker-plan-2026-12-29.md): members write quizzes, staff approve them.

- Off until staff choose channels in `/quizadmin` → **Community quizzes** (setting `community_channels`).
- **Make a quiz** on the quiz menu opens a private screen. A quiz is data only: title and 3 to 20 questions of
  one right and three wrong answers. A server keeps 12.
- `services/quiz/community.py` (pure), `services/community_quiz_service.py` (writes, and what may be played),
  `views/quiz/community.py` (maker and review), migration 142.
- Topic key `community:<number>`. Every read names the server. Only `approved` is played; any edit makes it a
  draft again, and staff decide about the revision they read.
- Played solo, as a duel, for everybody and planned. Not: the mix, trivia, the endless run.
- Nothing is scored: no result, leaderboard points or XP. A group quiz keeps its `quiz_matches` row for the
  restart clean-up.
- A member's quizzes are removed when they leave (also while approved), and all of them when the bot leaves.
  A leave during a bot outage is missed.

## Planned quizzes

- `quiz_plans` (migration 115, `services/quiz_plan_service.py`): staff choose the quiz, then "starts
  after", "repeat every" and "time to join". Times are durations, so no time zone is needed; Discord
  shows the moment in everybody's own time.
- The cog asks every 15 seconds what is due, claims it, then posts the invitation. A crash in between
  skips one quiz and never doubles it. A quiz up to 30 minutes late still starts; later it is skipped.
- A busy channel makes it wait. Why a repeating quiz did not start is shown on the admin page.
- Nobody joins: the invitation is deleted, so a daily quiz does not fill a quiet channel.
- Limits: ten plans per server, at most one start per 30 minutes per plan.

## Decisions made alone (reversible)

- The knockout tournament is a game mode in which everybody plays at once and one wrong answer puts you
  out, instead of a bracket of duels: no byes, no waiting, and it can be planned like any other quiz.

- Every member may start a channel quiz; staff can change that (`members_can_host`).
- Multiple choice only, no stakes, and no coins as a reward.
- `!trivia` had 25 lines without wrong answers; since 2026-12-23 it asks a quiz question (see *Trivia*).
- The text about Sinking in the Limbus data is not used in questions: it reads the same as Burn and
  needs a check against the game.

## Live walkthrough (2026-12-23, test server, an owner and an ordinary member)

- Played (before levels): solo with right, wrong and late answers; sprint; a channel quiz with join, leave and result; a
  duel; a planned Knockout that the clock started and that moved on to its next time; remove a plan.
- Also seen: my scores, leaderboard, `/quiz`, staff-only on and off, a member refused on staff actions.
- Found and fixed: an expired menu painted its buttons over the screen after it (all menus); stopping
  between two questions asked one more.
- Played with levels: Easy, Normal and practice on Norse questions (both helps, names, points, **Try
  Normal**, **Practise my mistakes**), an endless run on Hard until the last life, its record and board, and
  an endless duel with private help.
- Found and fixed: Discord kept the old options of `/quiz` (the startup sync did not compare options and
  choices); a double click on **Next** could cost a help; after the last life it still said **Next**.
- Seen live on 2026-12-24: a restart during a solo question and during a quiz for everybody (the message says so,
  nothing counted); a planned quiz that waited through a restart and started on time; a topic switched off and on
  in `!quizadmin`; a second try after a wrong trivia answer refused; a run stopping by itself after three idle
  minutes; all 47 Easy questions of General knowledge in one run, after which Norse mythology followed.
- Found and fixed on 2026-12-24: a finished topic said "You get a life and your helps back" with all lives
  left and helps that never run out. It now names only what you got.
- Not tried live: more than two players (covered by tests).

## Next candidates

0. Count per question how many had it right, so a wrong difficulty shows (needs many players first).

1. **AI drafting** for community quizzes (step 2 of the quiz maker plan).
2. A role to ping, and a prize, for a planned quiz.
3. Typed answers, teams, a daily quiz, more topics (Greek mythology, other games).
