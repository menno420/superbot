# 2026-12-27 — Compare paired synthetic AI trials under per-hop limits

> **Status:** `complete`
> **Run type:** manual

- **📊 Model:** GPT-6 · implementation
- **📍 Venue:** GitHub cloud connector, base 405457bc. No workstation or paid calls.

## ⟲ Previous-session review

#2730 established the reserve and baseline. Preserve Haiku pending paired evidence.

## Context delta

Extends tests/evals with paired scheduling, a synthetic matrix and metered SDK client injection. Only use run_live with separately verified bounds and isolated clients. No credential lookup or live execution in CI. Review preflight and human scoring before any pilot.

## Verification

Synthetic checks submitted to GitHub Actions. Check the latest commit before review.
No local Python run, production verification or authorized rollout.

## 💡 Session idea

Add the adapter revision to every benchmark record to distinguish transport changes.

## 📤 Run report

- **Did:** Compare paired synthetic AI trials under per-hop limits · **Outcome:** partial
- **Shipped:** draft branch ai-paired-trials, no merge
- **Run type:** manual
- **⚑ Owner decisions needed:** review and separate approval before paid trials
- **⚑ Owner manual steps:** none
- **⚑ Self-initiated:** none
- **↪ Next:** verify CI and remaining gates in the draft description.
