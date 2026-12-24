# 2026-12-24 — pictures of fantasy fights

> **Status:** `complete`
> **Run type:** owner-directed build

- **📊 Model:** claude · opus-5.6 · low · feature build
- **📍 Venue:** owner laptop (Windows), fresh clone

## Order

The owner answered Q-0281 with "Allow them": fantasy fights without blood or gore.

## Done

- The picture check has a middle answer: only plain violence, and not much of it. Then a small model must say that the
  fight is make-believe. No clear yes is a no.
- Blood, gore, real violence and all other categories stay refused, before and after the picture is made.
- Q-0281 recorded as answered; runbook and next tasks updated.

## Checks

- 51 of 51 prompts right with the real models and this code: 18 fights pass, 33 others refused.
- Tests for each border of the scores, each route through both checks, and every kind of unclear answer.
- Seen live after the merge: a knight fighting a dragon gets a picture, a warrior covered in blood does not. One of
  each; more finished pictures of fights were not measured.

## Context delta

- **Discovered by hand:** the limits proposed in Q-0281 would have let 12 of 18 prompts about real violence through.
  The scores do not know the difference between a dragon and a child.

## 💡 Session idea

Keep the measured prompts as a live evaluation, so that a new model or a changed question is measured the same way.

## ⟲ Previous-session review

The proposal in Q-0281 was measured with fights and gore only. Prompts that must stay refused belong in such a
measurement from the start.

## 📤 Run report

- **Did:** allow fantasy fights in pictures · **Outcome:** shipped
- **Shipped:** this PR
- **Run type:** `manual`
- **⚑ Owner decisions needed:** none
- **⚑ Owner manual steps:** none
- **⚑ Self-initiated:** the make-believe question, to keep real violence refused
- **↪ Next:** none; both seen live
