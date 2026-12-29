# 2026-12-29 - Quiz maker step 1

> **Status:** `complete`
> **Run type:** manual
> 📊 Model: Claude Sonnet 5.6
> 📍 Venue: owner's Windows laptop (PR 2849)

## What was done

Step 1 of [the quiz maker plan](../docs/planning/quiz-maker-plan-2026-12-29.md): members write quizzes by hand in a
private screen, staff approve them, and approved quizzes are a topic in the chosen channels. Data only, no AI,
no points. Migration 142: numbers may not have gaps, so the held AI PRs with 142 and 143
have to renumber. Folio: [quiz](../docs/subsystems/quiz.md).

## Verification

- `tests/unit/db/test_community_quizzes_database.py` against a real Postgres (the `pgserver` package), with the
  quiz and trivia tests: passing. Added to the CI Postgres job.
- ruff, mypy, architecture, consistency, audit-seam and docs checkers: clean.
- The full suite does not finish usefully on Windows (many errors from the laptop, not sorted out); CI is the
  full run.
- Codex: three findings (hidden links in member text, practice without an approval check, a staff page turn
  adopting a newer text), all fixed with tests; the second and third (after the CI fixes) found no major issues.
- Not tried live.

## Decisions made alone (reversible)

- Turning the feature on is choosing channels; there is no separate switch.
- A member's quizzes are removed when they leave the server, approved ones too.
- No endless run or trivia for community quizzes, because both keep scores.
- 3 to 20 questions; 12 quizzes per server (the plan's number), no per-member limit.

## Flagged for maintainer

- One member can fill all 12 places; staff can remove any quiz.
- A leave while the bot is down is missed.
- The news entry announces the feature to servers with news turned on.

## Context delta

- Needed but not pointed to: the CI code-quality job stops at the born-red gate, so no full test run happens on
  GitHub until the card is closed.
- Pointed to but didn't need: nothing.
- Discovered by hand: member data deletion is per store (portraits go on leave); there is no general command.
- Friction → guard: none shipped.

## Previous-session review

The plan card was short and accurate, and its warning to check open drafts for migration numbers was needed.

## 💡 Session idea

Let the maker press **Try it** on their own draft, privately and unscored, so wrong answers are found before
staff read it.
