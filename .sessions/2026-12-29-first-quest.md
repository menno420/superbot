# 2026-12-29 - Explore as the RPG front door, with a first quest

> **Status:** `in-progress`
> **Run type:** owner-directed

## Arc

The owner asked for more game and RPG feel. Explore now opens with the member's hero, the next step
and a five-step first quest, and each step has one button to the game's own screen. Progress is one
read-only query over rows the games already write. No migration, command, setting or payout.
Held draft PR #2822.

## Shipped (held, not merged)

- `services/first_quest.py`, `utils/db/first_quest.py`, `views/explore/quest.py`.
- `views/explore/world_hub.py` reworked; `!games` leads with 🗺️ Explore.
- Tests: rules and gating, screens and clicks, and a real-Postgres test of the query.

## Findings

- The parity harness drops the message body when a file is attached, so no golden can see this
  screen's text or buttons. `sweep_games`, `sweep_slash_games` and `sweep_world` were already red on
  `main` and capture identically with and without this change; they are left untouched.
- The single "Fight bot" duel records nothing, so it cannot complete a quest step.

## Decisions made alone

- While the quest runs, a step button is that game's only button on Explore.
- Mine opens the dig grid the first time, the mining menu afterwards.
- The fight step leads to Adventure where the member can start one, else the endless duel run.
- Members who played before find their steps already done.
- The `!world` docstring keeps its old wording: the public site export pins it.

## Flagged for maintainer (known limits)

- Pressing a character in the choice screen drops **↩ Explore** (**↩ Games → 🗺️ Explore** still
  works). The fix is one `carry_back` in `views/mining/character_choice.py`, outside this run's files.
- The mining menu's Explore button shows the plain hub with **🧭 My quest** (one more press), for
  the same reason.
- A Wanderer who wants to stay a Wanderer completes the hero step only through the start for new
  members.
- `task_finder.py` was not touched: held PR #2770 changes it.
- Not tried in a live Discord server.

## Context delta

- **Needed but not pointed to:** `views/games/menu_picture.put_above` and `parity/harness/fake_http.py`
  (why a golden shows only a filename).
- **Pointed to but didn't need:** `docs/subsystems/new-member-start.md` beyond the hero rule.
- **Discovered by hand:** the parity harness can boot the whole bot and click real buttons
  (`Harness.send_command` / `click`), which is a good way to walk a journey without Discord.

## 🛠 Friction → guard

Goldens that cannot see a screen's body. No guard shipped: the fix belongs to `parity/` and would
collide with held PRs, so it is filed as an idea (below).

## 💡 Session idea

[`parity-harness-keeps-body-with-attachments`](../docs/ideas/parity-harness-keeps-body-with-attachments-2026-12-29.md):
without it the golden net is blind to the screens members see most.

## ⟲ Previous-session review

The 2026-12-28 sessions left small, well-scoped fixes with clear cards. What they could not show is
that the goldens they rely on as a safety net are already red on `main` for at least three cases,
and nothing runs the replay on a PR. Improvement: run `parity.run check` on a schedule, or say in
`parity/README.md` that it is advisory.

## Documentation audit

`check_docs --strict` passed. The Explore section of `docs/subsystems/games.md` records the front
door and its two follow-ups. `current-state.md`, `NEXT-TASKS.md` and `bot-changelog.md` are left to
the coordinated release, as the owner asked; the changelog lines are in the PR body.

## 📤 Run report

- **Did:** Explore is the RPG front door with a reward-free first quest · **Outcome:** shipped to a
  held draft PR, not merged
- **Shipped:** #2822 (draft, `do-not-automerge`)
- **Run type:** `manual`
- **⚑ Owner decisions needed:** `none`
- **⚑ Owner manual steps:** merge #2822 with the coordinated release
- **⚑ Self-initiated:** `none`
- **↪ Next:** carry **↩ Explore** through the character choice screens and point the mining Explore
  button at `build_explore_panel`

📊 Model: not recorded (this run's rules keep model names out of pushed files)

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session | 0 |
| CI-red rounds | 0 |
| Repo-rule trips | 0 |
| New ideas contributed | 1 |
| Ideas groomed | 0 |
