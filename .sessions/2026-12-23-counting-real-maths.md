# 2026-12-23 — counting: accept maths the way people write it

> **Status:** `complete`
> **Run type:** runtime improvement · owner-directed live

- **📊 Model:** opus-5.6 · low · runtime improvement
- **📍 Venue:** cloud-container
- **🔗 Session:** [session_01QRypXWXiviJAJbgQCBqUYR](https://claude.ai/code/session_01QRypXWXiviJAJbgQCBqUYR)

## Order

Owner, live, with screenshots: "Find out if you can improve the counting cog and it's parser.
These equations were not accepted, only the simplest ones are."

## Previous-session review

`.sessions/2026-12-20-counting-spaced-emoji.md` added logging of rejected counts, so a misread symbol can
be looked up. It did not look at the maths itself: `5^2+1` was read as 125 and nobody had noticed.
Improvement: when a parser accepts input, test the *value* of mixed expressions, not only one operator each.

## What was found

- Everything outside `+ - * / ^ ! ( )` and named functions was refused: `√`, the real minus sign `−`,
  `÷`, `log₂`, `sin²`, `⌊⌋`, `|x|`, `Σ`, `∫`, `1 + 2 + … + 16`.
- Some accepted maths gave the wrong number: `5^2+1` = 125, `e^ln(140)` = 139, `twenty 5` = 205,
  `XIV-IV` = 18.
- One message could freeze the whole bot (bug book, newest entry).
- Two of the equations SuperBot suggested for 140 are wrong and stay refused: `7! - 460` is 4580 and
  `Σ(1…16) + 36` is 172.

## What was done

- New `cogs/counting/expression.py`: a small grammar in place of Python's own syntax tree, with one work
  limit per message. `parsing.py` only turns text into tokens.
- `!count_rules` shows ten examples; a test checks that each one really counts. The screen moved to
  `cogs/counting/rules.py`, because the cog file was at its size limit.
- Changed on purpose: a number next to a function or constant now multiplies (`2π`, `2√9` = 6); it added
  before. Two plain numbers side by side still add up (`100 25` = 125).

## Verification

Full suite, mypy, lint and the architecture check. About 215,000 random classic expressions compared with
the old parser: in the differences I read, the new value was the right one (Roman subtraction). About
430,000 random symbol strings: no exception, slowest 0.12 s before the limit was halved, 0.08 s after.
Not tried in Discord itself.

## 💡 Session idea

Let the AI check its own sums: SuperBot could run a suggested equation through this evaluator before
posting it. Two of the lines it posted on 2026-12-23 were wrong.
