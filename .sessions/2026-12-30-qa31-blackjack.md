# 30 December — Recheck Blackjack registration and Double Down

> **Status:** `in-progress`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** The Blackjack command and panel use one registration service. The command gates the caller and the panel originally only gated the button at render.
- **Pointed to but didn't need:** No migration or provider work.
- **Discovered by hand:** Hit already adds a card before saving. Double Down could be queued before the edited message arrived.
- **Decisions made alone:** Share eligibility between display and click. A refused double leaves the hand playable. Use the existing administrator or platform owner check on both panel paths.
- **Flagged for maintainer:** No live wager test. This is a separate draft for supervised review and release.
- **🛠 Friction → guard:** Hold a post-hit save, dispatch Double and verify no debit. Revoke administrator access between rendering and opening registration on public and private panels.

## Remaining settlement risks

Code review of 6fd874f5 only. These require separate deterministic tests and disposable database verification.

- Fail either hand delivery after PvP escrow, including cancellation. Verify refund by match ID and isolation from other hands. Check overlapping solo and PvP access, stale snapshots and rematches.
- Fail a tournament registration send, then a payout. Verify exact timer, guild slot and escrow recovery before accepting a new game.
- Race RPS and Blackjack across separate worker lifetimes. The shared admission lock is local. Tournament payouts match roster IDs, which cannot distinguish consecutive games with identical players. Test against a stale payout, refund sweep and flag release. PvP already checks reciprocal peers and match ID.

## 📤 Run report

- **Did:** Prepared panel and hand callback corrections. **Outcome:** partial
- **Shipped:** Draft only. GitHub connector, no local checkout or live actions. Remote scans cannot guarantee exclusive ownership.
- **Run type:** manual
- **⚑ Owner decisions needed:** Release clearance after integration review.
- **⚑ Owner manual steps:** None now.
- **↪ Next:** Check worker CI and review on #2905. Verify permission loss in isolated QA. Use synthetic stakes for Double Down. Coordinator owns integration.

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session | 0 |
| CI-red rounds | See draft checks |
| Repo-rule trips | 0 |
| New ideas contributed | 0 |
| Ideas groomed | 0 |
