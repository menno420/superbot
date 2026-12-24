# 2026-12-24 — stock-take of the live bot and one ranked plan

> **Status:** `complete`
> **Run type:** owner-directed planning and ordering, docs only

- **📊 Model:** claude · opus-5.6 · high · docs-only
- **📍 Venue:** owner laptop (Windows)

## Done

- **Inventory:** 48 features with what they do, real usage, tried live or not, and a verdict:
  [`docs/audits/stock-take-2026-12-24.md`](../docs/audits/stock-take-2026-12-24.md). It also ranks the risky code.
- **Plans:** 104 open plans checked, 19 left. 94 files moved to `docs/archive/planning/`; 20 finished ones stay
  because the source of the bot or the websites names them.
- **`current-state.md`** went from 903 lines to 62. The old page is whole in `current-state-archive.md`.
- **`NEXT-TASKS.md`** is the one ranked list, ten items, from the owner's four answers (Q-0279, Q-0281). The other
  pages point to it.

## How the usage numbers were read

The normal backup job made a fresh copy. A temporary branch in the private backup repo restored it in a throwaway
database and printed counts only. The branch is removed.

## Not done

- The 226 open ideas were counted, not judged one by one.
- The product plans were checked against code and their own notes; the July fleet and rebuild plans were closed as
  a group, because what they organise has stopped.
- `roadmap.md` got a warning at the top and was not rewritten: the sector checks read its June layout.

## Context delta

- **Needed but not pointed to:** nothing says that no command usage is stored. The stock-take says it now.
- **Pointed to but didn't need:** the claim that 219 planning files were plans; 104 were.
- **Discovered by hand:** most rows in `ai_decision_audit` are messages the bot rightly ignored. Count `replied`.

## Decisions made alone

- Old sector pages stay as history with a pointer on top.
- Away messages stand first among the new features, because the earlier ranking had them first.

## 🛠 Friction → guard

Moving plans left "Next" lines pointing into the archive. The existing check caught it; no new guard needed.

## 💡 Session idea

Let the weekly backup job print the same counts per feature, so a stock-take needs no separate work.

## ⟲ Previous-session review

The archive session of 2026-12-22 moved only plans already marked finished. Most finished plans still said `plan`,
so the folder looked busy. Check the badge against the code when a feature merges.

## 📤 Run report

- **Did:** stock-take, paper in order, one ranked list · **Outcome:** shipped
- **Run type:** manual
- **⚑ Owner decisions needed:** none
- **⚑ Owner manual steps:** none now; item 1 needs him to add the bot to a new server
- **⚑ Self-initiated:** none
- **↪ Next:** `docs/NEXT-TASKS.md`, item 1
