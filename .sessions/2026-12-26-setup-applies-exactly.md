# 2026-12-26 — setup applies exactly what was checked

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** claude · opus-5.6 · low · bug fix
- **📍 Venue:** owner laptop (Windows)

## ⟲ Previous-session review

The review session wrote the bugs down with a probe each, which made the first tests quick to write. It called the
row `id` enough; the table keeps the `id` when a slot is staged again. Improvement: read the write path before naming a key.

## What was done

Row 1 of the [plan](../docs/planning/visual-experience-plan-2026-12-26.md): BUG-0037 and BUG-0038, the wrong key in the
before-reader, and old text above the setup card.

## Context delta

- **Needed but not pointed to:** the upsert in `utils/db/setup_draft.py` gives a new `seq` and keeps the `id`.
- **Decisions made alone:** when a shown change was edited by somebody else, nothing runs and the new draft is shown.
- **Weak point:** the delete by `id` and `seq` runs against a real database only on GitHub; no draft was applied in Discord.

## 💡 Session idea

Show who staged each change in Final Review (`actor_id` is stored) when more than one admin works on the draft.

## 📤 Run report

- **Did:** two bug fixes with tests that failed first.
- **⚑ Self-initiated:** none
- **↪ Next:** row 2, readable changes.

## 📊 Telemetry

| Metric | Value |
|---|---|
| New ideas contributed | 1 |
| Ideas groomed | 0 |
