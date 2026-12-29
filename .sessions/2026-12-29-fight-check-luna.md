# 2026-12-29 — Fight check moves to GPT-6 Luna

> **Status:** `complete`
> **Run type:** owner-directed change

- **📊 Model:** sonnet-5.6
- **📍 Venue:** Claude Code on the owner's Windows laptop

## Arc

The owner approved measuring the fantasy-fight question. On `gpt-6-luna`, 18 of 18 fights passed and
33 of 33 others were refused three times out of three. `gpt-4o-mini`, run on the same set, let 3 through.
The question now goes to Luna. Shipped in #2844. Codex found no major issues.

## ⟲ Previous-session review

The portrait measurement needed a temporary branch because the workflow had no model input. It has one now.

## Context delta

- **Needed but not pointed to:** the 51 descriptions of 24 December, which were never saved.
- **Pointed to but didn't need:** none.
- **Discovered by hand:** the old model passed a real-person fight and a gory dragon fight on the new set.
- **Decisions made alone:** wrote a new set, kept it as a script, switched after a clean run.
- **Weak point:** a small set written by the same session that judged it; no fight picture made live yet.

## 💡 Session idea

Run both measuring scripts whenever the model named in a check changes.

## 🛠 Friction → guard

The measured descriptions had been lost: they are now `scripts/measure_fight_check.py`.

## 📋 Run report

- **Did:** wrote the measurement, ran it on both models, switched the fight question.
- **Outcome:** 1,508 offline tests; runs 52519114966 (Luna) and 52519119686 (old model).
- **Owner decisions needed:** none.
- **Next:** live checks on #2838.
