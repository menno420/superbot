# 2026-12-29 — Portrait check moves to GPT-6 Luna

> **Status:** `complete`
> **Run type:** owner-directed change

- **📊 Model:** sonnet-5.6
- **📍 Venue:** Claude Code on the owner's Windows laptop

## Arc

The owner approved a small paid measurement. On `gpt-6-luna`, 34 of 34 invented characters passed and
53 of 53 others were refused three times out of three. The portrait question now goes to Luna; the fight
question is unchanged. Shipped in #2844 with the retirement fix. Codex found no major issues.

## ⟲ Previous-session review

The retirement card left this question open with a script that could already take a model, which made the
measurement a one-line temporary change. The workflow itself has no model input.

## Context delta

- **Needed but not pointed to:** none.
- **Pointed to but didn't need:** none.
- **Discovered by hand:** the evals workflow can be run from a temporary branch to measure another model.
- **Decisions made alone:** switch the check once the measurement was clean.
- **Weak point:** one run on a small set; no portrait made live yet.

## 💡 Session idea

Give the evals workflow a model input, so a measurement needs no temporary branch.

## 🛠 Friction → guard

`none`.

## 📋 Run report

- **Did:** measured, switched the portrait question, updated tests and the picture guide.
- **Outcome:** 1,544 offline tests; measurement run 52517714213.
- **Owner decisions needed:** none for portraits. Fights need a measuring script and set before 14 January.
- **Next:** live check on #2838.
