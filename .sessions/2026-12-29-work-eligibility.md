# 2026-12-29 — Earnings at the moment of collection

> **Status:** `complete`

Check daily and work cooldown timing, job eligibility and payout receipts under contention.

## Result and verification

On aabdb0f1 a player could choose a job after losing its required level.
A zero-quantity item also counted as owned. Work now locks the member's
inventory before XP when both are needed, matching the shop's write order.
The catalogue and payout use the same unlock rules. A stale selection gets
a private refusal and consumes no turn. Whole coins no longer disappear at
mastery boundaries such as a 50-coin job with a 16% bonus.

Both claim paths previously read the timestamp before waiting for a row lock
and checked time again afterwards. They now read once after acquiring the
economy lock. No schema change or adjustment to past payouts.

On 708dfdbc, the isolated PostgreSQL job passed the delayed-lock, reset,
quantity and mastery regressions. Codex review reported no findings. See
PR #2863 for final CI including the private refusal view test.
Live evidence remains open on #2838. With a disposable player, compare one
Daily and one Work receipt with the private balance, repeat each immediately,
and check that the second attempt adds nothing. Leave the feature assessed.

## Context delta

- **Needed but not pointed to:** none.
- **Pointed to but didn't need:** none.
- **Discovered by hand:** the shop takes item locks before updating XP coins.
- **Decided and flagged:** keep integer truncation for fractional pay.
- **Flagged for maintainer:** no Discord interaction or deployment in this lane.
- **🛠 Friction → guard:** a stale job selection could pay after an XP reset. Added a PostgreSQL test covering refusal and retry.
- **📊 Model:** gpt-6

## 📤 Run report

- **Did:** Checked eligibility and corrected reward calculations. **Outcome:** partial
- **Shipped:** #2863 — proposed for coordinator release
- **Run type:** manual
- **⚑ Owner decisions needed:** none
- **⚑ Owner manual steps:** none
- **⚑ Self-initiated:** none
- **↪ Next:** Verify both cooldowns in supervised QA.

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session | 0 |
| CI-red rounds | 2 (in-progress gate and formatter) |
| Repo-rule trips | 0 |
| New ideas contributed | 0 |
| Ideas groomed | 0 |
