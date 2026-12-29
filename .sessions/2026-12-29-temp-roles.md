# 2026-12-29 — Temporary role grants and expiry

> **Status:** `complete`
> **Run type:** owner-directed · coordinator release required

## Previous-session review

The existing member turn serializes renewals and expiry. The grant added
access before recording the timer and could put an expiry on an existing
permanent role. A stale selection could outlive both actor and target.
An error in one server could skip every later server in the sweep.

## Change and evidence

Recheck actor, member, role and both hierarchies under the member turn.
Keep an existing untimed role intact. Renew tracked access without another
Discord add. Store the expiry before granting access. On definite rejection
retire the unsuccessful timer. Keep ambiguous attempts recoverable. Only list
roles the member still holds. The coordinator saw an elapsed timer disappear
from the command before actual removal. Include those pending roles in the
same query for the command and My Temp Roles. No extra polling. Isolate guild sweep failures and explain the
five-minute cadence. No permission changes, migration or new worker.

Tests cover an existing permanent role, failed database write, revoked access,
lost member, hierarchy drift, definite refusal, ambiguous timeout, manual
removal and a second guild after failure. The separate Actions database
case uses a synthetic guild and the disposable role job in #2845. Run both
branches together. Connector source review only before CI.

Manual delete already checks both current authority and role identity before
calling the audited lifecycle service. No changes to manual edit or delete.
On authorized release verify a disposable role, renewal across the first
deadline, actual removal after a sweep and cleanup by confirmed deletion.
The timer list alone cannot establish that Discord removed a role.

## Context delta

- **Needed but not pointed to:** the same timer powers a public command and a private page.
- **Pointed to but didn't need:** migration changes.
- **Discovered by hand:** the original timer write followed Discord assignment.
- **Decisions made alone:** preserve an existing untimed role and keep ambiguous timers.
- **Flagged for maintainer:** an external manual regrant outside the member turn can race a timer. Discord and PostgreSQL cannot share a transaction.
- **Improvement:** compare active timer listings with actual role possession.
- **🛠 Friction → guard:** a failed database write cannot reach the Discord add.

## 💡 Session idea

Run two guild sweeps with the first unavailable and check recovery of the second.

## 📤 Run report

No production actions, live acceptance or release. Coordinator owns integration.

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session | 0 |
| CI-red rounds | 0 at submission |
| Repo-rule trips | 0 |
| New ideas contributed | 0 |
| Ideas groomed | 0 |
