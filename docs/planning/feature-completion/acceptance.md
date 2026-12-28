# Test SuperBot with other sessions

> **Status:** `reference` · Start here for a test round. [NEXT-TASKS](../../NEXT-TASKS.md) sets order. [Completion ledger](README.md) owns verdicts. No scenario grants live access.

**Choose one goal** from the [coverage table](journeys.md) or [multiplayer and AI cases](shared-tests.md). For an uncoached attempt, give the player only a goal below. Look up [prior evidence](journeys.md#evidence-to-resume) and the implementation **after** their first attempt. The coordinator checks safety and duplication first.

**Find current work** in [claims](../../owner/claims/README.md), [open PRs](https://github.com/menno420/superbot/pulls) and the private handoff. **Find previous results** by searching [session cards](../../../.sessions/README.md), the existing unit and linked plan for the registry key, case or PR. Check the last tested worker and panel against later changes. A blank means unknown. A historical pass stays dated.

## Give the player a goal

Choose an access profile and a perspective. Record actual rights and history separately. A returning account pretending to be new cannot establish first-join behaviour.

| Player | Give only this goal |
|---|---|
| First owner, disposable guild | Get ready to welcome friends without granting more access than needed. |
| Returning owner, old overrides | Find what changed and adjust one default without losing earlier choices. |
| Administrator, not owner | Find out where reports go and what you can change. |
| Delegated moderator, one grant | Work out why you can manage one task but cannot do a related one. |
| Ordinary member | Find something enjoyable and work out how to earn coins. |
| Fresh join, no saved state | Find out how to obtain a role and enter the community. |
| Casual bot novice | Find something to play without learning command syntax. |
| Established player | Continue where you stopped and explain what you kept. |
| Multiplayer guest | Join your friend and work out when you need to act. |
| Privacy-conscious member | Find your information and stop unwanted invitations. |
| Dutch speaker | Ik wil met een vriend spelen. Hoe nodig ik die uit? |

Label **human observation**, **human feedback** or **AI simulation**. Only attribute volunteered feedback to a person. Before hints, record expectation, first attempt and route, unfamiliar words, dead ends, clicks/submissions (count each once), avoidable steps, time to outcome, first hint or abandonment, what they think happened and one change they would make. Ask whether they would return and why. If already briefed, mark a guided regression and reserve first discovery for a fresh participant. Never pass a tester the solution in the same prompt as a blind goal.

## Reserve and release

1. Read the [startup route](../../AGENT_ORIENTATION.md), existing claims including branch files, recent cards and PR file lists. Follow the [claim format](../../owner/claims/README.md) on your own branch, rescan after pushing and before integration. Agree one writer for shared files, migration numbers, deployment and guild settings. Put the short scope in the claim and changing coordination in the same PR or authorized private handoff. An absent claim is no proof of availability.
2. Confirm approval and capabilities per actor. Check controller, independent input/focus, account alias shown **inside Discord and dashboard OAuth**, guild, channel, permissions and test data. Different tabs may share login. Use separate verified profiles or devices. Profiles alone do not isolate keyboard, clipboard or screen. If uncertain, use one controller, one turn at a time. Stop input, yield, acknowledge, verify identity again, then act. Never share credentials. Mark unachievable simultaneity blocked and use a deterministic race test separately.
3. Reserve a channel per independent run. Even separate channels share guild configuration, jobs, a database and worker. Reserve each account's progress, invites, cooldowns and budgets. Use separate authorized guilds for conflicting defaults. One coordinator controls temporary grants, scheduled work, screen turns and release windows. Use isolated disposable Postgres per integration run. Never reset shared state to make a test repeatable.
4. Use this compact message. Acknowledge every required participant before starting. On silence or disconnect pause, preserve drafts and ask the coordinator to reconcile ownership. Never assume a timeout releases resources.

```text
CLAIM branch / writer / key + case / interfaces / files / private handoff alias
USING guild-channel + actor aliases / controller slot / settings, fixtures, DB, budget, cooldown
NEED partners + roles / restart safe or HOLD worker, panel, reason and next checkpoint
READY case + step / baseline captured / waiting for GO from lead
GO or PAUSE step / actor / yield acknowledged / next actor
DONE evidence link / restored and checked / residual state + owner / released slots
```

**Release handshake.** Before a watched merge, check [deployment paths](../../operations/production-deployment.md), active games, scheduled sends, drafts, open forms and pending provider attempts. Get affected operators' acknowledgement and applicable owner authority. Defer on a hold. After release distinguish worker, panel and site revisions, skipped builds, health, Discord readiness, effective flags, overrides and changed behaviour. Resume on explicit all-clear. No forced restart or outage for convenience.

## Run one case

- [ ] Snapshot baseline, intended audience, expected result and allowed rollback. Follow [SuperBot first](../../operations/member-experience.md#test-through-superbot-first). Record any necessary native Discord step separately.
- [ ] Attempt the goal. Then try supported Help, plain-language search and relevant direct routes. Check names, defaults, required rights, unavailable explanations, progress, result, repeat value and safe reversal or disable.
- [ ] Follow Back, cancel, discard, confirm once, stale click after redraw and expiry. Check message reuse and audience at every transition. Count avoidable private panels. Retain private delivery where necessary.
- [ ] Pick one meaningful boundary and recovery from the table. Consider wrong actor, revoked rights, reduced bot access, malformed or empty input, deleted fixture, interruption, simultaneous edit and retry. Simulate failed requests offline. Verify persistence and no duplicate effect.
- [ ] Compare only supported surfaces that could disagree. Separate prefix, slash, component/modal, context action, authenticated desktop, phone or emulation, AI and background. Explain exclusions. Never generalize between actors.
- [ ] Record failure **before** diagnosis. Stop on leaks, uncertain charges, duplicate rewards or unsafe writes. Contain privately. Route shared defects to the owning session with minimal repro and affected keys. Use the existing [bug book](../../health/bug-book.md) or linked work item, one writer and one regression. Record absent capabilities as gaps unless a contract promises them.
- [ ] Fix bounded authorized defects now. Trace the existing writer, add a failing regression, repair, rerun it and affected neighbours. Follow [CI and review](../../operations/ci-what-runs-where.md), release handshake and [smoke checks](../../smoke-test-checklist.md). Repeat the original actor, route and conditions on the verified deployment. Keep first failure and retest linked.
- [ ] Restore only your changes after checking for intervening edits. Verify grants, overwrites, flags, posts, schedules, games and remaining progress with the affected actor. Report leftovers and next owner before releasing. Delete your claim and close through the [session procedure](../../../.claude/skills/session-close/SKILL.md), including telemetry.

## Record once

Put a small block per distinct result in the existing session card or linked audit. Keep the durable gap or latest proof linked from its existing certificate, folio or plan. Coordinate a single editor there. For shared runs each player writes independently before the lead links the comparison. Reuse earlier case IDs with date and key. Never overwrite the [dated matrix](../../audits/acceptance-2026-12-25.csv). No second running scorecard.

```text
Date + key/case | environment + service SHAs (unknown if unverified) | interface + actor + evidence source
Given rights/state | steps | expected → observed | result and evidence link
Friction or defect | issue/PR + implementation and release | limits | cleanup | next actor + exact retest
```

Keep aliases only. Keep identities, real IDs, message URLs, screenshots, transcripts, local details, credentials, private receipts and raw logs outside Git. Reference restricted evidence by opaque alias. Minimize even private retention.

| Separate fields | Use |
|---|---|
| Evidence and outcome | Untested · inspected · automated pass (suite and skips) · live pass (exact path) · partial (name missing part) · failed · blocked (dependency) · N/A (reason). Separate rows for mixed results. |
| Change | Open → fix implemented (head) → awaiting deployment → awaiting live retest (active revision) → verified after fix (repeat evidence). Skip irrelevant steps with reason. |
| Decision | Owner accepted only with explicit scoped decision. Keep unassessed / assessed / certified under the [existing rubric](README.md#state-machine--evidence). |

**Example from [S3](../../audits/acceptance-2026-12-25.md)** · 2026-12-25, fresh QA worker 1addab2f, Discord slash and button, supervised owner. Deny bot Send Messages, open setup, resync and check again. Expected current rights. Saw Limited communication and private alternative, then Basic on the same panel. Live pass for rescan, inherited rights restored. No fix required. No proof of preset apply. Setup tester should repeat with a saved configuration.
