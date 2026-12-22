# 2026-12-22 — the AI trusts what it saw in an earlier picture

> **Status:** `complete`
> **Run type:** owner-directed fix

- **📊 Model:** claude · opus-5.6 · high · code
- **📍 Venue:** owner laptop (Windows)

## Live check of #2512

- Right: the AI knew that its earlier answer was its own.
- Wrong: the remembered note "a picture that is not shown again" made it withdraw that correct answer.
  The note is now neutral, and the rules say its earlier answers were given while it could see.
- Still wrong: it called a sideways movement diagonal. The stills are correct (checked), so this is
  the model. The rules now ask to check height and left/right separately.
