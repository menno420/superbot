# 2027-01-02 — Setup offers a coins channel only for coins

> **Status:** `complete`
> **📊 Model:** Claude

Owner: "Yes, stop that" — setup offered `#economy-log` for the removed-messages and settings-change logs,
because any channel with "log" in its name fitted. A coins channel is now offered for coins only.

## Decisions made alone

- The next fitting channel is offered instead (on the test server `#mod-log`, where those two already go
  by fallback); with none, the Log channels step offers a new `#bot-logs`.

## Verification

- 589 setup and recommender tests, ruff, mypy, architecture and consistency checks pass.
- Live check on the configured test server follows the merge.

## Context delta

- Needed but not pointed to: `server_logging._ROUTE_FALLBACK` (cleanup and audit fall back to mod).
- 🛠 Friction → guard: the new test holds the rule.
- ⚑ Self-initiated: none.

## ⟲ Previous-session review

PR #3026 left the odd economy offer open and said so.

## 📤 Run report

- Did: coins channel offered for coins only.
- Outcome: this PR.
- Run type: owner-directed, live.
- ⚑ Owner decisions needed: none.
- ⚑ Owner manual steps: none.
- ⚑ Self-initiated: none.
- ↪ Next: Use all suggestions on the configured test server.

💡 Session idea: show in Check changes that a log already reaches that channel by fallback.
