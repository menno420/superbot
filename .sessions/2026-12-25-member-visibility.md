# 2026-12-25 - Private member panels and score visibility

> **Status:** ready
> **Run type:** owner-directed

- Model: OpenAI GPT-6, Windows
- Previous-session review: #2630 and #2632 protected member cards and !balance. Rank images,
  an Inventory target and Economy redraws could still expose private information.
- Session idea: test stale buttons as a different audience after each privacy change.

## Work and handoff

Started at #2634 in a separate checkout from the pending menu redesign. Kept the shared
private launcher, rank providers, existing adventure links and per-server Help preferences.
See [member experience](../docs/operations/member-experience.md) for what changed, OAK design
and the QA matrix. No credential migration. Runtime merge restarts the worker.

## Context delta

- Needed but not pointed to - safe_defer returns true for an already answered interaction.
- Pointed to but unused - no new data table or separate recovery queue.
- Discovered by hand - the old rank combined an earned position with a held balance.
- Improved - check the audience before opening the member panel and use earned values throughout.

## Verification at submission

284 focused cases passed. Mypy, Ruff, strict docs, plan homing, architecture, audit,
consistency and deferred recovery passed. The first GitHub run held the open session.
In qa-proof, before release, Chrome MennoTest420 opened My SuperBot and Desktop
Menno420 saw the launcher and a private refusal. No preferences or adventures changed.
Require green CI and verify the deployed worker before testing the new controls.
Rollback by reverting the runtime changes would reopen privacy holes. Prefer fixing forward.

## Telemetry

| Metric | Value |
|---|---|
| PRs merged this session | 0 at submission |
| CI-red rounds | 1 session hold at submission |
| Repo-rule trips | 1 |
| New ideas contributed | 1 |
| Ideas groomed | 0 |

## Integration with #2636

The menu cleanup merged during review. Use its shared level_up_feed.recent so both
Leaderboard and Spotlight apply the quiet choice. New Economy panels leave Inventory
to Character. Older Economy buttons retain private delivery. A broad local run caught
stale public-edit tests and generated data. Updated those, the website fallback and
the simulated rank. Rechecked affected tests. The production database was not read.

## Follow-up review

Found public scene changes from the world hub and cast results, old mining anchors,
shop receipts and creature battle records. Checked 42 world/shop/fishing cases and 86
creature, duel and private panel cases locally. Keep a second release separate for these
entry points. Live verification must distinguish private launchers from public invitations.
