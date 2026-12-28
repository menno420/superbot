# 2026-12-28 — A ready-made list can be picked twice

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** opus-5.6 · low · bug fix
- **📍 Venue:** owner laptop, with the owner.

## ⟲ Previous-session review

The ready-made lists (#2772) work live. The review of that change had guessed this bug from reading; one click in Discord showed it.
Improvement: try a menu that opens a window twice in a row, because Discord remembers the choice.

## What was done

- `!automod`, New word list: after closing the window, picking the same list again did nothing. The panel now draws a fresh menu as
  soon as the window opens. Before the fix, pressing New word list again was the way out.
- The live results of the ready-made lists are in the plan.

## Context delta

- **Known:** Discord sends no event when a menu's current choice is picked again. Other menus that open a window can have the same.

## 🛠 Friction → guard

The panel test checks that the menu is a new one after a choice.

## 💡 Session idea

Look for other menus that open a window without drawing themselves again.

## 📤 Run report

- **Did:** a ready-made list can be picked twice · **Outcome:** shipped
- **⚑ Self-initiated:** found in the live test of #2772
- **⚑ Owner decisions needed:** none
- **⚑ Owner manual steps:** none
- **↪ Next:** ready-made sets for the filters, or lists by AI. Both wait for a yes.

## 📊 Telemetry

| Metric | Value |
|---|---|
| New ideas contributed | 1 |
| Ideas groomed | 0 |
