# 2026-12-29 — Integrate equipment, hero records and the first quest

> **Status:** `complete`
> **Run type:** manual

## Arc and checks

The release coordinator assigned #2820 b87b236f, #2821 b4fcd8ea and #2822 d339783b
on 1057a8a5. The three original reports remain historical. This draft supersedes
their files for coordinated testing. #2823 remains separate. GitHub connector
only. No local checkout, game changes in production or live Discord activity.

The shared quest fixture exercises both hero screens on a disposable database.
Check the RPG PostgreSQL job and code quality on the final candidate before
release. Repeat the quest as a new member, press another member's button,
try a disabled game, equip each style and compare Character with a geared duel.
Check earned titles on two accounts. No READY verdict or deployment here.

## Context delta

- **Needed but not pointed to:** the sprite lookup maps multiple styles onto the same slot.
- **Pointed to but didn't need:** migration numbers. No schema change.
- **Discovered by hand:** quest cleanup matched every server above a threshold.
- **Decisions made alone:** distinct procedural gear shapes when no matching sprite exists.
- **Flagged for maintainer:** inspect public Hero navigation and returning from character choice.
- **🛠 Friction → guard:** exact fixture guild cleanup, explicit disposable database opt-in and real panel assertions.
- **📊 Model:** gpt-6

## 📤 Run report

- **Did:** combined RPG regression coverage and gear rendering · **Outcome:** draft for review
- **Shipped:** integration candidate on `codex/rpg-integration-29`
- **Run type:** manual
- **⚑ Owner decisions needed:** none
- **⚑ Owner manual steps:** none
- **⚑ Self-initiated:** none
- **↪ Next:** coordinator checks combined CI and schedules acceptance.
