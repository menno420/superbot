# 2026-12-22 — the AI mix-up came from seeing only three messages

> **Status:** `complete`
> **Run type:** owner-directed fix

- **📊 Model:** claude · opus-5.6 · high · code
- **📍 Venue:** owner laptop (Windows)

## Measured, with the bot's own prompt, 5 answers per question

- Current layout and Haiku 4.5, answer still in view: 25 of 25 right. The labels are not misread.
- Earlier messages as real user/assistant turns: worse on Haiku 4.5 (another member's opinion given to
  the asker, 3 of 5). Not done.
- Three messages in view, answer pushed out by follow-ups: 0 of 15 right. Ten in view: 15 of 15.
- Haiku 5.5 at low effort, ten in view: "you did, sort of" about its own words, 3 of 5. Not switched.

The live mistake itself was not captured, so three messages being the cause of it is likely, not proven.

## Change

`PROMPT_FLOOR_TURNS = 10` for what the model sees with the window off. BTD6 topic carry-over keeps 3.
About 0.03 cent more per answer. Seven more channel messages go to the AI company with a question.

Owner, 2026-12-22: "Yes, use 10 messages" (recorded in Q-0094).
