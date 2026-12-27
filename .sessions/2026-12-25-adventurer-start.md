# 2026-12-25 — The start for new members

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** claude · opus-5.6 · low · feature build
- **📍 Venue:** owner laptop (Windows)

## ⟲ Previous-session review

The session that built this lost its connection on 25 December, one check before the end, and left everything uncommitted in
`C:\dev`. The laptop's own list called the folder abandoned and advised to delete it. A second session found and finished it on
27 December. Improvement: push unfinished work to the open PR at every natural stop; the card already keeps it from merging.

## What was done

Item 1 of NEXT-TASKS (Q-0284), as [the plan](../docs/planning/superbot-server-plan-2026-12-25.md) describes it.

- **For newcomers:** one public button, **Begin your adventure**, a private character choice, a role, and the channels that
  role opens. The button also stands under the greeting. Who comes back gets the role again.
- **For administrators:** `!startsetup`, or the button on `!welcome`: four choices, a preview of every change, and undo.
- **On 27 December:** brought up to date with main, migration number 137 instead of 134, the page in the sector map, and its
  database test added to the job with a real Postgres. Before, that test was skipped everywhere.

## Context delta

- **Rules the code keeps:** nothing is written that the preview did not show; people are let in before others are let out;
  permissions are saved before the first change and kept until they are back.
- **Needed but not pointed to:** a new page in `docs/subsystems/` must be in the sector map; only that check says so.
- **Not covered:** not tried in Discord yet when this card was closed. The scheduled-post screens can't be tested on this
  laptop (no time zone data).

## 🛠 Friction → guard

`tests/unit/db/test_adventurer_start_db.py` now fails on GitHub when the saved permissions or the choices are not kept.

## 💡 Session idea

`claims.ps1` on the laptop could say "has unsaved changes" next to a dead claim, instead of advising to delete it.

## 📤 Run report

- **Did:** the above.
- **⚑ Self-initiated:** none
- **⚑ Owner decisions needed:** none
- **↪ Next:** try it in a test server, then quests (item 1).

## 📊 Telemetry

| Metric | Value |
|---|---|
| New ideas contributed | 1 |
| Ideas groomed | 0 |
