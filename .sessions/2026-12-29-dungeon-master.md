# 2026-12-29 — the AI Dungeon Master directs the adventure

> **Status:** `complete`
> **Run type:** manual (owner request: more game and RPG feel, and the Dungeon Master; phase 2c is approved under Q-0279)
> **📊 Model:** not recorded here: this environment bars model names in pushed files
> **📍 Venue:** cloud container, Python 3.10 from `uv`, local PostgreSQL 16. No Discord, no real AI call.

## What this built (#2823, held draft)

- A scene can carry a menu (`between`): a side scene, an enemy or a find. The AI Dungeon Master picks one by its
  title, or "nothing", while the party is still in the scene. The rules apply it when the party leaves.
- Menus for both written stories and a third story, The Night Express, data only.
- The storyteller reads earlier choices from the journal (`recall.so_far`) and speaks like a Dungeon Master.
- `adventure_sim.py --menus`. No command, setting, migration or AI task added.

Checks at the last code commit: `check_quality.py --full` exit 0 (19462 passed, 263 skipped, 2 xfailed) and
`check_architecture.py --mode strict` exit 0. CI results are on the PR.

How it works: [the adventure folio](../docs/subsystems/adventure.md#the-dungeon-master). Plan:
[phase 2c](../docs/planning/adventure-engine-plan-2026-12-24.md) (its status line is outside this session's files and
still reads as not built).

## Decisions made alone

- **Asked before the party leaves, not after.** A turn never waits for the AI. A late answer means the written story.
- **The fallback is "nothing", not a random pick.** With AI off the game is the one players already know.
- **The AI chooses by title.** It never supplies a number, a key, an item or a scene.
- **The mountain's goat and imp were made weaker** (health 10 to 8, damage 5 to 4, heal after 3 to 4). Together they
  cost four Legend mages up to 14 points against the dragon.

## Known limits

- **Rolling back is not clean.** An older bot cannot read a saved adventure that holds `planned` or `onward`, and its
  story files lack the detour scenes. Such an adventure would not load until the newer bot is back.
- Narration, typed input and the Dungeon Master share the 60 calls an adventure and 200 a server a day.
- A party that presses before the answer arrives gets the written story.
- Stories the AI invents have no menus.
- "Refer only to what really happened" is in the storyteller's prompt. No code checks its words.
- Detours add turns, so a little more game XP (same daily cap) and a few more pictures (same image budgets).
- Not seen in Discord. New scene pictures have never been generated or looked at.

## Context delta

- **Needed but not pointed to:** `rules.fits` and `story.check` decide whether an adventure saved earlier still loads.
  Any new state field or scene kind has to pass both.
- **Pointed to but didn't need:** `docs/current-state.md`.
- **Discovered by hand:** the simulator's `hardest` director also takes side scenes that heal, which hid the cost of
  the two mountain fights. Only an all-combinations run showed it. Now in the folio and held by a test.

## 🛠 Friction → guard

A balance loss passed the three-director table. Guard:
`test_the_mountain_stays_winnable_after_both_added_fights`, which fails on the first numbers.

## 💡 Session idea

Hold every written story to a win-rate band in CI, as `inventor.balance` already does for stories the AI writes.
Today a change of one enemy number in a JSON file can make a story far harder and every test stays green.

## ⟲ Previous-session review

The last adventure work left a strong base: `story.check`, pure rules and a simulator made a third story cheap and
safe to add, and the storyteller was a pattern worth copying. What it lacked is any test of how winnable the written
stories are; the simulator only prints. The improvement is the idea above.

## 📤 Run report

- **Did:** adventure phase 2c, menus, a third story · **Outcome:** shipped to a held draft, not merged
- **Shipped:** #2823
- **Run type:** `manual`
- **⚑ Owner decisions needed:** none
- **⚑ Owner manual steps:** merge #2823 with the coordinated release, then play one adventure with AI on and one with
  it off
- **⚑ Self-initiated:** none
- **↪ Next:** try it live: does the Dungeon Master usually answer before the party presses?

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session | 0 (release hold) |
| CI-red rounds | Intentional session gate only, so far |
| Repo-rule trips | 0 new architecture violations |
| New ideas contributed | 1 |
| Ideas groomed | 0 |
