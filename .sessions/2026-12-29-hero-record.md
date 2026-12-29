# 2026-12-29 — A hero record on the Character screen

> **Status:** `in-progress`
> **Run type:** owner-directed

- **📊 Model:** claude · high · feature build
- **📍 Venue:** remote cloud container, owner not watching. Held draft PR #2821, `do-not-automerge`.
  No merge, no deploy, no Railway.

## What was done

- The Character screen has **Story so far**: adventures finished (with others, on Hard or Legend),
  endings found per story, equal duels, creature battles, group quizzes, fish and creature kinds,
  best endless run. Zero lines are left out.
- **Grow next**: the nearest title with a count, and the level that brings the next skill point soonest.
- Ten titles from those deeds, on the old equip flow. The locked list shows how far along each one is.
- Read-only: `utils/db/hero_record.py` and `services/hero_record_service.py`. No migration, command or setting.
- Fixed on the way: the member card read `Title.name`, which did not exist, so a card of somebody who
  wore a title raised an error. Its test faked the title and hid that.

## Not verified

- **The two new queries never ran on a real database.** A local seeding run was refused by the
  permission check, and no other database write was tried. Column names and types were checked by hand
  against the migrations, and PostgreSQL's parser (`pglast`) accepts both. Before release: open
  `!character` once against a real database.
- Nothing was tried on Discord.
- `parity/goldens/_unmapped/sweep_titles.json` was not captured again (it needs that database). It already
  showed text from before the skill trees.
- `docs/planning/titles-numbers-2026-06-15.md` does not list the new thresholds (outside this session's files).

## Context delta

- **Needed but not pointed to:** `services/member_card_service.py` reads the equipped title too.
- **Discovered by hand:** quiz `won` is only ever true in a group quiz; `deathmatch_stats` counts only
  duels with equal gear.
- **Decisions made alone:** the thresholds (adventures 1 and 10, endings 4, with others 3, duels 10,
  endless run 10, creatures 10, fish 15, quizzes 5). An adventure counts when the member was still in
  the party at the end, the rule of the adventure menu's ending list, even if they never chose.

## 🛠 Friction → guard

A fake title with a `name` the real one lacked kept a crash green. Guard: a test reads `name` from the
real catalogue. Also: a one-off database script must set its own address, never fall back on the
environment's.

## ⟲ Previous-session review

The word-lists work named its known limits plainly, which made it easy to trust. System improvement: fake
a dataclass by building the real one; a `SimpleNamespace` stand-in is how the member card broke unseen.

## 💡 Session idea

When an adventure ends, its last page names a title the party member just earned, with the way to wear it.
That is the moment the RPG feel comes from; today they only find out by opening a screen. It belongs to
the adventure code, which this session could only read.

## 📋 Documentation audit

Ledger and current state left alone on instruction. Player-facing changelog lines are in the PR body.
Claim file kept, as the release is held. No backlog grooming: `docs/ideas/` is outside this session's files.

## 📤 Run report

- **Did:** hero record, deed titles and next step on the Character screen · **Outcome:** shipped to a held draft
- **Shipped:** #2821 (held, not merged)
- **⚑ Self-initiated:** none
- **⚑ Owner decisions needed:** none
- **⚑ Owner manual steps:** merge only with the coordinated release
- **↪ Next:** run the two queries on a real database, then capture the titles golden.
