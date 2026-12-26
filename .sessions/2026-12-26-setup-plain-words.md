# 2026-12-26 — Plain words for setup suggestions

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** claude · opus-5.6 · low · feature build
- **📍 Venue:** owner laptop (Windows) and the owner's Discord app, in the Acceptance server only

## ⟲ Previous-session review

#2715 shipped with only tests behind it; pressing it live took five minutes and showed that a correct answer can still look
broken: zero suggestions came with five buttons. Improvement: look at the empty state of a screen as well as the full one.

## What was done

- **Live check of #2715** as the server owner. `/setup-describe` used channel names only and said so. **Can this work?** said
  "nothing to check" for an empty draft, and "3 of 3 will not work" for three prepared logs because SuperBot has no Manage
  Channels there. It also noticed that the draft was newer than the screen. The three rows were removed again. Nothing was
  applied and no AI was asked.
- **No suggestions** is now one screen with the reason and the next step, without buttons. With suggestions only the
  buttons that do something are there.
- **Plain words** in the suggestion screens and in "SuperBot is not allowed to make a channel here": features and slots have
  the same names as on the check screen, and no `binding`, `subsystem`, `deterministic` or `existing resource`.

## Context delta

- **Decisions made alone:** Accept, Deny and Edit keep their names (Q-0048).
- **Weak point:** the screen "This is what the AI gets to see" was not seen live: no server where it was tried uses an
  outside AI for setup.
- **Left as it is:** the older `/setup-hub` still says "audited mutation pipelines" and "staged ops".

## 💡 Session idea

A test that opens every setup screen with nothing in it and fails when a button there can only answer "nothing to do".

## 📤 Run report

- **Did:** the live check and the change above. The count of technical words in setup went down and its limit with it.
- **⚑ Self-initiated:** none
- **⚑ Owner decisions needed:** none
- **↪ Next:** step 3 of the [plan](../docs/planning/website-stages-ai-help-plan-2026-12-26.md), the feature cards.

## 📊 Telemetry

| Metric | Value |
|---|---|
| New ideas contributed | 1 |
| Ideas groomed | 0 |
