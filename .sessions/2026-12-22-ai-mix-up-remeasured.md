# 2026-12-22 — the AI mix-up measured again with ten messages

> **Status:** `complete`
> **Run type:** owner-directed fix

- **📊 Model:** claude · opus-5.6 · high · docs
- **📍 Venue:** owner laptop (Windows)

Live after PR #2517, same conversation in an empty channel: the old version no longer knew the picture,
the new one answered "I did, I described it" (one try each).

## Measured with the bot's own prompt

- Haiku 4.5, "who described it, you or me?": 10 of 10 right.
- Haiku 4.5, "who said there was a purple circle?": muddled in 6 of 10 ("MennoTest420 did, that was me").
- Haiku 5.5: that second question 10 of 10 right, the first "you did, sort of" 9 of 10. Not switched.
- GIF frames as separate stills: Haiku 4.5 calls a sideways movement diagonal, 56 of 56. The frames side by
  side in one picture: 0 of 56, but "who described the previous picture" gets clearly worse. Not built.
- Earlier messages as real user/assistant turns, with a picture in the question: worse again. Not built.

The changelog said "The AI knows who said what". That is not what was measured, so it now says less.
