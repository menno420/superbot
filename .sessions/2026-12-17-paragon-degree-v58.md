# 2026-12-17 — Paragon degree: v58 power system (no upgrade tiers) + mechanics grounding

> **Status:** `complete`
> **Run type:** runtime bugfix · owner-reported live miss ("How do you get a d100 paragon")

- **📊 Model:** opus-5 · medium · runtime bugfix
- **📍 Venue:** cloud-container
- **🔗 Session:** [session_01QRypXV7U9XZcG5PnQZsa9j](https://claude.ai/code/session_01QRypXV7U9XZcG5PnQZsa9j) · "Fleet manager and superbot data update"

## Previous-session review

sb #2474 (same session) narrowed the conversation-meta exclusion and deployed. The
owner then showed the bot answering "How do you get a d100 paragon" with the
pre-v58 four-source system (pops, cash, upgrade tiers, income).

## Order

Owner, live: "It doesnt know about the new paragon system. Right now there aren't
any upgrade tiers anymore, it's just pops and cash. Find out why this goes wrong
and make sure it gets it right."

## What was done

Root cause (measured): the question routed to `btd6.answer` with **zero grounding
facts**, so the model answered from memory; the local fallback formula and the AI
tool descriptions also still carried the old system. Game data
(`paragonDegreeData.json`, 55.1 → 58.1 dumps; change first appears in 58.0):
pops cap 90,000 → 125,000, cash cap 60,000 → 80,000, non-T5 (upgrade-tier) power
10,000 → 0; T5 50,000 and totems unchanged. The live Paragon Calculator API was
already on these rules (`formula_revision btd6-v58.0`).

- `paragon_math`: v58 caps, upgrades axis removed (always 0, `upgrades_ignored`
  warning), `LEAST_TIERS` strategy removed (unknown → balanced), threshold now the
  game's rounded table (D1 = 0; old floor was 1 low at D6/7/8/9/14…).
- New `_paragon_mechanics_facts` grounding (`[btd6_paragon_degree]` lines built
  from the constants) + router regex for paragon degree/power/sacrifice questions.
- AI tools, calculator modal and requirement embed: upgrade-tier inputs removed.

## Verification

- Local formula == live API on two inputs (degree 66 / 80,444; degree 100 /
  331,000). Probe: the owner's question now yields 5 grounding facts.
- Codex: clean at `473e19c`. Full suite 13,955 passed; `check_quality.py --full` and
  `check_architecture.py --mode strict` green.

## 💡 Session idea

Auto-diff `paragonDegreeData.json` on every game-data refresh and fail the import
when its caps disagree with `paragon_math` constants — this miss lasted a whole
game version because nothing compared them.
