# 2026-12-26 — Portrait trial

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** claude · opus-5.6 · low · feature build
- **📍 Venue:** owner laptop (Windows)

## ⟲ Previous-session review

My SuperBot changed what a helper returned while another page still used the old form; a test caught it, the type check
did not. Improvement: search for every user of a helper before changing its answer.

## What was done

Row 8 of the [plan](../docs/planning/visual-experience-plan-2026-12-26.md): members of the Showcase server can have a
portrait drawn for their own SuperBot card. [How it works](../docs/operations/ai-image-generation.md#portraits-for-member-cards-trial).

## Context delta

- **Discovered by hand:** the safety scores say nothing about who is in a picture, so there is a third check that needs
  a clear yes that the character is invented.
- **Decisions made alone:** the server list is in the code, not a setting that would do nothing in other servers; a
  report hides at once; a member cannot replace a reported portrait; the description is not kept.
- **Weak point:** a member who leaves while the bot is offline keeps a row until the bot leaves the server or they are
  removed by staff.

## 💡 Session idea

Let a member use their portrait in adventures too, as the hero in the scene list.

## 📤 Run report

- **Did:** the trial, its safeguards and a script that measures 60 descriptions.
- **⚑ Self-initiated:** none
- **↪ Next:** measure, look at real pictures, and the owner decides whether it opens up.

## 📊 Telemetry

| Metric | Value |
|---|---|
| New ideas contributed | 1 |
| Ideas groomed | 0 |
