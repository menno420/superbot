# 2026-12-29 — Three AI model tiers and newer defaults

> **Status:** `complete`
> **Run type:** owner-directed

## Previous-session review

The quiz-maker and Luna work (#2844, #2849) is deployed with its live boxes in
#2838 unticked. Its handoff correctly said no real Luna chat call had been made.
Improvement: record whether each new model has ever answered a real call.

## Implementation and verification

The owner asked for two or three request types with one default model each and no
old models left. Quick, smart and safety tiers replace the per-task tables;
`/ai routing` shows one line per tier. Offline AI tests, ruff, mypy, consistency
and docs checks passed. No real provider call was made. PR #2858 lists the live
checks.

## Context delta

- **Needed but not pointed to:** `/ai routing` is what the owner means by "configuration".
- **Discovered by hand:** a server's stored policy outranks env routing; the ownership doc said the reverse.
- **Decisions made alone:** Sol for the smart OpenAI tier; old per-task variables still read.
- **Flagged for maintainer:** removing the two chat/BTD6 variables on Railway needs his yes.

## 💡 Session idea

An owner-only "test the three models" button that makes one tiny call per tier, so
a missing model permission shows before a member meets it.

## 📤 Run report

Opened #2858. Deploy happens on merge; live acceptance is a separate session.
