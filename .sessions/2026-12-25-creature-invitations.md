# 2026-12-25 - Creature invitations and adventure recovery

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** OpenAI GPT-6 · local Windows
- **📍 Venue:** owner laptop, Chrome and Discord Desktop

## Done

Reviewed #2637 and fixed three Fishing fixtures that did not model the actor,
guild and private origin. Full local run 17523 passed. Merged after CI and
verified worker 5e584b2b. #2638 landed separately. See the [test plan](../docs/planning/test-round-plan-2026-12-24.md).

Reused member_menu for three Creature entry points. Added tests for changing
consent and storage failure. Repaired parent lobby links and bounded history.
Reviewed weekly winners, cached notices and the OAK plan using disposable
data only. No schema change. Reverting would stop honoring new opt-outs.

## Context delta

- Needed but not pointed to - rematches create new challenges in a separate view.
- Pointed to but unused - no live credential access or new activity store.
- Discovered by hand - XP buttons above a separate adventure reply need scrolling.
- Improved - explicit alerts label and tour directions.

## Telemetry

| Metric | Value |
|---|---|
| PRs merged this session | 3 before documentation closeout |
| CI-red rounds | 1 inherited and 1 telemetry omission |
| Repo-rule trips | 1 |
| New ideas contributed | 1 |
| Ideas groomed | 0 |

## Release evidence

- #2637 → 5e584b2b, #2639 → 1c7dd4ae, #2640 → cd67cfef. Railway worker SUCCESS
  on each. GitHub Code Quality passed with 17383, 17388 and 17385 tests respectively.
  The PRs ran against different bases. Counts are per run, not cumulative.
- #2640 refreshes the weekly post on retry. One synthetic timeout after hiding
  the only winner suppressed the second send. No live scheduled send was forced.
- Final worker answered !leaderboard with Community as Back and !inventory with
  private contents in Chrome. Desktop saw just the launcher.
- During navigation Chrome briefly selected economy-log. Returned to qa-proof
  without testing or posting there. Keep the two QA environments intact.
