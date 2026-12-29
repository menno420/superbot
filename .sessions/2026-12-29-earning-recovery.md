# 2026-12-29 — Session 06 daily and work recovery

> **Status:** `complete`
> **Release:** [#2819](https://github.com/menno420/superbot/pull/2819) · draft · HOLD worker
> **Evidence:** synthetic Cloud PostgreSQL 16.2, Python 3.12. Main 1057a8a, implementation b7e673d. No live services, member data, deployment or Discord acceptance.

## Why this follows the game recovery review

The [earlier card](https://github.com/menno420/superbot/pull/2817) checked two simultaneous presses. That left a different gap. A reward could commit before its cooldown. Cancellation at the last write left 70 coins for the synthetic daily reward or 50 coins, 10 XP and one job increment for the synthetic janitor shift. The next press could pay again. All six initial interruption cases failed on main. This draft is independently based on main. Keep both session rows when reconciling telemetry.

## Recovery contract

- A daily reward now commits the wallet, audit, earned score, streak, count and claim time together. Work commits job progress, pay, audit, scores, XP, level and work time together. The existing member turn remains. The economy row is locked inside each claim so separate database callers also serialize.
- Before commit, a failed transaction rolls back the whole turn. After commit, lost replies and cancelled listeners leave the cooldown in place. Retry during that window reads the remaining wait. The reward values and progression rules are unchanged.
- Usage and balance, XP and level events run after commit. A dropped event or level notification has no durable resend guarantee. Inspect progress before compensating a member. A later eligible claim is a new operation. Existing historical duplicates cannot be identified reliably by cooldown alone.
- Scope published through the claim and draft after checking remote claims and PR files. Only optional connection arguments on domain helpers and deferred XP notifications for an owning transaction. No shared pool, policy, migration, role or scheduler change.

## Evidence and handoff

[Regression suite](../tests/unit/services/test_earning_recovery.py) plus adjacent XP, score, payout, economy and registry tests passed 282 cases using disposable Postgres. Two commit-failure cases also run without Postgres. The database tests include cancellation, connection errors, a lost notification, independent callers bypassing the process lock and a level crossing visible from another connection before the first event. Mypy passed 1,170 files. Strict architecture had zero errors and 35 warnings. The local quality check passed.

**Supervised retest.** On an approved synthetic guild, use one eligible player and one observer. Record prior balance, job count, XP, level, scores and cooldown. Try command and button together, simulate a lost confirmation offline, then reopen. Require one grant, one audit and one cooldown. Compare a different player and guild. Restore synthetic state. Session 09 should distinguish failed delivery from an uncommitted grant. Escalate inconsistent histories before manual credit. A future improvement is to run these database cases in the existing Postgres CI job. The coordinator owns the release handshake and verification on the deployed revision.
