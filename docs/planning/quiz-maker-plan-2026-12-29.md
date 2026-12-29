# Quiz maker: members make quizzes, the bot runs them

> **Status:** `plan` — 29 December 2026. The owner asked for this written plan. Step 1 is built (PR 2849) and not yet tried live; steps 2 and 3 are not built.
> [NEXT-TASKS](../NEXT-TASKS.md) alone sets when.

## What the owner wants

A builder, in Discord or on the website, where members experiment with making their own games and
features, which then run in chosen channels. The quiz maker is the first, small version. It tests whether
people want to make things at all.

**One firm line:** a member or an AI never supplies code that the bot runs. They fill in data that the
existing quiz engine plays.

## The first version

1. Staff turn **Community quizzes** on and choose the channels where they may be played. Off by default.
2. A member presses **Make a quiz**, gives a subject, and gets 10 draft questions.
3. The member reads every question and can edit or remove it. A Discord form holds exactly the question,
   the right answer and three wrong ones.
4. The member sends it in. Staff see all questions and answers, then approve or refuse.
5. An approved quiz appears as a topic in that server only, and can be played or planned in the chosen
   channels.

Writing questions by hand works too, without AI. This also covers "a server's own questions", the first
next candidate in the [quiz guide](../subsystems/quiz.md).

## Decisions made for this plan (change any of them)

| Choice | Why |
|---|---|
| Discord first, website later | People play there, and one screen is less to build. |
| No leaderboard points, XP or records for community quizzes | The maker knows the answers, and easy quizzes would be farmed. |
| Staff approve before others see it | AI makes factual mistakes, and members can write anything. |
| Not part of "Everything mixed" | Server content should not slip into the built-in mix. |
| Editing an approved quiz sends it back to staff | Otherwise approval means nothing. |
| 3 drafts per server per day, 12 quizzes kept | Same limits as AI adventures (`services/adventure/config.py`). |

## What to reuse

- **Rules and checks:** `Question` and `problem()` in `services/quiz/questions.py`. Matches already keep
  their own copy of the questions, so an edit never changes a running quiz.
- **AI drafting:** follow `services/adventure/inventor.py`: the model fills a fixed form, the subject is
  never an instruction, the safety check runs on the text, and a draft that fails is not shown.
- **Per-server content:** `services/adventure/library.py` shows the pattern.
  `services/quiz/topics.py` has one global table, so lookups need the server from now on. This is the main
  code change: menus, settings, planned quizzes and scores all read that table.

New pieces: one table for quizzes and one for their questions (next free migration number; check open
drafts), one AI task, the maker and review screens, and removal in `guild_lifecycle.py` and member data
deletion.

## Steps

| # | Step | Done when |
|---|---|---|
| 1 | Server quizzes written by hand: storage, form, staff approval, channels, play | A second server cannot see it; an unapproved or edited quiz cannot be played; no points are stored |
| 2 | **Draft with AI** | Unsafe or malformed drafts are never shown; limits hold; AI off leaves hand writing working |
| 3 | Try it on the test server, then one real server for two weeks | The numbers below |

## Which model

Try Claude Haiku 5.5, GPT-6 Luna and GPT-6.2 Sol on 10 subjects, including Dutch and BTD6. Count wrong,
ambiguous and unsafe questions by reading them. Pick the cheapest that is good enough. At a few thousand
tokens per draft, even the largest of the three is estimated under $0.10 a draft. This is not measured.

Before an OpenAI trial: finish the `gpt-4o-mini` retirement work, and check that
`providers/openai_provider.py` sends GPT-6 models the right output-limit field (on 29 December it only
recognises `gpt-5`). The owner's included OpenAI credits expire monthly and apply only if the bot's key
belongs to the linked organisation. That is not verified. Paid trials need his yes.

## Did it work?

After two weeks on one server: how many members made a quiz, how many made a **second** one, and how often
community quizzes were played. If hardly anyone makes a second, stop here and do not build other builders.

## Not in this version

Website editor, sharing between servers, pictures, typed answers, rewards, other game types, custom
commands.
