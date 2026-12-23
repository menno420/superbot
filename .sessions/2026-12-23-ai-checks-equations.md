# 2026-12-23 — the AI checks its equations before posting them

> **Status:** `complete`
> **Run type:** feature · owner-directed live

- **📊 Model:** opus-5.6 · low · feature build
- **📍 Venue:** cloud-container
- **🔗 Session:** [session_01QRypXWXiviJAJbgQCBqUYR](https://claude.ai/code/session_01QRypXWXiviJAJbgQCBqUYR)

## Order

Owner, live: "make SuperBot check its equations before posting them"

## What was done

- The counting game's calculator moved to `utils/written_maths/`, so `services/` may use it. `equation_values`
  is new: it reads symbols only, no words, and gives the value of each side of an `=`.
- `services/ai_equation_check.py`, called from the natural-language stage for general answers only:
  a wrong item in a mostly right list is left out, without a second model call; a mostly wrong list or a
  wrong sum in a sentence makes the model answer once more; what is still wrong gets its real value or a `≠`.
- It leaves alone what it can't read completely, what a word before or after it changes ("half of 10 + 2
  = 7"), lines that say an equation is wrong, the member's own equation, and notation with two readings.

## Tried on real answers

Twelve answers from `gpt-4o-mini` (the bot's own test key; the free Gemini key was over its quota). Of the
15 "equations equal to 145" ten were wrong, and the check found exactly those ten. It changed nothing in the
algebra, proof, code, money and temperature answers. The first run found a harmful mistake in the check
itself (LaTeX cut in half), which is now a test. Not tried in Discord.

## Review

One Codex round on the draft: seven P2 findings, all real, all fixed with its examples as tests. Among them
a correct `2 * 3 = 2 (1 + 2)`, `3!! = 3` and `- 2 + 1 = -1` that would have been changed. A second, automatic round found two
more (`3! = 5!` "corrected" to `3! = 6!`, and `1 + 2 + ... + 128 = 255` read as an even row); both fixed.

## Limits

- Only equations with an `=`. "17 times 23 is 401" in words is not checked.
- A joke such as `2 + 2 = 5` gets corrected, unless the line says it is wrong or a joke.
- A wrong sum in a sentence costs one more model call.
- Bloons answers are left out: game prices are rounded in a way that plain maths calls wrong.

## Previous-session review

`2026-12-23-counting-codex-findings.md` fixed three findings that arrived after the merge. This PR stayed
a draft until its checks and review were read, which is the improvement that card asked for.

## 💡 Session idea

Offer the calculator to the model as a tool, so it can work out a sum before writing it instead of being
corrected afterwards. New AI tools need the owner's go, so this is an idea only.
